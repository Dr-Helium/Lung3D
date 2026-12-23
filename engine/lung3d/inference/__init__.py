import json

import numpy as np

from .pytorch import Predictor
from .sliding_window import blend


def predict(v, spacing, task, root, progress):
    lobes = task == 291
    stage = "分割肺叶" if lobes else "分割血管与气道"
    progress(64 if lobes else 1, "载入肺叶分割网络" if lobes else "载入气道与血管分割网络")
    from scipy.ndimage import gaussian_filter
    from scipy.ndimage import zoom

    folder = root / "weights" / f"Dataset{task}"
    q = json.loads((folder / "inference.json").read_text())
    net = Predictor(folder, q)
    scale = np.array(spacing[::-1]) / q["spacing"]
    if np.prod(np.ceil(scale * v.shape)) > 145000000:
        raise ValueError("物理范围过大，请选择胸部 CT")
    x = gaussian_filter(
        v.clip(-1200, 3000), np.array([0.32, 0.49, 0.49]) / spacing[::-1]
    )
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

    def report(done, total):
        progress(
            (65 if lobes else 3) + (12 if lobes else 60) * done / total,
            f"{stage} · {net.device.upper()} · {done}/{total}",
        )

    lab = blend(x, size, q["classes"], net, report)
    del x, net
    lab = lab[:orig[0], :orig[1], :orig[2]]
    if lobes:
        lab = np.where((lab>=10)&(lab<=14), lab-9, 0)
    return zoom(
        lab.astype("uint8")[:, ::-1, ::-1],
        np.array(v.shape) / orig,
        order=0,
        grid_mode=True,
        mode="nearest",
    )
