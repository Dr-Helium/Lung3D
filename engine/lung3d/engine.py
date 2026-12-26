import base64, io, json, os, sys, traceback
from pathlib import Path
from threading import Lock, Thread
import numpy as np
from PIL import Image

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import archive_io
import dicom_io
import geometry as surfaces
import inference
import parallel
from time import monotonic_ns
from inference.timing import timed, record, write
from inference.diagnostics import emit, failure
from archive_io import jpeg
from dicom_io import import_grid
from lesions import segment, refine

root = Path(os.environ.get("LUNG_RUNTIME", Path(__file__).parent))


output_lock = Lock()


def send(**event):
    line = json.dumps(event, ensure_ascii=False)
    with output_lock:
        print(line, file=sys.__stdout__, flush=True)


def progress(p, stage):
    send(percent=int(p), stage=stage)


def scan(path):
    return dicom_io.scan(path, progress)


def read(path, group):
    return dicom_io.read(path, group, progress)


def geometry(labels, spacing):
    return surfaces.geometry(labels, spacing, progress)


def package(meta, v, points, mesh, original=None, anatomy=None, lobar=None):
    return archive_io.package(meta, v, points, mesh, original, anatomy, lobar, progress=progress)


def predict(v, spacing, task=117):
    return inference.predict(v, spacing, task, root, progress)


def predict_lobes(v, spacing):
    return predict(v, spacing, task=291)


def encode(data):
    return base64.b64encode(data).decode()


def log_exception():
    if sys.platform == "win32":
        emit("error", *failure(sys.exc_info()[1]))
    else:
        traceback.print_exc()


def run():
    sys.stdout = sys.stderr
    emit("startup", *sys.version_info[:3], *map(int, np.__version__.split(".")[:2]))
    v = data = archive = mesh = labels = original = anatomy = lobar = None
    job = workers = None

    def release():
        nonlocal workers
        if workers is not None:
            workers.close()
            workers = None

    def start_workers(shape):
        nonlocal workers
        if __name__ == "__main__" and shape[0] >= 32 and np.prod(shape) <= dicom_io.MAX_VOXELS:
            try:
                workers = parallel.Workers(shape)
                write("geometry_workers", workers.count)
            except Exception:
                log_exception()

    def reconstruct(start, cached):
        nonlocal labels, mesh, data, original, anatomy, lobar
        try:
            if mesh is None:
                labels = predict(v, meta["spacing"])
                try:
                    lobes = predict_lobes(v, meta["spacing"])
                except Exception:
                    log_exception()
                    lobes = None
                if workers is None:
                    start_workers(v.shape)
                if lobes is not None and workers and workers.pool:
                    try:
                        with timed("parallel"):
                            original, mesh, anatomy, lobar = parallel.reconstruct(
                                workers, labels, lobes, meta["spacing"], progress)
                    except Exception:
                        log_exception()
                release()
                if mesh is None:
                    terminals = {}
                    with timed("surface"):
                        surface = geometry(labels, meta["spacing"])
                    try:
                        from tubes import schematic, lobar_meshes
                        branches = {}
                        with timed("tree"):
                            mesh = schematic(labels, meta["spacing"], progress, terminals, branches)
                        original = surface
                    except Exception:
                        # A missing or degenerate skeleton must not block surface review.
                        log_exception()
                        mesh = surface
                    if lobes is not None:
                        try:
                            from regions import regions
                            with timed("regions"):
                                anatomy = regions(lobes, meta["spacing"], terminals, progress)
                        except Exception:
                            log_exception()
                        if anatomy and original:
                            try:
                                with timed("lobar"):
                                    lobar = lobar_meshes(branches, lobes, meta["spacing"], progress)
                            except Exception:
                                log_exception()
                if os.getenv("LUNG_TIMING") != "stderr":
                    del lobes
            with timed("package"):
                data = package(meta, v, [], mesh, original, anatomy, lobar)
            record("cached" if cached else "total", monotonic_ns() - start)
            if not cached and os.getenv("LUNG_TIMING") == "stderr":
                # Benchmark only. Compare outputs outside the timed section.
                from hashlib import sha256
                for name, value in (("labels", labels), ("lobes", lobes), ("mesh", mesh),
                                    ("surface", original), ("regions", anatomy), ("lobar", lobar)):
                    if value is not None:
                        print("L3D digest", name, sha256(value).hexdigest(), file=sys.stderr, flush=True)
            if sys.platform == "win32":
                send(computeDevice=os.environ["LUNG_DEVICE"], smooth=bool(original), lobar=bool(lobar))
            send(model=encode(mesh), original=encode(original) if original else None, regions=encode(anatomy) if anatomy else None, lobar=encode(lobar) if lobar else None, size=len(data))
        except Exception as err:
            log_exception()
            send(buildError=str(err)[:180] or "重建失败，请重试")

        finally:
            release()

    lines = sys.stdin
    if sys.platform == "win32" and os.environ.get("LUNG_PIPE") == "1":
        from windows_input import commands
        lines = commands(lambda: job is not None and job.is_alive())
        emit("pipe_ready")
    for line in lines:
        try:
            req = json.loads(line)
            op = req["op"]
            # The source volume is read-only while the worker runs.
            if job is not None and op != "slice":
                job.join()
                job = None
            if op == "open":
                release()
                path = req["path"]
                v = data = archive = mesh = labels = original = anatomy = lobar = None
                if path.lower().endswith(".lung3d") and not os.path.isdir(path):
                    data, archive, meta, mesh, original, anatomy, lobar = archive_io.open_model(path)
                    send(meta=meta, model=encode(mesh), original=encode(original) if original else None, regions=encode(anatomy) if anatomy else None, lobar=encode(lobar) if lobar else None, size=len(data))
                else:
                    with timed("scan"):
                        groups = scan(path)
                    send(groups=[g[0] for g in groups])
            elif op == "select":
                meta = groups[req["index"]][0]
                with timed("read"):
                    release()
                    group = groups[req["index"]]
                    if "shape" in meta:
                        start_workers(meta["shape"][::-1])
                    if workers and workers.pool:
                        try:
                            v = dicom_io.read(path, group, progress, workers.pool)
                        except Exception:
                            log_exception()
                            release()
                            v = read(path, group)
                    else:
                        v = read(path, group)
                emit("volume", v.nbytes >> 20)
                send(meta=meta)
            elif op == "slice":
                z = req["z"]
                img = (
                    archive.read(f"ct/{z}.jpg")
                    if archive
                    else jpeg(v[z], *req["window"], quality=97)
                )
                vessels = None
                if req.get("vessels") and labels is not None:
                    overlay = np.zeros((*labels[z].shape, 4), np.uint8)
                    overlay[labels[z] == 3] = [55, 127, 250, 145]
                    overlay[labels[z] == 4] = [250, 81, 93, 145]
                    buf = io.BytesIO()
                    Image.fromarray(overlay).save(buf, "PNG", compress_level=1)
                    vessels = encode(buf.getvalue())
                send(image=encode(img), seq=req["seq"], vessels=vessels)
            elif op == "segment":
                if mesh is None or labels is None:
                    raise ValueError("请先重建血管和气道")
                point = segment(v, meta["spacing"], req["seed"])
                send(lesion=refine(point, labels))
            elif op == "build":
                start = monotonic_ns()
                if req.get("device") == "cpu":
                    release()
                if sys.platform == "darwin":
                    os.environ["LUNG_DEVICE"] = "cpu" if req.get("device") == "cpu" else "auto"
                if sys.platform == "win32":
                    os.environ["LUNG_DEVICE"] = str(req.get("device", "0"))
                    try:
                        with timed("prepare"):
                            inference.prepare_windows(root, progress)
                    except Exception as err:
                        log_exception()
                        send(buildError="初始化预处理失败 · " + str(err)[:140])
                        continue
                job = Thread(target=reconstruct, args=(start, mesh is not None), name="reconstruction")
                job.start()
            elif op == "save":
                if archive is not None:
                    raise ValueError("已打开的模型包仅供查看")
                archive_io.save_model(req["path"], data, meta, req["points"], anatomy)
                send(saved=True)
        except Exception as err:
            log_exception()
            send(error=str(err)[:180] or "处理失败，请检查文件")


    if job:
        job.join()
    release()


if __name__ == "__main__":
    if sys.platform == "darwin" and os.getpgrp() != os.getpid():
        os.setpgrp()
    run()
