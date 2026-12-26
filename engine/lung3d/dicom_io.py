from collections import deque
import io
import numpy as np
import pydicom

import dicom_source

MAX_VOXELS = 260_000_000


def import_grid(meta):
    """Preserve the physical field of view when pooling 2x2 pixel centres."""
    w, h, n = meta["shape"]
    if w != 1024 or h != 1024 or w*h*n <= MAX_VOXELS:
        return meta
    dx, dy, dz = meta["spacing"]
    x, y, z = meta["origin"]
    return dict(meta, sourceShape=list(meta["shape"]), shape=[w//2, h//2, n],
                spacing=[2*dx, 2*dy, dz], origin=[x+dx/2, y+dy/2, z])


def scan(path, progress):
    groups = {}

    def report(percent):
        progress(percent, "检索 CT 序列")

    for entry, stream in dicom_source.entries(path, report):
        try:
            s = pydicom.dcmread(stream, stop_before_pixels=True, force=True)
            if s.Modality != "CT" or int(getattr(s, "NumberOfFrames", 1)) != 1:
                continue
            if not np.allclose(
                s.ImageOrientationPatient, [1, 0, 0, 0, 1, 0], atol=0.0001
            ):
                continue
            key = (
                str(s.SeriesInstanceUID),
                int(s.Rows),
                int(s.Columns),
                *map(float, s.PixelSpacing),
            )
            groups.setdefault(key, []).append(
                (
                    tuple(map(float, s.ImagePositionPatient)),
                    entry,
                    str(getattr(s, "SeriesNumber", "–")),
                )
            )
        except Exception:
            continue
    valid = []
    for (_, h, w, dy, dx), rows in groups.items():
        if len(rows) < 3 or min(dx, dy) <= 0:
            continue
        rows.sort(key=lambda r: r[0][2])
        coords = np.array([r[0] for r in rows])
        dz = np.diff(coords[:, 2]).mean()
        if dz <= 0 or not np.allclose(
            coords,
            coords[0] + np.arange(len(rows))[:, None] * [0, 0, dz],
            atol=0.05,
            rtol=0,
        ):
            continue
        meta = dict(
            shape=[w, h, len(rows)],
            spacing=[dx, dy, float(dz)],
            origin=coords[0].tolist(),
            number=rows[0][2],
        )
        valid.append((import_grid(meta), [r[1] for r in rows]))
    if not valid:
        raise ValueError("未找到等间距、无缺层的标准轴位单帧 CT 序列")
    return sorted(valid, key=lambda a: -len(a[1]))


def read(path, group, progress, workers=None):
    meta, ids = group
    if np.prod(meta["shape"]) > MAX_VOXELS:
        raise ValueError("序列过大，请缩小扫描范围")
    w, h, n = meta["shape"]
    pool = "sourceShape" in meta
    stage = "读取轴位影像 · 1024 → 512" if pool else "读取轴位影像"
    v = np.empty((n, h, w), np.int16)
    pending = deque()
    positions = {entry: i for i, entry in enumerate(ids)}
    for entry, stream in dicom_source.entries(path, lambda _: None, positions):
        i = positions.pop(entry)
        done = n - len(positions) - 1
        if done % 8 == 0:
            progress(100 * done / n, stage)
        if workers is None:
            v[i] = decode(stream, pool, h, w)
        else:
            pending.append((i, workers.apply_async(decode, (io.BytesIO(stream.read()), pool, h, w))))
            if len(pending) >= 16:
                index, future = pending.popleft()
                v[index] = future.get(timeout=60)
    for index, future in pending:
        v[index] = future.get(timeout=60)
    if positions:
        raise ValueError(dicom_source.CHANGED)
    return v


def decode(stream, pool, h, w):
    s = pydicom.dcmread(stream, force=True)
    hu = s.pixel_array.astype("f") * float(s.RescaleSlope) + float(s.RescaleIntercept)
    if pool:
        # Pool in HU before windowing. Never allocate a full 1024-wide volume.
        hu = np.rint(hu.reshape(h, 2, w, 2).mean(axis=(1, 3)))
    return np.clip(hu, -32768, 32767).astype(np.int16)
