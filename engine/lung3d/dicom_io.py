import io
import zipfile

import numpy as np
import pydicom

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
    with zipfile.ZipFile(path) as archive:
        files = archive.infolist()
        if len(files) > 20000 or sum(f.file_size for f in files) > 8 * 1024**3:
            raise ValueError("压缩包过大，请单独导出目标 CT 序列")
        for i, f in enumerate(files):
            if i % 40 == 0:
                progress(100 * i / len(files), "检索 CT 序列")
            if f.is_dir() or f.file_size > 32000000 or "__MACOSX" in f.filename:
                continue
            try:
                with archive.open(f) as stream:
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
                        i,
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


def read(path, group, progress):
    meta, ids = group
    if np.prod(meta["shape"]) > MAX_VOXELS:
        raise ValueError("序列过大，请缩小扫描范围")
    w, h, n = meta["shape"]
    pool = "sourceShape" in meta
    stage = "读取轴位影像 · 1024 → 512" if pool else "读取轴位影像"
    v = np.empty((n, h, w), np.int16)
    with zipfile.ZipFile(path) as archive:
        files = archive.infolist()
        for i, index in enumerate(ids):
            if i % 8 == 0:
                progress(100 * i / len(ids), stage)
            s = pydicom.dcmread(io.BytesIO(archive.read(files[index])), force=True)
            hu = s.pixel_array.astype("f") * float(s.RescaleSlope) + float(s.RescaleIntercept)
            if pool:
                # Pool in HU before windowing. Never allocate a full 1024-wide volume.
                hu = np.rint(hu.reshape(h, 2, w, 2).mean(axis=(1, 3)))
            v[i] = np.clip(hu, -32768, 32767)
    return v
