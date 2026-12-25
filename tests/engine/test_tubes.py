import io
import unittest
from unittest.mock import patch

import numpy as np
import trimesh

from tubes import (
    emit, extend_root, fit, marching_cubes, root_extensions, schematic, path_ends, select_paths, terminal_lobe,
    shorten_vessels, slim_terminals,
)


class TreeTest(unittest.TestCase):
    def test_lobar_paths_share_trunk_without_other_distal_branches(self):
        lines = [(np.arange(20), i == 0) for i in range(4)]
        topology = [None, (0, 6), (1, 5), (0, 9)]
        owners = [1, 2, 3, 3]
        self.assertEqual(path_ends(lines, topology, owners, 3), {0: 9, 1: 5, 2: 19, 3: 19})
        self.assertEqual(select_paths(lines, topology, owners, 4), ([], set()))

    def test_neighbor_stumps_follow_curved_shared_paths(self):
        def line(count, axis, step=1):
            a = np.zeros((count, 4))
            a[:, axis] = np.arange(count) * step
            a[:, 3] = 2
            return a

        # The right upper branch departs at x=10. The remaining trunk
        # bends after 10 mm more, then forks again at arc distance 15.
        trunk = line(71, 0)
        trunk[20:, 0] = 20
        trunk[20:, 1] = np.arange(51)
        upper = line(81, 2, 0.5)
        upper[:, 0] = 10
        middle = line(61, 2, 0.5)
        middle[:, :2] = [20, 5]
        lines = [(trunk, True), (upper, False), (middle, False),
                 (line(60, 1), False), (line(60, 1), False)]
        topology = [None, (0, 10), (0, 25), (0, 3), None]
        owners = [5, 3, 4, 1, 4]
        paths, cuts = select_paths(lines, topology, owners, 3)
        self.assertEqual(cuts, {0, 2})
        self.assertEqual([len(line) for line, _ in paths], [36, 81, 21])
        np.testing.assert_array_equal(paths[0][0][-1, :3], [20, 15, 0])
        paths, cuts = select_paths(lines[:4], topology[:4], owners[:4], 4)
        self.assertEqual(cuts, {0, 1})
        self.assertEqual([len(line) for line, _ in paths], [51, 51, 61])
        self.assertTrue(paths[0][1])
        self.assertEqual(len(trunk), 71)

    def test_short_stump_stops_at_natural_tip(self):
        trunk = np.zeros((50, 4))
        trunk[:, 0] = np.arange(50)
        trunk[:, 3] = 2
        short = trunk[:10].copy()
        paths, cuts = select_paths([(trunk, True), (short, False)], [None, (0, 5)], [1, 2], 1)
        self.assertFalse(cuts)
        np.testing.assert_array_equal(paths[1][0], short)
        mesh = emit([(trunk[:26], False)], 3, {0})
        self.assertTrue(mesh.is_volume)
        self.assertAlmostEqual(mesh.bounds[1, 0], 25, delta=0.5)

    def test_terminal_vote_uses_distal_physical_coordinates(self):
        labels = np.zeros((20, 20, 20), dtype=np.uint8)
        labels[5, 4, :8] = 2
        labels[5, 4, 8:] = 3
        line = np.array([[x, 10, -4, 1] for x in range(10)])
        self.assertEqual(terminal_lobe(line, 8, labels, [2, 1, 1]), 3)
        self.assertEqual(terminal_lobe(line, 6, labels, [2, 1, 1]), 0)

    def test_hilar_connections_follow_shared_skeleton(self):
        # Two sides, each with an upper and lower branch. The central
        # connection is retained for arteries but excluded for veins.
        xyz = np.array([
            [0, 0, 0], [-10, 0, 0], [10, 0, 0],
            [-22, 9, 0], [-22, -9, 0], [22, 9, 0], [22, -9, 0],
        ], dtype=float)
        paths = {i: np.array([0, 1 if i < 5 else 2, i]) for i in range(3, 7)}
        counts = np.bincount(np.concatenate(list(paths.values())))
        for c, expected in [(3, 1), (4, 2)]:
            roots = root_extensions(paths, xyz, counts, c)
            self.assertEqual(set(roots), set(paths))
            self.assertEqual(sum(cap for _, cap in roots.values()), expected)
            lines = []
            for tip, (run, cap) in roots.items():
                if c == 4:
                    self.assertNotIn(0, run)
                distal = np.column_stack((
                    np.linspace(xyz[tip], xyz[tip] * 1.5, 40), np.full(40, 2.0)
                ))
                line = extend_root(distal, run, xyz, np.full(len(xyz), 3.0), c)
                np.testing.assert_array_equal(line[-len(distal):], distal)
                lines.append((line, cap))
            mesh = emit(lines, c)
            self.assertTrue(mesh.is_volume)
            self.assertEqual(mesh.body_count, expected)

    def test_open_surface_retries_nearby_level(self):
        line = np.zeros((40, 4))
        line[:, 0] = np.linspace(0, 12, len(line))
        line[:, 3] = 0.83
        levels = []

        def open_once(field, level, **kwargs):
            levels.append(level)
            vertices, faces, *_ = marching_cubes(field, level, **kwargs)
            return vertices, faces[1:] if len(levels) == 1 else faces

        with patch("tubes.marching_cubes", side_effect=open_once):
            self.assertTrue(emit([(line, False)], 3).is_volume)
        self.assertEqual(len(levels), 2)
        self.assertNotEqual(*levels)

    def test_slimming_preserves_forks_length_and_round_tip(self):
        line = np.zeros((41, 4))
        line[:, 0] = np.arange(41)
        line[:, 3] = 1.0
        lines = [(line, True), (line[-4:], False)]
        result = slim_terminals(lines, [(10, 30), (0, 3)])
        visible, proximal = result[0]
        self.assertTrue(proximal)
        np.testing.assert_array_equal(visible[:, :3], line[:, :3])
        np.testing.assert_array_equal(visible[:11], line[:11])
        self.assertTrue(np.all(np.diff(visible[:, 3]) <= 0))
        np.testing.assert_allclose(visible[-8:, 3], 0.88)
        self.assertGreater(result[1][0][-1, 3], 0.95)
        np.testing.assert_array_equal(line[:, 3], 1.0)

    def test_only_terminal_display_is_shortened(self):
        line = np.zeros((81, 4))
        line[:, 0] = np.arange(81)
        line[:, 3] = np.linspace(3, 1, 81)
        original = line.copy()
        lines = [(line, True)] * 3 + [(line[-6:], False)]
        lengths = [(20, 60)] * 3 + [(0, 5)]
        result = shorten_vessels(lines, lengths, [(0, 30)] * 3)
        visible, proximal = result[0]
        self.assertTrue(proximal)
        np.testing.assert_array_equal(visible[:21], original[:21])
        np.testing.assert_array_equal(visible[:, :3], original[:51, :3])
        self.assertEqual(visible[-1, 3], original[-1, 3])
        self.assertTrue(np.all(np.diff(visible[:, 3]) < 0))
        np.testing.assert_array_equal(result[-1][0], original[-6:])
        np.testing.assert_array_equal(line, original)
        for tips in ([], [(0, 15)] * 2, [(0, 70)] * 3):
            self.assertIs(shorten_vessels(lines, lengths, tips), lines)

    def test_turn_and_junction_survive_denoising(self):
        # Two 20 mm runs with a right angle and sub-voxel oscillation.
        i = np.arange(41)
        xyz = np.column_stack((np.minimum(i, 20), np.maximum(i - 20, 0), 0.2 * (-1.)**i))
        anchor = np.array([0., -0.4, 0.])
        line, vertices = fit(i, 3, xyz, np.ones(41), np.ones(41), anchor)
        np.testing.assert_allclose(line[0, :3], anchor, atol=1e-6)
        self.assertLess(np.linalg.norm(vertices[20, :2] - [20, 0]), 0.95)
        self.assertLess(np.abs(vertices[5:16, 2]).max(), 0.02)

    def test_taper_is_distributed_and_tips_remain_blunt(self):
        path = np.arange(61)
        xyz = np.zeros((61, 3))
        xyz[:, 0] = path
        for label in (1, 3, 4):
            with self.subTest(label=label):
                line, _ = fit(path, label, xyz, np.full(61, 1.5), np.ones(61))
                radius = line[:, 3]
                self.assertTrue(np.all(np.diff(radius) <= 1e-8))
                drop = radius[0] - radius[-1]
                self.assertGreater(drop, radius[0] * (0.15 if label == 1 else 0.3))
                self.assertGreater(radius[0] - radius[len(line) // 2], drop * 0.5)
                self.assertLess(radius[-len(line) // 5] - radius[-1], drop * 0.22)
                self.assertGreaterEqual(radius[-1], 0.9)

    def test_non_square_spacing_and_branching(self):
        spacing = [0.7, 0.85, 1.25]
        z, y, x = np.indices((65, 92, 81))
        labels = np.zeros(z.shape, np.uint8)
        for label, row in [(3, 15), (4, 45), (1, 75)]:
            offset = np.maximum(0, 35 - z) * 0.75
            distance = ((abs(x - 40) - offset) * spacing[0]) ** 2 + (
                (y - row) * spacing[1]
            ) ** 2
            labels[(distance < 10) & (z >= 4) & (z < 60)] = label
        # Small isolated labels must not create floating tubes.
        labels[1:3, 1:3, 1:3] = 4
        original = labels.copy()
        # The desktop path asks for segment anchors and per-lobe topology.
        # Without these arguments, the spline calculation is skipped.
        terminals, branches = {}, {}
        data = schematic(labels, spacing, lambda *_: None, terminals, branches)
        self.assertTrue(terminals[1] and terminals[3])
        self.assertEqual(set(branches), {"PA", "PV", "Airway"})
        np.testing.assert_array_equal(labels, original)
        scene = trimesh.load(io.BytesIO(data), file_type="glb")
        self.assertEqual(set(scene.geometry), {"PA", "PV", "Airway"})
        for name, row in [("PA", 15), ("PV", 45), ("Airway", 75)]:
            transform, key = scene.graph[name]
            mesh = scene.geometry[key].copy().apply_transform(transform)
            self.assertTrue(mesh.is_volume)
            self.assertEqual(mesh.body_count, 1)
            self.assertGreater(mesh.extents[0], 0.025)
            self.assertGreater(mesh.extents[1], 0.05)
            self.assertAlmostEqual(
                mesh.bounds[:, 2].mean(), -row * spacing[1] / 1000, delta=0.002
            )

    def test_empty_mask(self):
        with self.assertRaises(ValueError):
            schematic(np.zeros((10, 10, 10), np.uint8), [1, 1, 1], lambda *_: None)
