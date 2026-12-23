"""Check streaming inference against full-volume accumulation, without a GPU."""
from itertools import product
from unittest import TestCase
from unittest.mock import patch

import numpy as np

from inference.sliding_window import blend


class WindowTests(TestCase):
    def test_matches_full_float32_scores(self):
        for shape, size, classes in [
            ((6, 5, 4), (6, 5, 4), 5),
            ((41, 13, 15), (15, 8, 9), 25),
            ((57, 12, 9), (10, 9, 9), 5),
        ]:
            with self.subTest(shape=shape):
                rng = np.random.default_rng(11)
                x = rng.random(shape, dtype=np.float32)
                scores = np.zeros((classes, *shape), 'f')
                weights = np.ones(size, 'f')
                for j, n in enumerate(size):
                    weights *= np.exp(-0.5 * ((np.arange(n)-(n-1)/2)/(n/8))**2).reshape(
                        [n if i == j else 1 for i in range(3)])
                indices = list(product(*[
                    np.linspace(0, l-n, int(np.ceil((l-n)/(0.5*n)))+1).round().astype(int)
                    for n, l in zip(size, shape)
                ]))
                # Patch-specific scores ensure every overlapping contribution matters.
                def infer(block):
                    return np.random.default_rng(int(block.flat[0]*1e6)).normal(
                        size=(classes, *size)).astype('f')

                for index in indices:
                    sl = tuple(slice(k, k+n) for k, n in zip(index, size))
                    scores[(slice(None), *sl)] += infer(x[sl]) * weights
                events = []
                with patch('inference.sliding_window.np.zeros', wraps=np.zeros) as alloc:
                    actual = blend(x, size, classes, infer, lambda *args: events.append(args))
                alloc.assert_any_call((classes, size[0], *shape[1:]), 'f')
                np.testing.assert_array_equal(actual, scores.argmax(0))
                self.assertEqual(events, [(i+1, len(indices)) for i in range(len(indices))])


class DeviceTests(TestCase):
    def test_gpu_transfer_failure_uses_cpu(self):
        from pathlib import Path
        from unittest.mock import MagicMock
        from inference.pytorch import Predictor

        torch, factory = MagicMock(), MagicMock()
        torch.backends.mps.is_available.return_value = False
        torch.cuda.is_available.return_value = True
        net = factory.get_network_from_plans.return_value
        net.to.side_effect = RuntimeError("out of memory")
        config = dict(classes=5, architecture=dict(network_class_name="test", arch_kwargs={},
                                                    _kw_requires_import=[]))
        with patch.dict("sys.modules", {"torch": torch,
                "nnunetv2.utilities.get_network_from_plans": factory}):
            predictor = Predictor(Path("unused"), config)
        net.to.assert_called_once_with("cuda")
        net.cpu.assert_called_once()
        self.assertEqual(predictor.device, "cpu")

    def test_failed_gpu_patch_retries_and_checks_cpu_result(self):
        from unittest.mock import MagicMock
        from inference.pytorch import Predictor

        predictor = Predictor.__new__(Predictor)
        predictor.net = MagicMock()
        predictor.net.side_effect = RuntimeError("out of memory")
        cpu_output = predictor.net.cpu.return_value.return_value[0].numpy
        block = np.ones((2, 2, 2), dtype="f")
        with patch.dict("sys.modules", {"torch": MagicMock()}):
            predictor.device = "mps"
            cpu_output.return_value = block
            np.testing.assert_array_equal(predictor(block), block)
            self.assertEqual(predictor.device, "cpu")
            predictor.device = "cuda"
            cpu_output.return_value = np.full_like(block, np.nan)
            with self.assertRaisesRegex(ValueError, "推理数值异常"):
                predictor(block)
