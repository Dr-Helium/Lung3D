"""Synthetic cases for the standalone postprocessing comparison."""
import io
from pathlib import Path
import struct
import sys
from unittest import TestCase
from unittest.mock import patch

import numpy as np
from scipy import ndimage as nd

path = Path(__file__).resolve().parents[2] / "apps/postbench"
original = sys.path.copy()
try:
    sys.path.insert(0, str(path))
    import hardware
    import runner
    runner.load()
finally:
    sys.path[:] = original


def core(bits, level):
    record = bytearray(48)
    struct.pack_into("<IIBB", record, 0, 0, 48, int(bits.bit_count() > 1), level)
    struct.pack_into("<HQH", record, 30, 1, bits, 0)
    return record


class PhysicalCores(TestCase):
    def test_hybrid_masks_and_parent_restrictions(self):
        # Non-adjacent siblings, high-numbered processors and efficiency cores.
        records = core(0x101, 1) + core(0x202, 1) + core(1<<40, 0) + core(1<<41, 0)
        self.assertEqual(hardware.masks(records, (1<<64)-1), (3 | (3<<40), 3))
        self.assertEqual(hardware.masks(records, 0x300 | (1<<41)), (0x300 | (1<<41), 0x300))
        with self.assertRaises(ValueError):
            hardware.masks(records[:-1], 0xff)
        with self.assertRaises(ValueError):
            hardware.masks(records, 0)

    def test_single_cuda_card_two_dxgi_entries(self):
        adapters = [(0, 0x10de, 0x2684, 24138, 11), (1, 0x10de, 0x2684, 24138, 12)]
        with patch.object(hardware, "adapters", return_value=adapters), \
                patch.object(hardware, "cuda_devices", return_value=[(0, 12)]), \
                patch("sys.stdout", new_callable=io.StringIO) as log:
            self.assertEqual(runner.diagnose(), "1")
            self.assertIn("cuda_ordinal=-1", log.getvalue())
            self.assertIn("cuda_ordinal=0", log.getvalue())


class Postprocessing(TestCase):
    def test_no_filter_seams(self):
        x = np.random.default_rng(1).standard_normal((81, 79, 83), dtype="f")
        for sigma in (0.58, 0.93):
            expected = nd.gaussian_filter(x, sigma)
            np.testing.assert_array_equal(runner.k.threaded_filter(x, sigma, 4), expected)

    def test_payload_comparison(self):
        v = np.arange(4*16*16, dtype=np.int16).reshape(4,16,16)
        meshes = (b"raw", b"tree", b"anatomy", b"lobar")
        result = runner.package_fast({}, v, meshes, 3)
        original = runner.archive_io.package({}, v, [], b"tree", b"raw", b"anatomy", b"lobar",
                                              progress=runner.quiet)
        self.assertTrue(runner.same_package(original, result))
        self.assertFalse(runner.same_package(original, runner.package_fast({}, v-400, meshes, 2)))

    def test_geometry_changes_are_detected(self):
        import trimesh
        a = runner.k.export([("PA", trimesh.creation.box())])
        b = runner.k.export([("PA", trimesh.creation.box(extents=(1,1,2)))])
        self.assertEqual(runner.compare(a, a), "bytes")
        self.assertEqual(runner.compare(a, None), "missing")
        self.assertEqual(runner.compare(a, b), "vertices")


class SampledCPU(TestCase):
    def test_physical_core_budget(self):
        bench = runner.cpubench
        mask = (1 << 24)-1
        fast = (1 << 8)-1
        variants = bench.plans(mask, fast, 4)
        self.assertIn((3, 8, mask), variants)
        self.assertIn((4, 6, mask), variants)
        self.assertIn((1, 8, fast), variants)
        self.assertEqual(variants[0], (1, 7, mask))
        for jobs, threads, affinity in variants:
            groups = bench.split_masks(affinity, fast, jobs)
            self.assertEqual(sum(groups), affinity)
            self.assertEqual(sum(part.bit_count() for part in groups), affinity.bit_count())
            self.assertTrue(all(part.bit_count() >= threads for part in groups))
            self.assertLessEqual(jobs, 4)
        self.assertEqual([bench.geometry_workers(n, 12) for n in (1,2,4,6,8,12,24)], [1,2,3,5,7,8,8])
        self.assertEqual(bench.geometry_workers(24, 3), 3)

    def test_capture_normalized_grid(self):
        arr = np.arange(7*5*9, dtype="f").reshape(7,5,9)
        patches, total = runner.cpubench.capture(arr, (3,4,5))
        self.assertEqual(total, 4*2*3)
        self.assertEqual(patches.shape, (3,3,4,5))
        self.assertFalse(np.shares_memory(patches, arr))
        self.assertEqual(patches.dtype, np.float32)

    def test_capture_does_not_change_blend(self):
        original = runner.engine.inference.blend
        x = np.zeros((4,4,4), dtype="f")
        def predict(_, spacing, task):
            return runner.engine.inference.blend(x, [4]*3, 1, lambda p: p[None].copy(), lambda *_: None)
        with patch.object(runner.engine, "predict", side_effect=predict):
            samples = {}
            self.assertIsNone(runner.predict_sampled(None, None, 117, samples, True))
            self.assertIs(runner.engine.inference.blend, original)
            self.assertEqual(samples[117][1], 1)
            self.assertEqual(runner.predict_sampled(None, None, 291, samples, False).shape, x.shape)
            self.assertIs(runner.engine.inference.blend, original)

    def test_bad_classification_is_not_ranked(self):
        logs = []
        base = np.zeros((1, 30), dtype=np.uint8)
        fake = [(base, dict(sum_peak_mib=512, patches_s=1)),
                (base+1, dict(sum_peak_mib=512, patches_s=10))]
        with patch.object(runner.cpubench, "experiment", side_effect=fake):
            ok = runner.cpubench.run({117:(None, 180)}, None, 255, 255, 9,
                                    lambda event, **values: logs.append((event, values)))
        self.assertFalse(ok)
        self.assertEqual(logs[-1][1]["mode"], "1x7")
