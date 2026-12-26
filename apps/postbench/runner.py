"""One-shot CPU experiments, launched separately from Lung3D."""
import os
import sys
from pathlib import Path
from time import perf_counter, process_time, strftime
import multiprocessing as mp
from concurrent.futures import ThreadPoolExecutor, ProcessPoolExecutor
from contextlib import contextmanager
from collections import deque
import io
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(HERE), str(ROOT / "engine")]
import hardware
import cpubench

WINDOWS = sys.platform == "win32"
LOG = None


def report(event, **metrics):
    line = " ".join([event] + [f"{k}={v}" for k, v in metrics.items()])
    print(line, flush=True)
    if LOG:
        print(line, file=LOG, flush=True)


def load():
    global np, engine, tubes, regions, k, archive_io, dicom_source
    import numpy as np
    import engine, tubes, regions, kernels as k, archive_io, dicom_source
    import scipy, trimesh, skimage, pydicom
    return dict(numpy=np.__version__, scipy=scipy.__version__, trimesh=trimesh.__version__,
                skimage=skimage.__version__, pydicom=pydicom.__version__)


def ms(seconds):
    return round(seconds * 1000)


def measure(stage, fn, *args, **kwargs):
    report("start", stage=stage)
    wall, cpu = perf_counter(), process_time()
    value = fn(*args, **kwargs)
    elapsed = perf_counter()-wall
    report("time", stage=stage, ms=ms(elapsed), parent_cpu_ms=ms(process_time()-cpu))
    return value


def quiet(*args):
    pass


def baseline(labels, lobes, spacing):
    terminals, trees = {}, {}
    raw = measure("surface", engine.geometry, labels, spacing)
    tree = measure("tree", tubes.schematic, labels, spacing, quiet, terminals, trees)
    anatomy = measure("regions", regions.regions, lobes, spacing, terminals, quiet)
    lobar = measure("lobar", tubes.lobar_meshes, trees, lobes, spacing, quiet)
    if not all((raw, tree, anatomy, lobar)):
        raise ValueError("incomplete baseline")
    return raw, tree, anatomy, lobar


@contextmanager
def shared(labels, lobes):
    from multiprocessing.shared_memory import SharedMemory
    handles = []
    try:
        for array in (labels, lobes):
            if array.shape != labels.shape or array.dtype != np.uint8:
                raise ValueError("label format")
            handle = SharedMemory(create=True, size=array.nbytes)
            handles.append(handle)
            np.ndarray(array.shape, array.dtype, buffer=handle.buf)[:] = array
        yield [h.name for h in handles], labels.shape
    finally:
        for handle in handles:
            handle.close()
            handle.unlink()


def init_worker(shared_info, mask, barrier):
    if WINDOWS:
        hardware.bind(mask)
    load()
    k.attach(*shared_info)
    barrier.wait(timeout=120)


def warm():
    return os.getpid()


def parallel(pool, lobes, spacing, jobs, threads, prefix):
    start = perf_counter()
    parent = process_time()
    cpu = 0
    def collect(name, future):
        nonlocal cpu
        result, wall, used = future.result(timeout=300)
        cpu += used
        report("job", mode=prefix, name=name, ms=ms(wall), cpu_ms=ms(used))
        return result

    # Three independent layer jobs. Trimesh simplification has process-global
    # state, so never run concurrent simplifiers in the same Python process.
    layers = [pool.submit(k.job, "layer", (spacing, spec, threads)) for spec in k.LAYERS]
    prepared, terminals, raw = {}, {}, []
    for (c, name, _, _), future in zip(k.LAYERS, layers):
        mesh, lines, lengths, topology, tips, metrics = collect(name, future)
        raw.append((name, mesh))
        prepared[c] = lines, lengths, topology
        if tips is not None:
            terminals[c] = tips
        report("layer", mode=prefix, name=name, **{key+"_ms": ms(v) for key,v in metrics.items()})
    split = perf_counter()
    whole, parts = [], []
    for c, name, _, color in k.LAYERS:
        full, lengths, topology = prepared[c]
        visible = full
        if c != 1:
            visible = tubes.slim_terminals(tubes.shorten_vessels(full, lengths, prepared[1][1]), lengths)
        whole.append((name, (visible, c, (), color, threads)))
        owners = [tubes.terminal_lobe(line, anchor, lobes, spacing[::-1])
                  for (line, _), (anchor, _) in zip(full, lengths)]
        for i in range(1, 6):
            paths, cuts = tubes.select_paths(visible, topology, owners, i)
            if paths:
                parts.append((f"{name}_Lobe{i}", (paths, c, cuts, None, threads)))
    # Start the largest jobs first. Assemble scenes in original order.
    tasks = sorted(whole + parts, key=lambda pair: -sum(len(x) for x, _ in pair[1][0]))
    futures = {name: pool.submit(k.job, "render", args) for name, args in tasks}
    anatomy = pool.submit(k.job, "regions", (spacing, terminals))
    surface = k.export(raw)
    full_mesh = k.export([(name, collect(name+"_tree", futures[name])) for name, _ in whole])
    lobe_mesh = k.export([(name, collect(name, futures[name])) for name, _ in parts])
    region_mesh = collect("regions", anatomy)
    elapsed = perf_counter()-start
    report("phase", mode=prefix, layers_ms=ms(split-start), rest_ms=ms(elapsed-(split-start)),
           avg_cpu_cores=round((cpu+process_time()-parent)/elapsed, 2), workers=jobs, filter_threads=threads)
    return surface, full_mesh, region_mesh, lobe_mesh


def compare(expected, actual):
    # A byte mismatch can be metadata only. Check all exported arrays as well.
    import trimesh
    if expected == actual:
        return "bytes"
    if not actual:
        return "missing"
    def unpack(data):
        return trimesh.load(io.BytesIO(data), file_type="glb", force="scene", process=False)
    a, b = unpack(expected), unpack(actual)
    if set(a.graph.nodes_geometry) != set(b.graph.nodes_geometry):
        return "nodes"
    for node in a.graph.nodes_geometry:
        ta, na = a.graph[node]
        tb, nb = b.graph[node]
        if not np.array_equal(ta, tb):
            return "transform"
        x, y = a.geometry[na], b.geometry[nb]
        for attr in ("faces", "vertices", "vertex_normals"):
            if not np.array_equal(getattr(x, attr), getattr(y, attr)):
                return attr
        if not np.array_equal(x.visual.vertex_colors, y.visual.vertex_colors):
            return "colors"
    return "arrays"


def decode_all(pool, jobs, path, group, reference):
    meta, ids = group
    positions = {key:i for i,key in enumerate(ids)}
    pending = deque()
    volume = np.empty_like(reference)
    def take():
        i, future = pending.popleft()
        volume[i] = future.result(timeout=120)[0]
    for key, stream in dicom_source.entries(path, quiet, positions):
        pending.append((positions.pop(key), pool.submit(k.job, "decode", (stream.read(), "sourceShape" in meta))))
        if len(pending) >= 2*jobs:
            take()
    while pending:
        take()
    if positions:
        raise ValueError("changed input")
    return volume


def package_fast(meta, volume, meshes, threads):
    import json
    raw, tree, anatomy, lobar = meshes
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive, ThreadPoolExecutor(threads) as pool:
        archive.writestr("manifest.json", json.dumps(archive_io.manifest(meta, [], anatomy)))
        images = pool.map(archive_io.jpeg, volume)
        for name, content in zip(("model", "lobar", "regions", "surface"), (tree, lobar, anatomy, raw)):
            archive.writestr(name+".glb", content, zipfile.ZIP_DEFLATED, compresslevel=1)
        for i, data in enumerate(images):
            archive.writestr(f"ct/{i}.jpg", data)
    return buf.getvalue()


def same_package(a, b):
    with zipfile.ZipFile(io.BytesIO(a)) as x, zipfile.ZipFile(io.BytesIO(b)) as y:
        return x.namelist() == y.namelist() and all(x.read(n) == y.read(n) for n in x.namelist())


def trials(labels, lobes, spacing, mask, fast, limit, source=None):
    start = perf_counter()
    reference = baseline(labels, lobes, spacing)
    base = perf_counter()-start
    report("baseline", geometry_ms=ms(base))
    if source:
        path, group, volume = source
        raw, tree, anatomy, lobar = reference
        package = measure("package_original", engine.package, group[0], volume, [], tree, raw, anatomy, lobar)
        candidate = measure("package_jpeg_threads_fast_deflate", package_fast, group[0], volume,
                            reference, min(12, mask.bit_count()))
        report("package_check", identical_payload=same_package(package, candidate),
               original_bytes=len(package), fast_bytes=len(candidate))
        del package, candidate
    results = []
    shared_start = perf_counter()
    with shared(labels, lobes) as info:
        copied = perf_counter()-shared_start
        report("shared", copy_ms=ms(copied))
        small = min(3, limit)
        proposed = min(limit, 4 if mask.bit_count() <= 4 else min(8, mask.bit_count()-1))
        adaptive = cpubench.geometry_workers(mask.bit_count(), limit)
        report("geometry_plan", requested=proposed, adaptive=adaptive, ceiling=limit)
        variants = [(1, mask, 1), (small, mask, 1),
                    (small, mask, min(6, max(1, mask.bit_count()//small))),
                    (min(6, limit), mask, 1), (adaptive, mask, 1), (proposed, mask, 1)]
        if fast != mask:
            variants.append((min(limit, fast.bit_count()), fast, 1))
        variants.append((limit, mask, 1))
        if WINDOWS and limit > small:
            variants.append((limit, mask, min(4, mask.bit_count()//limit)))
        variants = list(dict.fromkeys(variants))
        ctx = mp.get_context("spawn")
        for jobs, affinity, threads in variants:
            prefix = ("all" if affinity == mask else "performance") + f"{jobs}_t{threads}"
            report("trial", mode=prefix, cores=affinity.bit_count())
            try:
                barrier = ctx.Barrier(jobs)
                with ProcessPoolExecutor(jobs, mp_context=ctx, initializer=init_worker,
                                         initargs=(info, affinity, barrier)) as pool:
                    start = perf_counter()
                    ready = [pool.submit(warm) for _ in range(jobs)]
                    for f in ready:
                        f.result(timeout=150)
                    startup = perf_counter()-start
                    report("pool", mode=prefix, startup_ms=ms(startup))
                    if source and affinity == mask and jobs == limit and threads == 1:
                        decoded = measure("read_processes", decode_all, pool, jobs, path, group, volume)
                        report("read_check", identical_hu=np.array_equal(decoded, volume))
                        del decoded
                    start = perf_counter()
                    candidate = parallel(pool, lobes, spacing, jobs, threads, prefix)
                    elapsed = perf_counter()-start
                    checks = {n:compare(a,b) for n,a,b in zip(("surface","tree","regions","lobar"), reference, candidate)}
                    del candidate
                    ok = all(v in ("bytes", "arrays") for v in checks.values())
                    cost = elapsed+startup+copied
                    report("result", mode=prefix, geometry_ms=ms(elapsed), with_startup_ms=ms(cost),
                           speedup=round(base/cost, 3), valid=ok, **checks)
                    if ok:
                        results.append((cost, prefix))
            except Exception as exc:
                report("failed", mode=prefix, error=type(exc).__name__)
    if results:
        best, name = min(results + [(base, "baseline")])
        report("best_single_run", mode=name, with_startup_ms=ms(best), speedup=round(base/best, 3))
    report("summary", valid=len(results), attempted=len(variants))
    return len(results) == len(variants)


def diagnose():
    # CUDA driver API only. No CUDA toolkit or CUDA model runtime required.
    adapters = hardware.adapters()
    try:
        cuda = list(hardware.cuda_devices())
        report("cuda_driver", devices=len(cuda))
    except (OSError, AttributeError, RuntimeError):
        cuda = []
        report("cuda_driver", available=False)
    for ordinal, luid in cuda:
        report("cuda", ordinal=ordinal, luid=f"{luid:016X}")
    for index, vendor, model, ram, luid in adapters:
        match = next((i for i, key in cuda if key and key == luid), -1)
        report("dxgi", index=index, vendor=f"{vendor:04X}", device=f"{model:04X}",
               vram_mib=ram, luid=f"{luid:016X}", cuda_ordinal=match)
    if adapters:
        return str(max(adapters, key=lambda g: (any(key and key == g[4] for _,key in cuda),g[3]))[0])
    return "cpu"


def predict_sampled(volume, spacing, task, samples, only):
    # Observe the actual normalized grid. In CPU-only mode stop before model loading.
    inference = engine.inference
    original = inference.blend
    attr = "IsolatedPredictor" if WINDOWS else "Predictor"
    predictor = getattr(inference, attr)

    class Captured(Exception):
        pass

    def tap(x, size, *args):
        samples[task] = cpubench.capture(x, size)
        if only:
            raise Captured()
        return original(x, size, *args)

    class SkipModel:
        device = "none"
        fallback = False

        def __init__(self, *args):
            pass

        def close(self):
            pass

    try:
        inference.blend = tap
        if only:
            setattr(inference, attr, SkipModel)
        return engine.predict(volume, spacing, task)
    except Captured:
        return None
    finally:
        inference.blend = original
        setattr(inference, attr, predictor)


def run(path, only):
    if WINDOWS:
        mask, fast = hardware.topology()
        hardware.bind(mask)
        available = hardware.free_gib()
    else:
        physical, memory = hardware.mac_info()
        mask = fast = (1 << physical)-1  # count only, macOS schedules workers
        available = memory

    if WINDOWS:
        report("cpu", logical=os.cpu_count(), physical=mask.bit_count(), highest_class=fast.bit_count(),
               affinity=hex(mask), highest_affinity=hex(fast), free_gib=round(available, 1))
    else:
        report("cpu", logical=os.cpu_count(), physical=physical, memory_gib=round(memory, 1))
    for key in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS",
                "NUMEXPR_NUM_THREADS", "VTK_SMP_MAX_THREADS"):
        os.environ[key] = "1"
    os.environ["LUNG_RUNTIME"] = str(ROOT)
    if WINDOWS:
        os.environ["LUNG_DEVICE"] = diagnose()
        report("inference_selection", directml=os.environ["LUNG_DEVICE"])

    report("versions", **measure("imports", load))
    def timing(stage, duration, task=0, backend="none", fallback=False):
        report("network", stage=stage, task=task, ms=duration//1000000,
               backend=backend.split()[0].split("（")[0], fallback=int(fallback))
    engine.inference.record = timing
    engine.progress = quiet
    group = measure("scan", engine.scan, path)[0]
    volume = measure("read_cold", engine.read, path, group)
    repeated = measure("read_warm", engine.read, path, group)
    report("warm_read_check", identical_hu=np.array_equal(volume, repeated))
    del repeated
    if available < 6:
        raise MemoryError()
    if WINDOWS:
        engine.inference.prepare_windows(ROOT, quiet)
    spacing = group[0]["spacing"]
    def progress(percent, stage):
        if " · " in stage and "/" in stage:
            count = stage.split(" · ")[-1]
            if count.split("/")[0].isdigit() and int(count.split("/")[0]) % 20 == 1:
                print("  ", int(percent), "%", flush=True)
    engine.progress = progress
    samples = {}
    if WINDOWS and os.environ["LUNG_DEVICE"] == "cpu":
        only = True
    report("mode", cpu_only=only)
    labels = measure("sample117" if only else "predict117", predict_sampled, volume, spacing, 117, samples, only)
    if WINDOWS and not only:
        report("device117", actual=os.environ["LUNG_DEVICE"])
    lobes = measure("sample291" if only else "predict291", predict_sampled, volume, spacing, 291, samples, only)
    if WINDOWS and not only:
        report("device291", actual=os.environ["LUNG_DEVICE"])
    engine.progress = quiet
    valid = True
    if not only:
        free = hardware.free_gib() if WINDOWS else memory * 0.8
        valid = geometry_trials(labels, lobes, spacing, mask, fast, free, (path, group, volume))
        del labels, lobes
    del volume
    if not WINDOWS and not only:
        import torch
        if torch.backends.mps.is_available():
            torch.mps.empty_cache()
    budget = hardware.free_gib() if WINDOWS else memory * 0.75
    return cpubench.run(samples, ROOT, mask, fast, budget, report) and valid


def geometry_trials(labels, lobes, spacing, mask, fast, free, source):
    # Three simultaneous EDTs dominate memory. Leave headroom for the parent,
    # copied masks, native temporaries, the desktop and the graphics driver.
    reserve = 3 + (labels.nbytes * 10) / 2**30
    per_process = max(2.5, labels.nbytes * 40 / 2**30)
    if free < reserve + per_process:
        raise MemoryError()
    # Only the three layer jobs run EDT. Additional jobs rasterize single trees.
    layers = min(3, int((free-reserve)/per_process))
    extra = max(0, int((free-reserve-3*per_process)/1.3))
    limit = min(12 if WINDOWS else 8, mask.bit_count(), layers+extra)
    report("budget", usable_gib=round(free, 1), max_workers=limit)
    return trials(labels, lobes, spacing, mask, fast, limit, source)


def main():
    global LOG
    args = [arg for arg in sys.argv[1:] if arg != "--cpu-only"]
    path = args[0] if args else (hardware.choose() if WINDOWS else hardware.mac_choose())
    if not path:
        return
    log = ROOT / strftime("PostBench2-%Y%m%d-%H%M%S.log")
    print("日志文件", log.name)
    with log.open("x", encoding="utf8") as LOG:
        start = perf_counter()
        report("PostBench", version=2, platform=sys.platform, build=sys.getwindowsversion().build if WINDOWS else os.uname().release)
        try:
            valid = run(path, "--cpu-only" in sys.argv[1:])
        except Exception as exc:
            import traceback
            frame = traceback.extract_tb(exc.__traceback__)[-1]
            report("aborted", error=type(exc).__name__, line=frame.lineno, winerror=getattr(exc, "winerror", 0))
            print("测试中止，请保留日志。")
            return 1
        report("complete", elapsed_ms=ms(perf_counter()-start), all_valid=valid)
        print("测试结束，请只回传 PostBench 日志。")


if __name__ == "__main__":
    mp.freeze_support()
    sys.exit(main())
