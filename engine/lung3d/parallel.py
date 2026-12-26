"""Case-local workers. All mesh simplification is isolated by process."""
import multiprocessing as mp
import sys
import numpy as np

from scheduling import configure, geometry_workers, resources

LAYERS = ((3, "PA", "377ffa", "1545d6"), (4, "PV", "fa515d", "d42619"),
          (1, "Airway", "edece5", "eaeae8"))


def initialize(buffer, shape, mask):
    global volumes
    sys.stdout = sys.stderr
    configure(mask)
    volumes = np.frombuffer(buffer, np.uint8).reshape(2, *shape)
    volumes.flags.writeable = False


class Workers:
    def __init__(self, shape):
        n, gib, mask, _ = resources()
        self.count = geometry_workers(n, gib)
        self.pool = None
        if self.count > 1:
            ctx = mp.get_context("spawn")
            buffer = ctx.RawArray("B", 2 * int(np.prod(shape)))
            self.volumes = np.frombuffer(buffer, np.uint8).reshape(2, *shape)
            self.pool = ctx.Pool(self.count, initialize, (buffer, shape, mask))

    def close(self):
        if self.pool is not None:
            self.pool.terminate()
            self.pool.join()
            self.pool = self.volumes = None


def layer(spacing, spec):
    from scipy import ndimage as nd
    from geometry import surface
    import tubes
    labels = volumes[0]
    c, name, color, _ = spec
    step = np.asarray(spacing[::-1])
    mask = labels == c
    bounds = nd.find_objects(mask.view("uint8"), max_label=1)[0]
    if bounds is None:
        raise ValueError("empty layer")
    offset = np.array([s.start for s in bounds])
    cc, n = nd.label(mask[bounds], structure=np.ones((3, 3, 3)))
    del mask
    sizes = np.bincount(cc.ravel(), minlength=n+1)[1:]
    boxes = nd.find_objects(cc, max_label=n)
    keep = np.r_[False, sizes * np.prod(spacing) >= 15]
    selected = keep[cc]
    if not selected.any():
        raise ValueError("empty layer")
    mesh = surface(selected, spacing, color, offset)
    del selected
    lengths, topology = [], []
    tips = [] if c in (1, 3) else None
    lines = tubes.trace_components(cc, sizes, boxes, step, c, tips, lengths, topology, offset)
    if not lines:
        raise ValueError("empty tree")
    return mesh, lines, lengths, topology, tips


def render(lines, c, cuts, color):
    import tubes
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
    import trimesh
    scene = trimesh.Scene()
    for name, mesh in items:
        if mesh is not None:
            scene.add_geometry(mesh, node_name=name, geom_name=name)
    if not scene.geometry:
        raise ValueError("empty scene")
    scene.apply_scale(0.001)
    return scene.export(file_type="glb")


def region_mesh(spacing, terminals):
    import regions
    return regions.regions(volumes[1], spacing, terminals, lambda *_: None)


def reconstruct(workers, labels, lobes, spacing, progress):
    import tubes
    pool = workers.pool
    workers.volumes[0] = labels
    workers.volumes[1] = lobes
    progress(78, "生成三维表面与中心线")
    layers = [pool.apply_async(layer, (spacing, spec)) for spec in LAYERS]
    prepared, terminals, raw = {}, {}, []
    for (c, name, _, _), future in zip(LAYERS, layers):
        mesh, lines, lengths, topology, tips = future.get(timeout=300)
        raw.append((name, mesh))
        prepared[c] = lines, lengths, topology
        if tips is not None:
            terminals[c] = tips
    progress(84, "拟合平滑分支")
    whole, parts = [], []
    for c, name, _, color in LAYERS:
        full, lengths, topology = prepared[c]
        visible = full
        if c != 1:
            visible = tubes.slim_terminals(tubes.shorten_vessels(full, lengths, prepared[1][1]), lengths)
        whole.append((name, (visible, c, (), color)))
        owners = [tubes.terminal_lobe(line, anchor, lobes, spacing[::-1])
                  for (line, _), (anchor, _) in zip(full, lengths)]
        for i in range(1, 6):
            paths, cuts = tubes.select_paths(visible, topology, owners, i)
            if paths:
                parts.append((f"{name}_Lobe{i}", (paths, c, cuts, None)))
    # Start the largest jobs first. Assemble scenes in original order.
    tasks = sorted(whole + parts, key=lambda pair: -sum(len(x) for x, _ in pair[1][0]))
    futures = {name: pool.apply_async(render, args) for name, args in tasks}
    anatomy = pool.apply_async(region_mesh, (spacing, terminals))
    surface = export(raw)
    full_mesh = export([(name, futures[name].get(timeout=300)) for name, _ in whole])
    progress(90, "生成肺叶与分支")
    lobe_mesh = export([(name, futures[name].get(timeout=300)) for name, _ in parts])
    return surface, full_mesh, anatomy.get(timeout=300), lobe_mesh
