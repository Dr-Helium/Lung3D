"""Experimental geometry jobs. Nothing here is imported by the desktop engine."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from time import perf_counter, process_time
import io
import numpy as np
import trimesh
from scipy import ndimage as nd
from skimage.measure import marching_cubes

import tubes
import regions

LAYERS = ((3, "PA", "377ffa", "1545d6"), (4, "PV", "fa515d", "d42619"),
          (1, "Airway", "edece5", "eaeae8"))
original_filter = tubes.gaussian_filter


def threaded_filter(x, sigma, threads):
    # Split along an axis other than the filtering axis. No halos or seams.
    if threads < 2 or x.size < 500000:
        return original_filter(x, sigma)
    dst = np.empty_like(x)
    with ThreadPoolExecutor(threads) as pool:
        for axis in range(3):
            split = 1 if axis == 0 else 0
            def apply(pair):
                src, out = pair
                nd.gaussian_filter1d(src, sigma, axis=axis, output=out)
            pairs = zip(np.array_split(x, threads, split), np.array_split(dst, threads, split))
            list(pool.map(apply, pairs))
            x = dst
    return dst


@contextmanager
def filters(threads):
    previous = tubes.gaussian_filter
    tubes.gaussian_filter = lambda x, sigma: threaded_filter(x, sigma, threads)
    try:
        yield
    finally:
        tubes.gaussian_filter = previous


def layer(labels, spacing, spec, threads):
    # Reuse one connected-component pass for both the raw surface and the tree.
    c, name, color, _ = spec
    step = np.asarray(spacing[::-1])
    start = perf_counter()
    mask = labels == c
    bounds = nd.find_objects(mask.view("uint8"), max_label=1)[0]
    offset = np.array([s.start for s in bounds])
    cc, n = nd.label(mask[bounds], structure=np.ones((3, 3, 3)))
    del mask
    sizes = np.bincount(cc.ravel(), minlength=n+1)[1:]
    boxes = nd.find_objects(cc, max_label=n)
    keep = np.r_[False, sizes * np.prod(spacing) >= 15]
    selected = keep[cc]
    box = nd.find_objects(selected.view("uint8"), max_label=1)[0]
    at = perf_counter()
    field = threaded_filter(np.pad(selected[box].astype("f"), 2), 0.58, threads)
    del selected
    v, f, *_ = marching_cubes(field, 0.38, allow_degenerate=False)
    del field
    v = (v + offset + [s.start-2 for s in box]) * step
    mesh = trimesh.Trimesh(v[:, [2, 0, 1]] * [1, 1, -1], f, process=False)
    if mesh.volume < 0:
        mesh.invert()
    mesh = mesh.simplify_quadric_decimation(percent=0.63)
    trimesh.smoothing.filter_taubin(mesh, iterations=4)
    mesh.visual.vertex_colors = list(bytes.fromhex(color)) + [255]
    mid = perf_counter()
    lines, lengths, topology = [], [], []
    tips = [] if c in (1, 3) else None
    for idx in np.argsort(sizes)[::-1][:6]:
        if sizes[idx] < max(30, sizes.max() * 0.06):
            break
        box = boxes[idx]
        lines.extend(tubes.centerlines(cc[box] == idx+1, offset + [s.start for s in box],
                                      step, c, tips, lengths, topology))
    if not lines:
        raise ValueError("empty tree")
    return mesh, lines, lengths, topology, tips, dict(components=at-start, surface=mid-at,
                                                      centerlines=perf_counter()-mid)


def render(lines, c, cuts, color, threads):
    with filters(threads):
        try:
            mesh = tubes.emit(lines, c, cuts)
        except (ValueError, RuntimeError):
            if color:
                raise
            return None
    if color:
        mesh.visual.vertex_colors = list(bytes.fromhex(color)) + [255]
    return mesh


def export(items):
    scene = trimesh.Scene()
    for name, mesh in items:
        if mesh is not None:
            scene.add_geometry(mesh, node_name=name, geom_name=name)
    if not scene.geometry:
        raise ValueError("empty scene")
    scene.apply_scale(0.001)
    return scene.export(file_type="glb")


def attach(names, shape):
    from multiprocessing.shared_memory import SharedMemory
    global handles, volumes
    handles = [SharedMemory(name=name) for name in names]
    volumes = [np.ndarray(shape, np.uint8, buffer=h.buf) for h in handles]
    for v in volumes:
        v.flags.writeable = False


def job(kind, args):
    wall, cpu = perf_counter(), process_time()
    if kind == "layer":
        value = layer(volumes[0], *args)
    elif kind == "regions":
        value = regions.regions(volumes[1], *args, lambda *_: None)
    elif kind == "render":
        value = render(*args)
    elif kind == "decode":
        value = decode(*args)
    else:
        raise ValueError(kind)
    return value, perf_counter()-wall, process_time()-cpu


def decode(raw, pool):
    import pydicom
    ds = pydicom.dcmread(io.BytesIO(raw), force=True)
    hu = ds.pixel_array.astype("f") * float(ds.RescaleSlope) + float(ds.RescaleIntercept)
    if pool:
        h, w = hu.shape
        hu = np.rint(hu.reshape(h//2, 2, w//2, 2).mean(axis=(1, 3)))
    return np.clip(hu, -32768, 32767).astype(np.int16)
