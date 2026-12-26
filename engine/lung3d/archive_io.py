from concurrent.futures import ThreadPoolExecutor
import io
import json
import zipfile
import os
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image


def jpeg(slice_, width=1500, level=-600, quality=85):
    buf = io.BytesIO()
    Image.fromarray(
        np.clip((slice_.astype("f") - level) * 255 / width + 127.5, 0, 255).astype(
            "uint8"
        )
    ).save(buf, "JPEG", quality=quality)
    return buf.getvalue()


def manifest(meta, points, anatomy=None):
    targets = []
    for pt in points:
        xyz = np.array(pt["xyz"])
        if not ((xyz >= 0) & (xyz < np.array(meta["shape"]))).all():
            raise ValueError("标记超出影像范围")
        targets.append(
            dict(
                **pt,
                lpsMM=(xyz * meta["spacing"] + meta["origin"]).tolist(),
            )
        )
    return dict(
        meta,
        version=1,
        **({"regions": {"file":"regions.glb", "lobes":"Dataset291 fold 0",
                         "segments":"estimated from distal branches v1"}} if anatomy else {}),
        targets=targets,
        window=[1500, -600],
        network="Dataset117 fold 0",
        glbAxes="metres from voxel 0,0,0: +L,+S,-P",
    )


def package(meta, v, points, mesh, original=None, anatomy=None, lobar=None, *, progress):
    info = manifest(meta, points, anatomy)
    buf = io.BytesIO()
    with ThreadPoolExecutor(min(os.cpu_count() or 1, 8)) as pool, zipfile.ZipFile(buf, "w") as archive:
        # Python 3.12 Executor.map eagerly submits its entire input.
        images = pool.map(jpeg, v[:32])
        archive.writestr("manifest.json", json.dumps(info))
        archive.writestr("model.glb", mesh, zipfile.ZIP_DEFLATED, compresslevel=1)
        if lobar:
            archive.writestr("lobar.glb", lobar, zipfile.ZIP_DEFLATED, compresslevel=1)
        if anatomy:
            archive.writestr("regions.glb", anatomy, zipfile.ZIP_DEFLATED, compresslevel=1)
        if original is not None:
            archive.writestr("surface.glb", original, zipfile.ZIP_DEFLATED, compresslevel=1)
        for i in range(len(v)):
            if i and i % 32 == 0:
                images = pool.map(jpeg, v[i:i+32])
            if i % 8 == 0:
                progress(93 + 7 * i / len(v), "压缩轴位影像")
            archive.writestr(f"ct/{i}.jpg", next(images))
    return buf.getvalue()


def open_model(path):
    path = Path(path)
    if path.stat().st_size > 500_000_000:
        raise ValueError("模型包过大")
    data = path.read_bytes()
    archive = zipfile.ZipFile(io.BytesIO(data))
    if sum(i.file_size for i in archive.infolist()) > 700_000_000:
        raise ValueError("模型包过大")
    meta = json.loads(archive.read("manifest.json"))
    if meta["version"] != 1:
        raise ValueError("不支持此版本")
    mesh = archive.read("model.glb")
    original = archive.read("surface.glb") if "surface.glb" in archive.namelist() else None
    anatomy = archive.read("regions.glb") if "regions.glb" in archive.namelist() else None
    lobar = archive.read("lobar.glb") if "lobar.glb" in archive.namelist() else None
    return data, archive, meta, mesh, original, anatomy, lobar


def save_model(path, data, meta, points, anatomy):
    with tempfile.NamedTemporaryFile(dir=Path(path).parent, delete=False) as temp:
        staged = Path(temp.name)
    try:
        if not points:
            staged.write_bytes(data)
        else:
            with zipfile.ZipFile(io.BytesIO(data)) as src, zipfile.ZipFile(staged, "w") as dst:
                dst.writestr("manifest.json", json.dumps(manifest(meta, points, anatomy)))
                for item in src.infolist():
                    if item.filename != "manifest.json":
                        dst.writestr(item.filename, src.read(item), item.compress_type)
        os.replace(staged, path)
    finally:
        staged.unlink(missing_ok=True)
