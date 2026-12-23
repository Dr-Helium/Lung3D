"""Lobes from Dataset291 and approximate within-lobe branch territories."""

import numpy as np
from scipy import ndimage as nd
from scipy.optimize import linear_sum_assignment
from scipy.spatial import cKDTree
from scipy.spatial.distance import cdist
from skimage.measure import marching_cubes
import trimesh
from tubes import sinc

# Approximate z,y,x centroids in each lobe's own bounds, derived from the
# demo's estimated territories. Only used to assign current-case branches.
# Keys are display IDs in the demo, not skeleton indices or network classes.
GROUPS = {
    1: {
        11: (0.75, 0.72, 0.49),
        12: (0.66, 0.34, 0.42),
        13: (0.46, 0.40, 0.66),
        14: (0.27, 0.26, 0.73),
    },
    2: {
        15: (0.75, 0.83, 0.38),
        16: (0.37, 0.47, 0.63),
        17: (0.44, 0.68, 0.72),
        18: (0.37, 0.82, 0.35),
    },
    3: {1: (0.71, 0.60, 0.51), 2: (0.46, 0.75, 0.32), 3: (0.32, 0.30, 0.49)},
    4: {4: (0.77, 0.66, 0.27), 5: (0.52, 0.31, 0.51)},
    5: {
        6: (0.73, 0.75, 0.60),
        7: (0.35, 0.52, 0.77),
        8: (0.39, 0.30, 0.47),
        9: (0.42, 0.56, 0.25),
        10: (0.37, 0.83, 0.55),
    },
}


def largest(mask):
    labels, n = nd.label(mask, structure=np.ones((3, 3, 3)))
    if not n:
        return np.zeros_like(mask, bool)
    return labels == 1 + np.argmax(np.bincount(labels.ravel())[1:])


def assign(lobe, branches, lo, extent):
    """Name observed terminals with a one-to-one anchor pass and a proximity pass."""
    groups = GROUPS[lobe]
    if len(branches) < len(groups):
        return {}
    points = np.array([line[-1] for _, line in branches])
    costs = cdist(list(groups.values()), (points - lo) / extent)
    rows, cols = linear_sum_assignment(costs)
    if costs[rows, cols].max() > 0.55:
        return {}
    ids = np.array(list(groups))
    owners = costs.argmin(0)
    owners[cols] = rows
    return {
        seg: [branches[j] for j in np.where(owners == i)[0] if costs[i, j] <= 0.55]
        for i, seg in enumerate(ids)
    }


def territories(mask, origin, step, groups):
    """Compare distances to observed airway and PA terminal lines in physical mm."""
    if not groups:
        return {}
    stride = np.maximum(1, np.rint(3.0 / step).astype(int))
    axes = [np.arange(0, n + d, d) for n, d in zip(mask.shape, stride)]
    grid = np.stack(np.meshgrid(*axes, indexing="ij"), axis=-1)
    xyz = (origin + grid * step).reshape(-1, 3)
    costs = []
    for branches in groups.values():
        distances, weights = [], []
        for kind, weight in ((1, 0.52), (3, 0.48)):
            lines = [line for c, line in branches if c == kind]
            if lines:
                distances.append(cKDTree(np.vstack(lines)).query(xyz, workers=3)[0])
                weights.append(weight)
        score = np.average(distances, axis=0, weights=weights)
        field = nd.gaussian_filter(score.reshape(grid.shape[:-1]), 1.55)
        costs.append(field)
    # Interpolate the distances, not categorical labels.
    coords = np.indices(mask.shape, dtype="f") / stride[:, None, None, None]
    best = np.full(mask.shape, np.inf, dtype="f")
    out = np.zeros(mask.shape, np.uint8)
    for seg, field in zip(groups, costs):
        dist = nd.map_coordinates(field, coords, order=1)
        take = mask & (dist < best)
        out[take] = seg
        best[take] = dist[take]
    # Drop isolated islands, assigning them only to adjacent surviving regions.
    for seg in groups:
        component = largest(out == seg)
        if component.sum() < max(30, mask.sum() * 0.01):
            return {}
        out[(out == seg) & ~component] = 0
    missing = mask & (out == 0)
    if missing.any():
        idx = nd.distance_transform_edt(
            out == 0, sampling=step, return_distances=False, return_indices=True
        )
        out[missing] = out[tuple(idx[:, missing])]
    return {seg: out == seg for seg in groups}


def surface(mask, origin, step, budget):
    box = nd.find_objects(mask.astype("uint8"))[0]
    offset = origin + (np.array([s.start for s in box]) - 3) * step
    field = nd.gaussian_filter(np.pad(mask[box].astype("f"), 3), 1.15 / step)
    verts, faces, *_ = marching_cubes(field, 0.48, allow_degenerate=False)
    verts = (verts * step + offset)[:, [2, 0, 1]] * [1, 1, -1]
    mesh = trimesh.Trimesh(verts, faces, process=False)
    if mesh.volume < 0:
        mesh.invert()
    if len(faces) > budget:
        mesh = mesh.simplify_quadric_decimation(face_count=budget)
    mesh.vertices = sinc(mesh.vertices, mesh.faces, 0.07)
    return mesh


def regions(labels, spacing, terminals, progress):
    step = np.array(spacing[::-1])
    stride = np.maximum(1, np.rint(1.5 / step).astype(int))
    step *= stride
    lobes = labels[tuple(slice(None, None, int(i)) for i in stride)]
    boxes = nd.find_objects(lobes, max_label=5)
    branches = {k: [] for k in GROUPS}
    for kind, lines in terminals.items():
        for line in lines:
            pos = np.rint(line[-1] / step).astype(int)
            if (pos < 0).any() or (pos >= lobes.shape).any():
                continue
            k = lobes[tuple(pos)]
            if k in branches:
                branches[k].append((kind, line))
    scene = trimesh.Scene()
    for i, box in enumerate(boxes, 1):
        if not box:
            continue
        progress(87 + i, f"生成肺叶及估算肺段 · {i}/5")
        mask = largest(lobes[box] == i)
        if mask.sum() < 1000:
            continue
        local = nd.find_objects(mask.astype("uint8"))[0]
        mask = mask[local]
        lo = np.array([s.start + t.start for s, t in zip(box, local)]) * step

        def add(name, mesh):
            scene.add_geometry(mesh, node_name=name, geom_name=name)

        try:
            add(f"Lobe{i}", surface(mask, lo, step, 14500))
        except (ValueError, RuntimeError):
            continue
        groups = assign(i, branches[i], lo, np.array(mask.shape) * step)
        parts = territories(mask, lo, step, groups)
        # Keep the lobe when a thin territory cannot form a closed surface.
        try:
            meshes = {seg: surface(part, lo, step, 8500) for seg, part in parts.items()}
        except (ValueError, RuntimeError):
            continue
        for seg, mesh in meshes.items():
            add(f"Segment{seg}", mesh)
    if not scene.geometry:
        return None
    scene.apply_scale(0.001)
    return scene.export(file_type="glb")
