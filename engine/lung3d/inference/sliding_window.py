"""Blend patches in z-major order, retaining only one patch depth of scores."""
from itertools import product
from math import prod

import numpy as np


def starts(length, width):
    count = int(np.ceil((length - width) / (0.5 * width))) + 1
    return np.linspace(0, length - width, count).round().astype(int)


def blend(x, size, classes, infer, report):
    depth, height, width = size
    axes = [starts(length, n) for length, n in zip(x.shape, size)]
    total = prod(map(len, axes))
    weights = np.ones(size, "f")
    for j, n in enumerate(size):
        weights *= np.exp(-0.5 * ((np.arange(n) - (n - 1) / 2) / (n / 8)) ** 2).reshape(
            [n if i == j else 1 for i in range(3)]
        )
    scores = np.zeros((classes, depth, *x.shape[1:]), "f")
    labels = np.empty(x.shape, dtype=np.uint8)
    patches = (x[z:z+depth, y:y+height, col:col+width] for z, y, col in product(*axes))
    predictions = infer.map_patches(patches) if hasattr(infer, "map_patches") else map(infer, patches)
    done = 0
    for i, z in enumerate(axes[0]):
        # A patch can wrap once around the score buffer.
        offset = z % depth
        split = depth - offset
        for y, col in product(*axes[1:]):
            rows, cols = slice(y, y + height), slice(col, col + width)
            pred = next(predictions)
            np.multiply(pred, weights, out=pred)
            scores[:, offset:, rows, cols] += pred[:, :split]
            if offset:
                scores[:, :offset, rows, cols] += pred[:, split:]
            del pred
            done += 1
            report(done, total)
        # Earlier slices cannot receive any contributions from the next z start.
        stop = axes[0][i + 1] if i + 1 < len(axes[0]) else x.shape[0]
        while z < stop:
            slot = z % depth
            count = min(12, stop - z, depth - slot)
            block = scores[:, slot:slot + count]
            labels[z:z + count] = block.argmax(0)
            block.fill(0)
            z += count
    return labels
