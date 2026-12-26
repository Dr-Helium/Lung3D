from functools import lru_cache
import json
import os
import sys

import numpy as np

if sys.platform == "win32":
    from .isolated import IsolatedPredictor
else:
    from .pytorch import Predictor
from .sliding_window import blend, starts
from .diagnostics import emit
from time import monotonic_ns
from .timing import record


@lru_cache(maxsize=2)
def _configuration(folder):
    return json.loads((folder / "inference.json").read_text(encoding="utf-8"))


def prepare_windows(root, progress):
    # Resolve native extensions and settings on the command thread before
    # starting reconstruction. A model-only viewing session needs neither.
    progress(1, "初始化影像处理组件")
    emit("scipy_start")
    from scipy.ndimage import gaussian_filter, zoom
    emit("scipy_ready")
    progress(1, "读取分割配置")
    for task in (117, 291):
        emit("config", task)
        try:
            _configuration(root / "weights" / f"Dataset{task}")
        except (OSError, ValueError):
            if task == 117:
                raise
            # The existing lobe pass tolerates an unavailable optional model.
            emit("config_unavailable", task)
    emit("prepared")


def predict(v, spacing, task, root, progress):
    lobes = task == 291
    emit("network", task)
    stage = "分割肺叶" if lobes else "分割血管与气道"
    progress(64 if lobes else 1, "载入肺叶分割网络" if lobes else "载入气道与血管分割网络")
    from scipy.ndimage import gaussian_filter
    from scipy.ndimage import zoom

    folder = root / "weights" / f"Dataset{task}"
    q = _configuration(folder)
    emit("grid", task)
    windows = sys.platform == "win32"
    cpu = os.getenv("LUNG_DEVICE") == "cpu" and (windows or (folder / "network.onnx").is_file())
    if not windows and not cpu:
        start = monotonic_ns()
        net = Predictor(folder, q)
        record("init", monotonic_ns() - start, task, net.device, net.fallback)
    start = monotonic_ns()
    scale = np.array(spacing[::-1]) / q["spacing"]
    if np.prod(np.ceil(scale * v.shape)) > 145000000:
        raise ValueError("物理范围过大，请选择胸部 CT")
    if windows:
        progress(64 if lobes else 1, "CT 预处理 · 高斯滤波")
    x = gaussian_filter(
        v.clip(-1200, 3000), np.array([0.32, 0.49, 0.49]) / spacing[::-1]
    )
    if windows:
        progress(64 if lobes else 2, "CT 预处理 · 重采样")
    x = zoom(
        x[:, ::-1, ::-1].astype("f"), scale, order=1, grid_mode=True, mode="nearest"
    )
    spec = q["intensity"]
    np.clip(x, spec["percentile_00_5"], spec["percentile_99_5"], out=x)
    x -= spec["mean"]
    x /= spec["std"]
    size = q["patch_size"]
    orig = x.shape
    if any(n > length for length, n in zip(orig, size)):
        x = np.pad(x, [(0, max(0, n - length)) for length, n in zip(orig, size)])

    record("preprocess", monotonic_ns() - start, task)
    percent = 65 if lobes else 3

    def report(done, total):
        nonlocal percent
        percent = (65 if lobes else 3) + (12 if lobes else 60) * done / total
        progress(
            percent,
            f"{stage} · {net.device.upper()} · {done}/{total}",
        )

    start = monotonic_ns()
    if cpu:
        from .cpu import CpuGroup
        from scheduling import resources, cpu_plan
        count = int(np.prod([len(starts(n, w)) for n, w in zip(x.shape, size)]))
        plan = cpu_plan(*resources(), count)
        retry = False
        while True:
            try:
                with CpuGroup(folder, q, lambda text: progress(percent, text), plan) as net:
                    net.fallback = retry
                    lab = blend(x, size, q["classes"], net, report)
                break
            except (MemoryError, RuntimeError, OSError, EOFError) as exc:
                from .diagnostics import failure
                emit("error", *failure(exc))
                if len(plan) == 1:
                    if windows:
                        raise
                    net = Predictor(folder, q, device="cpu")
                    net.fallback = True
                    net.init_ns = monotonic_ns() - start
                    lab = blend(x, size, q["classes"], net, report)
                    break
                retry = True
                progress(percent, "CPU 并行计算失败，降低并发后重试")
                plan = cpu_plan(*resources(), len(plan) // 2)
    elif windows:
        emit("memory", x.nbytes >> 20, (q["classes"] * size[0] * x.shape[1] * x.shape[2] * 4) >> 20,
             (q["classes"] * int(np.prod(size)) * 4) >> 20)
        progress(percent, "分配图块内存")
        net = IsolatedPredictor(folder, q, lambda text: progress(percent, text))
        try:
            lab = blend(x, size, q["classes"], net, report)
        finally:
            net.close()
    else:
        lab = blend(x, size, q["classes"], net, report)
    init = net.init_ns if windows or cpu else 0
    if windows or cpu:
        record("init", init, task, net.device, net.fallback)
    record("infer", monotonic_ns() - start - init, task, net.device, net.fallback)
    start = monotonic_ns()
    emit("restore", task)
    del x, net
    lab = lab[:orig[0], :orig[1], :orig[2]]
    if lobes:
        lab = np.where((lab>=10)&(lab<=14), lab-9, 0)
    result = zoom(
        lab.astype("uint8")[:, ::-1, ::-1],
        np.array(v.shape) / orig,
        order=0,
        grid_mode=True,
        mode="nearest",
    )
    record("restore", monotonic_ns() - start, task)
    emit("finish", task)
    return result
