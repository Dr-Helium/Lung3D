import numpy as np


def geometry(labels, spacing, progress):
    import trimesh
    from scipy import ndimage as nd

    scene = trimesh.Scene()
    for j, (c, name, color) in enumerate(
        [(3, "PA", "377ffa"), (4, "PV", "fa515d"), (1, "Airway", "edece5")]
    ):
        progress(78 + j, "生成三维表面 · " + name)
        mask = labels == c
        regions, count = nd.label(mask, structure=np.ones((3, 3, 3)))
        sizes = np.bincount(regions.ravel())
        keep = sizes * np.prod(spacing) >= 15
        keep[0] = False
        mask = keep[regions]
        del regions
        if not mask.any():
            raise ValueError("未能分割 " + name + "，请核对序列和覆盖范围")
        mesh = surface(mask, spacing, color)
        scene.add_geometry(mesh, node_name=name, geom_name=name)
    scene.apply_scale(0.001)
    return scene.export(file_type="glb")


def surface(mask, spacing, color, offset=0):
    import trimesh
    from scipy import ndimage as nd
    from skimage.measure import marching_cubes
    box = nd.find_objects(mask.astype("uint8"))[0]
    field = nd.gaussian_filter(np.pad(mask[box].astype("f"), 2), 0.58)
    vertices, faces, _, _ = marching_cubes(field, 0.38, allow_degenerate=False)
    vertices = (vertices + offset + [s.start - 2 for s in box]) * spacing[::-1]
    mesh = trimesh.Trimesh(
        vertices[:, [2, 0, 1]] * [1, 1, -1], faces, process=False
    )
    if mesh.volume < 0:
        mesh.invert()
    mesh = mesh.simplify_quadric_decimation(percent=0.63)
    trimesh.smoothing.filter_taubin(mesh, iterations=4)
    mesh.visual.vertex_colors = list(bytes.fromhex(color)) + [255]
    return mesh
