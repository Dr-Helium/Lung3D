from io import BytesIO
from threading import Event
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile

import numpy as np

import archive_io
import dicom_io
import scheduling
from inference.cpu import CpuGroup
from inference.sliding_window import blend


class ParallelTests(TestCase):
    def test_physical_masks_and_memory_budget(self):
        mask = 0x5555 | (0xffff << 16)
        plan = scheduling.cpu_plan(24, 54, mask, 0x5555, 180)
        self.assertEqual(len(plan), 8)
        self.assertEqual(sum(bits for _, bits in plan), mask)
        for threads, bits in plan:
            self.assertEqual(threads, 3)
            self.assertEqual(bits.bit_count(), 3)
            self.assertEqual((bits & 0x5555).bit_count(), 1)
        self.assertEqual(len(scheduling.cpu_plan(24, 25, mask, 0x5555, 180)), 4)
        self.assertEqual(len(scheduling.cpu_plan(24, 54, mask, 0x5555, 1)), 1)
        self.assertEqual(scheduling.cpu_plan(12, 19, 0, 0, 180), [(6, 0), (6, 0)])
        self.assertEqual(scheduling.cpu_plan(2, 4, 0, 0, 180), [(2, 0)])
        self.assertEqual([scheduling.geometry_workers(n, 32) for n in (1, 2, 4, 8, 24)], [1, 2, 3, 7, 8])
        self.assertEqual(scheduling.geometry_workers(24, 3), 1)

    def test_out_of_order_workers_preserve_blend_and_close(self):
        second = Event()
        closed = []

        def infer(x):
            return np.stack([x, 1-x])

        class Worker:
            def __init__(self, folder, config, status, option):
                self.index = option[1]

            def _start(self):
                pass

            def __call__(self, block):
                if self.index:
                    second.set()
                elif not second.wait(timeout=5):
                    raise RuntimeError("no concurrent work")
                return infer(block)

            def close(self):
                closed.append(self.index)

        x = np.random.default_rng(3).random((11, 9, 7), dtype=np.float32)
        args = x, (4, 4, 4), 2
        with patch("inference.cpu.IsolatedPredictor", Worker):
            with CpuGroup(None, None, None, [(2, 0), (2, 1)]) as group:
                actual = blend(*args, group, lambda *_: None)
        np.testing.assert_array_equal(actual, blend(*args, infer, lambda *_: None))
        self.assertCountEqual(closed, [0, 1])

    def test_stream_lifetime_and_slice_order(self):
        from multiprocessing.pool import ThreadPool
        def entries(*args):
            for i in reversed(range(35)):
                with BytesIO(bytes([i])) as stream:
                    yield i, stream

        def decode(stream, pool, h, w):
            return np.full((h, w), stream.read()[0], np.int16)

        group = (dict(shape=[5, 3, 35]), list(range(35)))
        with patch.object(dicom_io.dicom_source, "entries", entries), patch.object(dicom_io, "decode", decode):
            with ThreadPool(3) as workers:
                v = dicom_io.read(None, group, lambda *_: None, workers)
        np.testing.assert_array_equal(v[:, 0, 0], np.arange(35))

    def test_package_preserves_each_jpeg(self):
        x = np.random.default_rng(4).integers(-1100, 300, (71, 32, 32), dtype=np.int16)
        data = archive_io.package({}, x, [], b"mesh", progress=lambda *_: None)
        with ZipFile(BytesIO(data)) as archive:
            self.assertEqual(archive.read("model.glb"), b"mesh")
            for i, image in enumerate(x):
                self.assertEqual(archive.read(f"ct/{i}.jpg"), archive_io.jpeg(image))

    def test_failed_cpu_group_restarts_network_at_lower_concurrency(self):
        import os
        import tempfile
        from pathlib import Path
        import inference

        config = dict(classes=2, patch_size=[4]*3, spacing=[1]*3,
                      intensity=dict(percentile_00_5=-100, percentile_99_5=100, mean=0, std=1))
        seen, closed = [], []

        class Worker:
            def __init__(self, folder, config, status, option):
                self.threads = option[0]
                seen.append(self.threads)

            def _start(self):
                pass

            def __call__(self, x):
                if self.threads == 3:
                    raise RuntimeError("out of memory")
                return np.stack([np.zeros_like(x), np.ones_like(x)])

            def close(self):
                closed.append(self.threads)

        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, LUNG_DEVICE="cpu"), \
                patch.object(inference, "_configuration", return_value=config), \
                patch("scheduling.resources", return_value=(6, 20, 0, 0)), \
                patch("inference.cpu.IsolatedPredictor", Worker), patch.object(inference, "record") as record:
            model = Path(temp) / "weights/Dataset117/network.onnx"
            model.parent.mkdir(parents=True)
            model.touch()
            volume = np.zeros((8, 8, 8), np.int16)
            result = inference.predict(volume, [1]*3, 117, Path(temp), lambda *_: None)
            np.testing.assert_array_equal(result, np.ones_like(volume))
            self.assertEqual(seen, [3, 3, 6])
            self.assertCountEqual(closed, seen)
            self.assertIn(("infer", "CPU 1×6", True),
                          [(c.args[0], *c.args[3:]) for c in record.call_args_list])
