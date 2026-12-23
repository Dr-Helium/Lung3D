import io
import unittest
import numpy as np
import trimesh
from regions import GROUPS, regions, territories


class RegionTests(unittest.TestCase):
    def test_distances_within_lobe(self):
        mask = np.ones((22, 24, 30), bool)
        mask[:3] = False
        groups = {
            k: [(kind, np.array([[15, 18, x]]))]
            for k, kind, x in [(4, 1, 6), (5, 3, 36)]
        }
        parts = territories(mask, np.zeros(3), np.full(3, 1.5), groups)
        np.testing.assert_array_equal(sum(parts.values()), mask)
        self.assertTrue(parts[4][10, 12, 4] and parts[5][10, 12, 24])

    def test_geometry_and_missing_branches(self):
        labels = np.zeros((32, 32, 160), np.uint8)
        tips = []
        for i, anchors in GROUPS.items():
            x = 32 * (i - 1)
            labels[:, :, x : x + 32] = i
            for point in anchors.values():
                end = (np.array(point) * 32 + [0, 0, x]) * 1.5
                tips.append(np.array([end - 1, end]))
        lobes = {f"Lobe{i}" for i in GROUPS}
        segments = {f"Segment{i}" for i in range(1, 19)}
        for lines, names in [([], lobes), (tips, lobes | segments)]:
            data = regions(labels, [1.5] * 3, {1: lines}, lambda *_: None)
            model = trimesh.load(io.BytesIO(data), file_type="glb")
            self.assertEqual(set(model.geometry), names)
            np.testing.assert_allclose(model.extents, [0.24, 0.048, 0.048], atol=0.002)
            self.assertLess(model.centroid[2], 0)
