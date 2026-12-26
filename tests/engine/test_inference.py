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


class DirectMLTests(TestCase):
    def setUp(self):
        from pathlib import Path
        from unittest.mock import MagicMock
        from inference.onnx_backend import Predictor

        self.runtime = MagicMock()
        fake = patch.dict("sys.modules", {"onnxruntime": self.runtime})
        fake.start()
        self.addCleanup(fake.stop)
        self.gpu, self.cpu = MagicMock(), MagicMock()
        self.gpu.get_providers.return_value = ["DmlExecutionProvider", "CPUExecutionProvider"]
        self.factory = self.runtime.InferenceSession
        self.factory.side_effect = [self.gpu, self.cpu]
        self.create = lambda device: Predictor(Path("unused"), dict(classes=2, patch_size=[3]*3), device)
        self.block = np.ones((3, 3, 3), dtype="f")
        self.scores = np.ones((1, 2, 3, 3, 3), dtype="f")
        self.cpu.run.return_value = [self.scores]

    def test_explicit_adapter_and_independent_fp32(self):
        self.gpu.run.return_value = [self.scores]
        model = self.create("2")
        self.assertEqual(model.device, "DirectML 2")
        options = self.factory.call_args.args[1]
        self.assertFalse(options.enable_mem_pattern)
        self.assertEqual(options.execution_mode, self.runtime.ExecutionMode.ORT_SEQUENTIAL)
        self.assertEqual(self.factory.call_args.kwargs["providers"][0], ("DmlExecutionProvider", {"device_id": 2}))
        scores = model(self.block)
        scores *= 0
        self.assertEqual(scores.dtype, np.float32)
        self.assertTrue(self.scores.all())

    def test_retry_same_patch_and_stay_on_cpu(self):
        self.gpu.run.side_effect = RuntimeError("out of memory")
        model = self.create("0")
        np.testing.assert_equal(model(self.block), self.scores[0])
        self.assertEqual(model.device, "cpu")
        model(self.block)
        self.gpu.run.assert_called_once()
        self.assertEqual(self.cpu.run.call_count, 2)

    def test_init_failure(self):
        self.factory.side_effect = [RuntimeError("missing driver"), self.cpu]
        self.assertEqual(self.create("1").device, "cpu")
        self.assertEqual(self.factory.call_args.kwargs["providers"], ["CPUExecutionProvider"])

    def test_nonfinite_and_forced_cpu(self):
        self.gpu.run.return_value = [self.scores * np.nan]
        model = self.create("1")
        np.testing.assert_equal(model(self.block), self.scores[0])
        self.factory.side_effect = [self.cpu]
        self.cpu.run.return_value = [self.scores * np.inf]
        with self.assertRaises(ValueError):
            self.create("cpu")(self.block)
        self.assertEqual(self.factory.call_args.kwargs["providers"], ["CPUExecutionProvider"])


def _stall_gpu(pipe, buffer, folder, config, device):
    import time
    pipe.send(("ready", "cpu" if device == "cpu" else f"DirectML {device}"))
    pipe.recv()
    if device != "cpu":
        time.sleep(30)
        return
    scores = np.frombuffer(buffer, np.float32).reshape(2, 3, 3, 3)
    scores[1] = scores[0] * 2
    pipe.send(("done", "cpu"))
    pipe.close()


class WorkerTimeoutTests(TestCase):
    def test_stalled_patch_retried_and_next_network_keeps_cpu(self):
        from inference.isolated import IsolatedPredictor
        import os

        messages = []
        config = dict(classes=2, patch_size=[3]*3)
        block = np.arange(27, dtype="f").reshape(3, 3, 3)
        with patch.dict(os.environ, LUNG_DEVICE="1"), patch("inference.isolated._worker", _stall_gpu):
            predictor = IsolatedPredictor(None, config, messages.append)
            predictor.gpu_timeout = 2
            try:
                result = predictor(block)
                np.testing.assert_array_equal(result, [block, block * 2])
                self.assertTrue(any("DirectML 1 · 计算首个图块" in m for m in messages))
                self.assertIn("显卡超时", predictor.device)
                self.assertEqual(IsolatedPredictor(None, config, messages.append).adapter, "cpu")
            finally:
                predictor.close()
            self.assertIsNone(predictor.process)


def _crash_worker(pipe, buffer, folder, config, device):
    import os
    os._exit(17)


class DiagnosticTests(TestCase):
    def test_private_exception(self):
        from inference.diagnostics import failure
        try:
            raise RuntimeError("out of memory: C:/Users/Patient-123/image.dcm")
        except RuntimeError as exc:
            record = failure(exc)
        self.assertEqual(record[:2], ("RuntimeError", "oom"))
        self.assertNotIn("Patient", repr(record))

    def test_worker_exit_logged(self):
        import os
        from inference.isolated import IsolatedPredictor
        with patch.dict(os.environ, LUNG_DEVICE="cpu"), \
                patch("inference.isolated._worker", _crash_worker), \
                patch("inference.isolated.emit") as emit:
            predictor = IsolatedPredictor(None, dict(classes=2, patch_size=[3]*3), lambda _: None)
            predictor.cpu_timeout = 5
            with self.assertRaisesRegex(RuntimeError, "CPU 推理失败"):
                predictor(np.zeros((3, 3, 3), dtype="f"))
            emit.assert_any_call("exit", 17)
            emit.assert_any_call("worker", 0)


def _cuda_failure(pipe, buffer, folder, config, device):
    if device.startswith("cuda:"):
        pipe.send(("error", "CUDA unavailable"))
        return
    pipe.send(("ready", f"DirectML {device}"))
    pipe.recv()
    scores = np.frombuffer(buffer, np.float32).reshape(2, 3, 3, 3)
    scores[1] = scores[0] * 3
    pipe.send(("done", f"DirectML {device}"))


class CudaTests(TestCase):
    def test_match_luid_instead_of_dxgi_index(self):
        from inference.cuda import cuda_ordinal
        from unittest.mock import MagicMock
        driver = MagicMock()
        driver.cuInit.return_value = 0
        def set_value(ptr, value):
            ptr._obj.value = value
            return 0
        driver.cuDeviceGetCount.side_effect = lambda ptr: set_value(ptr, 2)
        driver.cuDeviceGet.side_effect = set_value
        driver.cuDeviceGetLuid.side_effect = lambda ptr, mask, dev: set_value(ptr, 0xaa + dev.value)
        self.assertEqual(cuda_ordinal("cuda:0:ab", driver), 1)
        with self.assertRaises(RuntimeError):
            cuda_ordinal("cuda:0:cd", driver)

    def test_cuda_provider_and_implicit_fallback(self):
        from inference.onnx_backend import Predictor
        from pathlib import Path
        from unittest.mock import MagicMock
        ort = MagicMock()
        session = ort.InferenceSession.return_value
        session.get_providers.return_value = ["CUDAExecutionProvider", "CPUExecutionProvider"]
        with patch.dict("sys.modules", onnxruntime=ort):
            config = dict(classes=2, patch_size=[3]*3)
            net = Predictor(Path("."), config, "cuda:1", strict=True)
            self.assertEqual(net.device, "CUDA 1")
            provider, options = ort.InferenceSession.call_args.kwargs["providers"][0]
            self.assertEqual(provider, "CUDAExecutionProvider")
            self.assertEqual(options["device_id"], 1)
            self.assertEqual(options["use_tf32"], 0)
            session.get_providers.return_value = ["CPUExecutionProvider"]
            with self.assertRaises(RuntimeError):
                Predictor(Path("."), config, "cuda:1", strict=True)

    def test_retry_matching_directml_and_remember(self):
        import os
        from inference.isolated import IsolatedPredictor
        with patch.dict(os.environ, LUNG_DEVICE="cuda:3:abcdef"), patch("inference.isolated._worker", _cuda_failure):
            net = IsolatedPredictor(None, dict(classes=2, patch_size=[3]*3), lambda _: None)
            try:
                x = np.ones((3, 3, 3), "f")
                np.testing.assert_equal(net(x), [x, x * 3])
                self.assertEqual(net.device, "DirectML 3")
                self.assertTrue(net.fallback)
                self.assertGreater(net.init_ns, 0)
                self.assertEqual(os.environ["LUNG_DEVICE"], "3")
            finally:
                net.close()

    def test_timing_only_structured_fields(self):
        from inference import timing
        with patch.object(timing.sys, "platform", "win32"), patch.object(timing, "emit") as out:
            timing.record("infer", 12567000, 117, "DirectML 3", True)
            out.assert_called_once_with("timing", "infer task=117 ms=12 backend=directml fallback=1")
