"""Schematic tubes derived from CT label centerlines. All distances in mm."""

import numpy as np
import trimesh
from scipy import ndimage as nd
from scipy.spatial import cKDTree
from scipy.interpolate import make_smoothing_spline
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra
from scipy.ndimage import gaussian_filter1d, gaussian_filter
from skimage.measure import marching_cubes
from skimage.morphology import skeletonize
from vtkmodules.vtkFiltersCore import vtkWindowedSincPolyDataFilter
from vtkmodules.vtkCommonCore import vtkPoints
from vtkmodules.vtkCommonDataModel import vtkPolyData, vtkCellArray
from vtkmodules.util.numpy_support import (
    numpy_to_vtk,
    numpy_to_vtkIdTypeArray,
    vtk_to_numpy,
)


def sinc(v, f, band):
    pts = vtkPoints()
    pts.SetData(numpy_to_vtk(np.ascontiguousarray(v), deep=True))
    cells = vtkCellArray()
    cells.SetData(3, numpy_to_vtkIdTypeArray(f.astype("int64").ravel(), deep=True))
    poly = vtkPolyData()
    poly.SetPoints(pts)
    poly.SetPolys(cells)
    op = vtkWindowedSincPolyDataFilter()
    op.SetInputData(poly)
    op.NormalizeCoordinatesOn()
    op.SetNumberOfIterations(48)
    op.SetPassBand(band)
    op.BoundarySmoothingOff()
    op.FeatureEdgeSmoothingOff()
    op.Update()
    return vtk_to_numpy(op.GetOutput().GetPoints().GetData()).copy()


def unit(x):
    return x / np.maximum(np.linalg.norm(x, axis=1)[:, None], 1e-6)


def emit(centerlines, c, distal_cuts=()):
    h = 0.36 if c == 1 else 0.4
    allpts = np.vstack([line for line, _ in centerlines])
    lo = (allpts[:, :3] - allpts[:, 3:]).min(0) - 2
    hi = (allpts[:, :3] + allpts[:, 3:]).max(0) + 2
    h = max(h, (np.prod(hi - lo) / 72000000) ** (1 / 3))
    field = np.full(np.ceil((hi - lo) / h).astype(int), -1.4, "f")
    for index, (line, proximal) in enumerate(centerlines):
        # Limit the cut to this branch's field so nearby vessels remain intact.
        start = line[0, :3]
        axis = line[min(len(line) - 1, 18), :3] - start
        axis /= max(np.linalg.norm(axis), 1e-6)
        cut = index in distal_cuts
        if cut:
            tip = line[-1, :3]
            inward = line[max(0, len(line) - 19), :3] - tip
            inward /= max(np.linalg.norm(inward), 1e-6)
        for *pos, rad in line:
            center = (pos - lo) / h
            size = rad / h + 3.5
            a = np.maximum(0, np.floor(center - size).astype(int))
            b = np.minimum(np.ceil(center + size).astype(int), field.shape)
            d, e, f = [
                ((np.arange(i, j, dtype="f") - u) * h) ** 2
                for i, j, u in zip(a, b, center)
            ]
            sl = tuple(map(slice, a, b))
            sphere = rad - np.sqrt(d[:, None, None] + e[None, :, None] + f)
            if proximal and np.linalg.norm(pos - start) < 2 * line[0, 3]:
                coords = np.ogrid[sl]
                plane = sum(
                    (u * h + delta) * direction
                    for u, delta, direction in zip(coords, lo - start, axis)
                )
                np.minimum(sphere, plane + 0.23 * line[0, 3], out=sphere)
            # Cut only this stump's terminal spheres, before union with the
            # other branches. A flat face distinguishes it from a natural tip.
            if cut and np.linalg.norm(pos - tip) < 2 * line[-1, 3]:
                plane = sum(
                    (u * h + delta) * direction
                    for u, delta, direction in zip(np.ogrid[sl], lo - tip, inward)
                )
                np.minimum(sphere, plane, out=sphere)
            np.maximum(field[sl], sphere, out=field[sl])
    field = gaussian_filter(field, 0.93)
    # Near a grid vertex marching cubes can collapse triangles. Retry a
    # nearby isosurface (within 0.002 mm) before simplifying an open mesh.
    for level in (-0.075, -0.076, -0.074, -0.077, -0.073):
        v, f, *_ = marching_cubes(field, level, allow_degenerate=False)
        mesh = trimesh.Trimesh(v * h + lo, f)
        if mesh.volume < 0:
            mesh.invert()
        if mesh.is_volume:
            break
    else:
        raise ValueError("管道树无法生成闭合表面")
    # Only simplify when the connected surfaces and their topology survive.
    for ratio in [0.72, 0.6]:
        m = mesh.simplify_quadric_decimation(percent=ratio)
        if (
            m.is_volume
            and m.euler_number == mesh.euler_number
            and m.body_count == mesh.body_count
        ):
            break
    else:
        m = mesh
    v = sinc(m.vertices, m.faces, 0.22)
    m = trimesh.Trimesh(v, m.faces, process=False)
    if not m.is_volume:
        m = mesh
        v = m.vertices
    i = m.faces.ravel()
    j = np.roll(m.faces, 1, axis=1).ravel()
    n = m.vertex_normals.copy()
    for _ in range(3):
        A = csr_matrix(
            (np.maximum(0, (n[i] * n[j]).sum(1)) ** 3, (i, j)), shape=(len(v), len(v))
        )
        n = unit(n * 0.42 + unit(A @ n) * 0.58)
    m.vertex_normals = n
    return m


def sampling(xx):
    t = np.r_[0, np.cumsum(np.linalg.norm(np.diff(xx, axis=0), axis=1))]
    L = t[-1]
    s = np.linspace(0, L, max(12, int(L / 0.32)))
    return t, s


def branch_curve(xx, t, s, anchor):
    ds = s[1]
    # Remove voxel stair steps before selecting corners in physical space.
    # Pad by reflection about each endpoint to preserve the full branch length.
    samples = np.stack([np.interp(s, t, q) for q in xx.T], axis=1)
    if anchor is not None:
        samples += (anchor - samples[0]) * np.exp(-s[:, None] / 3)

    def soften(points, sigma):
        pad = min(len(points) - 1, int(np.ceil(4 * sigma / ds)))
        extended = np.pad(points, ((pad, pad), (0, 0)), "reflect", reflect_type="odd")
        return gaussian_filter1d(extended, sigma / ds, axis=0)[pad:-pad]

    points = soften(samples, 1.2)
    # Split at the largest deviation from a straight run. Keep the original
    # sample indices so junctions and radius changes stay in register.
    curve = points.copy()
    runs = [(0, len(s) - 1)]
    while runs:
        a, b = runs.pop()
        if b <= a + 1:
            continue
        chord = np.linspace(points[a], points[b], b - a + 1)
        error = np.linalg.norm(points[a:b + 1] - chord, axis=1)
        k = error.argmax()
        if error[k] > 0.38:
            runs.extend([(a, a + k), (a + k, b)])
        else:
            curve[a:b + 1] = chord
    # Round only the immediate corner so adjacent straight runs remain distinct.
    return soften(curve, 0.65)


def fit(path, c, x, r, count, anchor=None):
    xx = x[path]
    t, s = sampling(xx)
    ds = s[1]
    curve = branch_curve(xx, t, s, anchor)

    # The shared junction belongs to the parent, not the daughter's budget.
    downstream = count[path].copy()
    if anchor is not None:
        downstream[0] = downstream[1]
    rr = gaussian_filter1d(np.interp(s, t, r[path]), 2.4 / ds, mode="nearest")
    cnt = gaussian_filter1d(np.interp(s, t, downstream), 2.2 / ds, mode="nearest")
    coeff = 1.19 if c == 1 else 1.57
    width = coeff * cnt**0.395
    profile = 0.53 * width + 0.47 * np.clip(rr + 0.18, 0.68 * width, 1.34 * width)
    profile = np.maximum.accumulate(profile[::-1])[::-1]
    profile = gaussian_filter1d(profile, 2.4 / ds, mode="nearest")
    # Distribute taper along the branch, leaving the final sphere to cap it.
    taper = 0.19 if c == 1 else 0.35
    u = s / max(s[-1], 24)
    profile *= 1 - taper * u * (1.35 - 0.35 * u)
    profile = np.maximum(profile, 1.0 if c == 1 else 0.94)
    return np.c_[curve, profile], np.stack(
        [np.interp(t, s, q) for q in curve.T], axis=1
    )


def region_terminal(branch, xyz, c, anchors):
    # Keep the original spline for segment assignment, independent of display styling.
    xx = xyz[branch]
    t, s = sampling(xx)
    # SciPy 1.15 only accepts scalar observations. With fixed lambda,
    # independent coordinate fits are equivalent to the batched spline.
    curve = np.stack([make_smoothing_spline(t, axis, lam=94)(s) for axis in xx.T], axis=1)
    anchor = anchors.get(branch[0])
    if anchor is not None:
        curve += (anchor - curve[0]) * np.exp(-s[:, None] / 4)
    anchors.update(zip(branch, np.stack([np.interp(t, s, q) for q in curve.T], axis=1)))
    # Distal 10–16 mm in physical z,y,x relative to voxel zero.
    return curve[-(32 if c == 1 else 50):, [1, 2, 0]] * [1, -1, 1]


def root_extensions(prefixes, xyz, counts, c):
    """Recover proximal skeleton runs without refitting distal branches."""
    if not prefixes:
        return {}
    # The venous skeleton may run through the central chamber. Keep the
    # shared path of each side, excluding nodes used by both sides.
    paths = {}
    if c == 4:
        root = next(iter(prefixes.values()))[0]
        left, right = set(), set()
        for tip, path in prefixes.items():
            side = left if xyz[tip, 0] >= xyz[root, 0] else right
            side.update(path)
        central = left & right
        for tip, path in prefixes.items():
            # Shortest paths form a rooted tree, so shared nodes are a prefix.
            start = next((i for i, node in enumerate(path) if node not in central), None)
            if start is not None:
                paths[tip] = path[start:]
    else:
        paths = prefixes
    if not paths:
        return {}

    usage = np.bincount(np.concatenate(list(paths.values())))
    extensions = {}
    visited = set()
    for tip in sorted(paths, key=lambda i: -counts[i]):
        path = paths[tip]
        if len(path) < 2:
            continue
        t, _ = sampling(xyz[path])
        # Keep a short cuff before the first split of each retained tree.
        # With one cut, simply extend back along that vessel.
        fork = np.flatnonzero(usage[path] == usage[path[0]])[-1]
        cuff = 6 if usage[path[0]] > 1 or c == 4 else 10
        start = t.searchsorted(t[fork] - cuff)
        shared = [j for j, node in enumerate(path) if node in visited]
        if shared:
            start = max(start, shared[-1])
        run = path[start:]
        if len(run) < 2:
            continue
        extensions[tip] = (run, run[0] not in visited)
        visited.update(run)
    return extensions


def extend_root(line, run, xyz, radii, c):
    points = xyz[run]
    t, s = sampling(points)
    curve = branch_curve(points, t, s, None)
    # Match the existing radius at the join, allowing modest proximal widening.
    scale = np.clip(radii[run[0]] / radii[run[-1]], 1.0, 1.25 if c == 3 else 1.05)
    width = line[0, 3] * np.linspace(scale, 1.0, len(s))
    return np.vstack((np.c_[curve[:-1], width[:-1]], line))


def centerlines(mask, offset, step, c, tips=None, lengths=None, topology=None):
    sk = np.argwhere(skeletonize(mask))
    if len(sk) < 6:
        return []
    r = nd.distance_transform_edt(np.pad(mask, 1), sampling=step)[tuple((sk + 1).T)]
    xyz = ((sk + offset) * step)[:, [2, 0, 1]] * [1, 1, -1]
    tree = cKDTree(sk)
    graph = tree.sparse_distance_matrix(tree, 1.74, output_type="coo_matrix")
    graph.data = (
        np.linalg.norm((sk[graph.row] - sk[graph.col]) * step, axis=1)
        / (r[graph.row] + r[graph.col]) ** 1.5
    )
    root = r.argmax()
    if c == 1:
        # Start at the superior end of the broad tracheal segment.
        large = np.where(r >= 0.68 * r.max())[0]
        root = large[xyz[large, 1].argmax()]
    dist, parent = dijkstra(graph.tocsr(), indices=root, return_predecessors=True)
    length = np.linalg.norm(xyz - xyz[parent.clip(0)], axis=1)
    score = length * np.minimum(3, r) ** 1.8
    score[parent < 0] = 0
    paths = []
    for i in np.setdiff1d(np.where(np.isfinite(dist))[0], parent):
        path = []
        while i >= 0:
            path.append(i)
            i = parent[i]
        paths.append(np.array(path[::-1]))
    chosen = []
    for _ in range(140):
        if not paths:
            break
        values = [score[p].sum() for p in paths]
        if chosen and max(values) < {1: 15, 3: 72, 4: 86}[c]:
            break
        p = paths.pop(np.argmax(values))
        score[p] = 0
        if len(p) >= 6:
            chosen.append(p)
    if not chosen:
        return []
    counts = np.bincount(np.concatenate(chosen), minlength=len(sk))
    extensions = {}
    if c != 1:
        # Find the original distal fitting boundary, saving the upstream
        # skeleton separately so it cannot change path scores or taper.
        cutoff = {3: 9.9, 4: 9.2}[c]
        smooth = nd.maximum_filter1d
        trimmed = []
        prefixes = {}
        for p in chosen:
            rr = smooth(r[p], size=5, mode="nearest")
            start = np.flatnonzero(
                (rr <= cutoff)
                & (counts[p] <= max(1, len(chosen) * (0.75 if c == 3 else 0.48)))
            )
            if r[root] <= cutoff:
                start = [0]
            if len(start) and len(p) - start[0] >= 6:
                trimmed.append(p[start[0] :])
                prefixes[p[start[0]]] = p[:start[0] + 1]
        if trimmed:
            chosen = trimmed
            extensions = root_extensions(prefixes, xyz, counts, c)
    visited = {}
    region_anchors = {}
    out = []
    remaining = chosen.copy()
    # Skeleton indices are local to a connected component. Map each incoming
    # edge to its fitted line and sample, including shared proximal extensions.
    incoming, starts = {}, []
    while remaining:

        def value(t):
            ids = [i for i in t if i not in visited]
            return np.sum(np.minimum(5, r[ids]) ** 1.65)

        path = remaining.pop(np.argmax([value(t) for t in remaining]))
        seen = [j for j, i in enumerate(path) if i in visited]
        branch = path[seen[-1] :] if seen else path
        if len(branch) < 6:
            continue
        line, vertices = fit(branch, c, xyz, r, counts, visited.get(branch[0]))
        for j, v in zip(branch, vertices):
            visited[j] = v
        if tips is not None:
            tips.append(region_terminal(branch, xyz, c, region_anchors))
        proximal = not seen and c != 1
        added = 0
        if proximal and branch[0] in extensions:
            run, proximal = extensions[branch[0]]
            original_size = len(line)
            line = extend_root(line, run, xyz, r, c)
            added = len(line) - original_size
        if lengths is not None or topology is not None:
            t, s = sampling(xyz[branch])
        if lengths is not None:
            # Selected paths share the trunk through the last junction.
            shared = np.flatnonzero(counts[branch] > 1)
            start = shared[-1] if len(shared) else 0
            lengths.append((added + s.searchsorted(t[start]), t[-1] - t[start]))
        if topology is not None:
            nodes = branch
            samples = added + s.searchsorted(t)
            if added:
                rt, rs = sampling(xyz[run])
                nodes = np.r_[run[:-1], branch]
                samples = np.r_[rs.searchsorted(rt[:-1]), samples]
            starts.append(nodes[0])
            for node, sample in zip(nodes[1:], samples[1:]):
                incoming[node] = (len(topology) + len(out), int(sample))
        out.append((line, proximal))
    if topology is not None:
        # Resolve after fitting: a shared root extension may be emitted later.
        topology.extend(incoming.get(node) for node in starts)
    return out


def shorten_vessels(lines, lengths, airway_lengths):
    """Match typical terminal reach without cutting through a bifurcation."""
    def typical(samples):
        # Very short stubs and sparse segmentations give an unstable reference.
        values = [length for _, length in samples if length >= 8]
        return np.median(values) if len(values) >= 3 else None

    target, current = typical(airway_lengths), typical(lengths)
    if target is None or current is None or target >= current:
        return lines
    ratio = max(0.4, target / current)
    result = []
    for (line, proximal), (start, length) in zip(lines, lengths):
        if length <= 10:
            result.append((line, proximal))
            continue
        # Keep at least 10 mm. Compress the existing taper onto the visible
        # arc so each shortened tip still ends in a rounded, narrow cap.
        last = len(line) - 1
        end = start + int(np.ceil((last - start) * max(ratio, 10 / length)))
        visible = line[:end + 1].copy()
        visible[start:, 3] = np.interp(
            np.linspace(start, last, end - start + 1),
            np.arange(start, last + 1),
            line[start:, 3],
        )
        result.append((visible, proximal))
    return result


def slim_terminals(lines, lengths):
    """Ease into a slimmer vessel beyond the last fork, preserving the round cap."""
    result = []
    for (line, proximal), (start, _) in zip(lines, lengths):
        visible = line.copy()
        tail = visible[start:]
        distance = np.r_[0, np.cumsum(np.linalg.norm(np.diff(tail[:, :3], axis=0), axis=1))]
        # Finish the transition before the tip, with a gentler change on short stubs.
        u = np.minimum(distance / max(8.0, 0.7 * distance[-1]), 1.0)
        tail[:, 3] *= 1 - 0.12 * u**2 * (3 - 2 * u)
        result.append((visible, proximal))
    return result


def terminal_lobe(line, start, lobes, step):
    # Vote on the unshortened distal 10 mm beyond the final bifurcation.
    tail = line[max(start, len(line) - 32):, :3]
    points = tail[:, [1, 2, 0]] * [1, -1, 1]
    for radius in (0, 2, 4):
        offsets = np.zeros((1, 3)) if not radius else np.vstack((np.eye(3), -np.eye(3))) * radius
        indices = np.rint((points[:, None] + offsets) / step).astype(int).reshape(-1, 3)
        valid = ((indices >= 0) & (indices < lobes.shape)).all(axis=1)
        votes = np.bincount(lobes[tuple(indices[valid].T)], minlength=6)[1:6]
        if votes.sum():
            return int(votes.argmax() + 1) if votes.max() > votes.sum() / 2 else 0
    return 0


def path_ends(lines, topology, owners, lobe):
    """Union of terminal-to-root paths, retaining shared lines only to the join."""
    ends = {}
    for i, owner in enumerate(owners):
        if owner != lobe:
            continue
        end = len(lines[i][0]) - 1
        while end > ends.get(i, -1):
            ends[i] = end
            if topology[i] is None:
                break
            i, end = topology[i]
    return ends


def select_paths(lines, topology, owners, lobe, stump_mm=25.0):
    """Extend from the original subtree, never from another stump's endpoint."""
    tree = path_ends(lines, topology, owners, lobe)
    ends = tree.copy()
    for i, owner in enumerate(owners):
        if not owner or owner == lobe or (owner <= 2) != (lobe <= 2):
            continue
        # Walk back until we meet the selected tree. The first stretch
        # can be the continuation of a shared line beyond the last join.
        suffix = []
        end = len(lines[i][0]) - 1
        while i not in tree:
            suffix.append((i, 0, end))
            if topology[i] is None:
                break
            i, end = topology[i]
        if i not in tree:
            continue
        if end > tree[i]:
            suffix.append((i, tree[i], end))

        # A fork inside the stump shares the same arc-length budget.
        remaining = stump_mm
        for j, start, stop in reversed(suffix):
            xyz = lines[j][0][start:stop+1, :3]
            distance = np.cumsum(np.linalg.norm(np.diff(xyz, axis=0), axis=1))
            count = int(distance.searchsorted(remaining, side="right"))
            if count:
                ends[j] = max(ends.get(j, 0), start + count)
            if count < len(distance):
                break
            if count:
                remaining -= distance[-1]

    paths, cuts = [], set()
    for i, (line, cap) in enumerate(lines):
        if i not in ends:
            continue
        end = ends[i]
        if tree.get(i, -1) < end < len(line) - 1:
            cuts.add(len(paths))
        paths.append((line[:end+1], cap))
    return paths, cuts


def lobar_meshes(trees, lobes, spacing, progress):
    scene = trimesh.Scene()
    for name, (c, full, visible, lengths, topology) in trees.items():
        owners = [terminal_lobe(line, start, lobes, spacing[::-1])
                  for (line, _), (start, _) in zip(full, lengths)]
        for lobe in range(1, 6):
            paths, cuts = select_paths(visible, topology, owners, lobe)
            if not paths:
                continue
            progress(92, f"追踪肺叶分支 · {name} {lobe}/5")
            try:
                mesh = emit(paths, c, cuts)
            except (ValueError, RuntimeError):
                continue
            key = f"{name}_Lobe{lobe}"
            scene.add_geometry(mesh, node_name=key, geom_name=key)
    if scene.geometry:
        scene.apply_scale(0.001)
        return scene.export(file_type="glb")


def schematic(labels, spacing, progress, terminals=None, branches=None):
    step = np.asarray(spacing[::-1])
    scene = trimesh.Scene()
    layers = [(3, "PA", "1545d6"), (4, "PV", "d42619"), (1, "Airway", "eaeae8")]
    trees = {}
    for j, (c, name, _) in enumerate(layers):
        progress(81 + j, "提取中心线 · " + name)
        regions, n = nd.label(labels == c, structure=np.ones((3, 3, 3)))
        if not n:
            raise ValueError("无有效分割")
        sizes = np.bincount(regions.ravel())[1:]
        boxes = nd.find_objects(regions)
        lengths = []
        topology = [] if branches is not None else None
        tips = [] if terminals is not None and c in (1, 3) else None
        lines = trace_components(regions, sizes, boxes, step, c, tips, lengths, topology)
        del regions
        if not lines:
            raise ValueError("分支不足")
        trees[c] = (lines, lengths, topology)
        if tips is not None:
            terminals[c] = tips
    _, airway_lengths, _ = trees[1]
    for j, (c, name, col) in enumerate(layers):
        full, lengths, topology = trees[c]
        lines = full
        progress(84 + j, "拟合平滑分支 · " + name)
        if c != 1:
            lines = shorten_vessels(lines, lengths, airway_lengths)
            lines = slim_terminals(lines, lengths)
        if branches is not None:
            branches[name] = (c, full, lines, lengths, topology)
        mesh = emit(lines, c)
        mesh.visual.vertex_colors = list(bytes.fromhex(col)) + [255]
        scene.add_geometry(mesh, node_name=name, geom_name=name)
    scene.apply_scale(0.001)
    return scene.export(file_type="glb")


def trace_components(regions, sizes, boxes, step, c, tips, lengths, topology, offset=0):
    lines = []
    for idx in np.argsort(sizes)[::-1][:6]:
        if sizes[idx] < max(30, sizes.max() * 0.06):
            break
        box = boxes[idx]
        lines.extend(
            centerlines(
                regions[box] == idx + 1, offset + np.array([s.start for s in box]),
                step, c, tips, lengths, topology,
            )
        )
    return lines
