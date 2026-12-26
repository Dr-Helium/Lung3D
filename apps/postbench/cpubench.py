"""Bounded, isolated ONNX CPU experiments. No CT pixels or scores on disk."""
import json
import math
import multiprocessing as mp
import os
import sys
import time

import hardware


def geometry_workers(n, limit):
    return min(limit, 8, n if n <= 2 else n - 1)


def plans(mask, fast, max_jobs):
    n = mask.bit_count()
    configs = [(1, min(7, n), mask), (1, n, mask)]
    if fast != mask:
        configs.append((1, fast.bit_count(), fast))
    for jobs in (2, 3, 4, 6, 8):
        if jobs <= max_jobs and n // jobs >= 2:
            configs.append((jobs, n // jobs, mask))
    return list(dict.fromkeys(configs))


def split_masks(mask, fast, jobs):
    # Distribute highest-class cores evenly before assigning efficiency cores.
    bits = [1 << i for i in range(mask.bit_length()) if mask & (1 << i)]
    bits.sort(key=lambda b: not (b & fast))
    return [sum(bits[i::jobs]) for i in range(jobs)]


def capture(x, size):
    import numpy as np
    from inference.sliding_window import starts
    from itertools import product
    positions = list(product(*(starts(n, width) for n, width in zip(x.shape, size))))
    # Warm-up and two measured inputs from the same grid as full reconstruction.
    patches = []
    for fraction in (0.5, 0.25, 0.75):
        pos = positions[round((len(positions)-1)*fraction)]
        patches.append(x[tuple(slice(i, i+w) for i, w in zip(pos, size))])
    return np.stack(patches).astype("f", copy=False), len(positions)


def peak_mib():
    if sys.platform != "win32":
        import resource
        return int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 2**20)
    import ctypes as c
    fields = (c.c_size_t * 9)()
    if not c.windll.psapi.GetProcessMemoryInfo(c.c_void_p(-1), c.byref(fields), c.sizeof(fields)):
        raise OSError("working set")
    return fields[1] >> 20  # PeakWorkingSetSize after two DWORD fields


def worker(pipe, root, task, threads, mask, shape, inputs, outputs, slot):
    try:
        if sys.platform == "win32":
            hardware.bind(mask)
        import numpy as np
        if sys.platform == "darwin":
            sys.path.insert(0, str(root / "cpu"))
        import onnxruntime as ort
        patches = np.frombuffer(inputs, np.float32).reshape(shape)
        result = np.frombuffer(outputs, np.uint8).reshape(-1, 2, *shape[1:])[slot]
        folder = root / "weights" / f"Dataset{task}"
        cfg = json.loads((folder / "inference.json").read_text(encoding="utf8"))
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = threads
        net = ort.InferenceSession(str(folder / "network.onnx"), opts, providers=["CPUExecutionProvider"])
        if net.get_providers() != ["CPUExecutionProvider"]:
            raise RuntimeError("unexpected backend")

        def forward(patch):
            scores, = net.run(["scores"], {"patch": patch[None, None]})
            if scores.shape != (1, cfg["classes"], *shape[1:]) or not np.isfinite(scores).all():
                raise ValueError("scores")
            return scores[0]

        forward(patches[0])
        pipe.send(("warm", peak_mib()))
        pipe.recv()
        cpu = time.process_time()
        infer = 0.
        for i, patch in enumerate(patches[1:]):
            start = time.perf_counter()
            scores = forward(patch)
            infer += time.perf_counter() - start
            result[i] = scores.argmax(axis=0)
            del scores
        pipe.send(("done", infer, time.process_time()-cpu, peak_mib()))
    except Exception as exc:
        pipe.send(("error", type(exc).__name__))
    finally:
        pipe.close()


def experiment(root, task, patches, jobs, threads, masks, deadline):
    import numpy as np
    ctx = mp.get_context("spawn")
    inputs = ctx.RawArray("f", patches.size)
    np.frombuffer(inputs, np.float32)[:] = patches.ravel()
    outputs = ctx.RawArray("B", jobs * 2 * math.prod(patches.shape[1:]))
    processes, pipes = [], []

    def receive(pipe, expected):
        if not pipe.poll(max(0, deadline-time.perf_counter())):
            raise TimeoutError()
        data = pipe.recv()
        if data[0] != expected:
            raise RuntimeError(data[1])
        return data

    start = time.perf_counter()
    try:
        for slot, affinity in enumerate(masks):
            parent, child = ctx.Pipe()
            pipes.append(parent)
            proc = ctx.Process(target=worker, daemon=True,
                               args=(child, root, task, threads, affinity, patches.shape, inputs, outputs, slot))
            proc.start()
            child.close()
            processes.append(proc)
        for pipe in pipes:
            receive(pipe, "warm")
        ready = time.perf_counter()
        for pipe in pipes:
            pipe.send(True)
        metrics = [receive(pipe, "done") for pipe in pipes]
        elapsed = time.perf_counter() - ready
        return (np.frombuffer(outputs, np.uint8).reshape(jobs, -1).copy(),
                dict(warm_ms=round(1000*(ready-start)), wall_ms=round(1000*elapsed),
                     patches_s=round(2*jobs/elapsed, 4), mean_forward_ms=round(500*sum(m[1] for m in metrics)/jobs),
                     cores=round(sum(m[2] for m in metrics)/elapsed, 2),
                     sum_peak_mib=sum(m[3] for m in metrics)))
    finally:
        for pipe in pipes:
            pipe.close()
        for proc in processes:
            proc.join(0.3)
            if proc.is_alive():
                proc.kill()
                proc.join(3)
            if not proc.is_alive():
                proc.close()


def run(samples, root, mask, fast, available, report):
    success = True
    for task, (patches, total) in samples.items():
        reference = None
        limit = 1
        scores = []
        deadline = time.perf_counter() + 180
        report("cpu_begin", task=task, backend="ORT_CPU", grid=total, measured_per_worker=2)
        for jobs, threads, affinity in plans(mask, fast, 8):
            mode = f"{jobs}x{threads}" + ("_P" if affinity != mask else "")
            if time.perf_counter() >= deadline:
                report("cpu_budget_end", task=task)
                break
            if jobs > limit:
                report("cpu_skip", task=task, mode=mode, reason="memory")
                continue
            report("cpu_trial", task=task, mode=mode)
            try:
                labels, metrics = experiment(root, task, patches, jobs, threads,
                                             split_masks(affinity, fast, jobs), deadline)
                if reference is None:
                    reference = labels[0].copy()
                    per_worker = max(4, 1.4*metrics["sum_peak_mib"]/1024)
                    limit = max(1, int((available-4)/per_worker))
                    report("cpu_limit", task=task, workers=limit, reserve_gib=4)
                agree = float((labels == reference).mean(axis=1).min())
                valid = agree >= 0.999
                report("cpu_result", task=task, mode=mode, **metrics, agreement=round(agree, 8),
                       valid=valid, estimated_grid_s=round(total/metrics["patches_s"], 1))
                if valid:
                    scores.append((metrics["patches_s"], mode))
                else:
                    success = False
            except Exception as exc:
                report("cpu_failed", task=task, mode=mode, error=type(exc).__name__)
                success = False
                if not scores or isinstance(exc, TimeoutError):
                    break
                limit = min(limit, jobs-1)
        if scores:
            speed, best = max(scores)
            report("cpu_best_sample", task=task, mode=best, speedup=round(speed / scores[0][0], 3),
                   completed=len(scores))
        else:
            success = False
    return success
