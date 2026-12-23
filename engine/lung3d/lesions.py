import numpy as np


def segment(volume, spacing, seed):
    """Estimate a seed-connected local mask in physical space, before vessel inference."""
    from itertools import product
    from scipy import ndimage as nd

    xyz = seed["xyz"]
    radius, grow = seed["radius"], seed["grow"]
    if not (3 <= radius <= 35 and -5 <= grow <= 5):
        raise ValueError("请检查搜索范围")
    center = np.array(xyz[::-1], dtype=int)
    step = np.array(spacing[::-1])
    half = np.ceil(radius / step).astype(int) + 2
    if np.prod(2 * half + 1) > 6000000:
        raise ValueError("局部数据过大，请缩小搜索半径")
    lo = np.maximum(0, center - half)
    hi = np.minimum(volume.shape, center + half + 1)
    hu = volume[tuple(map(slice, lo, hi))].astype("f")
    mid = center - lo
    for axis, mix in enumerate((.16, .24, .24)):
        hu = nd.convolve1d(hu, [mix, 1-2*mix, mix], axis=axis, mode="nearest")
    grid = np.ogrid[tuple(slice(-m, n-m) for m,n in zip(mid,hu.shape))]
    dist = np.sqrt(sum((a*s)**2 for a,s in zip(grid, step)))
    peak = hu[tuple(mid)]
    shell = hu[(dist > radius*.64) & (dist < radius)]
    if not shell.size:
        raise ValueError("搜索范围内缺少背景，请调整半径")
    bg = np.clip(np.percentile(shell, 32), -960, -630)
    if peak < bg + 65:
        raise ValueError("对比度过低，请重新点击结节内部较清楚的位置")
    threshold = bg + (peak-bg)*(.47-grow*.048)
    rays = []
    for direction in product((-1,0,1), repeat=3):
        if not any(direction):
            continue
        unit = np.array(direction) / np.linalg.norm(direction) / step
        lengths = np.arange(1, radius, .5)
        samples = mid + np.rint(lengths[:,None]*unit).astype(int)
        valid = ((samples>=0)&(samples<hu.shape)).all(axis=1)
        valid[valid] = hu[tuple(samples[valid].T)] >= threshold
        rays.append(radius if valid.all() else lengths[np.argmax(~valid)])
    target = np.clip(sorted(rays)[15]*1.58+.65+grow*.22, 2.1, radius)
    penalty = np.maximum(0, dist/target-.64)**2*.59
    candidate = ((dist<=radius) & (hu>=threshold+penalty*(peak-bg))
                 & (hu<=max(400,peak+420)))
    labels, _ = nd.label(candidate)
    label = labels[tuple(mid)]
    mask = labels == label
    if not label or mask.sum() < 4:
        raise ValueError("连通区域过小，请重新选点或增大扩展程度")
    z,y,x = np.where(mask)
    clipped = (dist[mask].max() >= radius-.5 or
               any(a.min()==0 or a.max()==n-1 for a,n in zip((z,y,x),mask.shape)))
    # Store inclusive horizontal runs in the original CT grid.
    edges = np.diff(np.pad(mask.astype(np.int8), ((0,0),(0,0),(1,1))), axis=2)
    k,j,start = np.where(edges==1)
    stop = np.where(edges==-1)[2]
    runs = np.column_stack((k+lo[0],j+lo[1],start+lo[2],stop+lo[2]-1))
    return dict(id=seed["id"], xyz=xyz, radius=radius, grow=grow,
                clipped=bool(clipped), runs=runs.tolist())


def refine(point, labels):
    """Exclude vessel branches extending outside the initial nodule mask."""
    from scipy import ndimage as nd

    if not point.get("runs") or "review" in point:
        return point
    rows = np.asarray(point["runs"])
    low = np.maximum(rows[:, :3].min(0) - 1, 0)
    high = np.minimum(rows[:, [0, 1, 3]].max(0) + 2, labels.shape)
    local = labels[tuple(map(slice, low, high))]
    mask = np.zeros(local.shape, bool)
    for z, y, start, end in rows - low[[0, 1, 2, 2]]:
        mask[z, y, start:end+1] = True
    center = tuple(np.asarray(point["xyz"][::-1]) - low)
    vessel = (local == 3) | (local == 4)
    if vessel[center]:
        return dict(point, review="seed")
    if not (mask & vessel).any():
        return dict(point, review="clear")

    # Only remove a labelled component continuing beyond the proposed lesion.
    outside = nd.binary_propagation(vessel & ~mask, mask=vessel,
                                    structure=np.ones((3, 3, 3), bool))
    if not (outside & mask).any():
        return dict(point, review="internal")
    components, _ = nd.label(mask & ~outside)
    kept = components == components[center]
    count = int(kept.sum())
    fraction = 1 - count / mask.sum()
    if not components[center] or count < 4 or fraction > .4:
        return dict(point, review="large")
    edges = np.diff(np.pad(kept.astype(np.int8), ((0,0),(0,0),(1,1))), axis=2)
    z, y, start = np.where(edges == 1)
    end = np.where(edges == -1)[2] - 1
    runs = np.column_stack((z, y, start, end)) + low[[0, 1, 2, 2]]
    return dict(point, review="corrected", originalRuns=point["runs"],
                runs=runs.tolist(), removedPct=round(float(fraction)*100, 1))
