"""Windows fixed-shape FP32 inference. One session per network."""
import os
import sys

import numpy as np


class Predictor:
    def __init__(self, folder, config, device=None, profile=None, strict=False):
        self.strict = strict
        self.profile = profile
        self.path = str(folder / "network.onnx")
        self.shape = (config["classes"], *config["patch_size"])
        device = device or os.environ.get("LUNG_DEVICE", "0")
        self.cuda = device.startswith("cuda:")
        if self.cuda:
            from .cuda import cuda_ordinal
            self._open(cuda_ordinal(device))
            return
        if device != "cpu":
            try:
                self._open(int(device))
                return
            except Exception as exc:
                if self.strict:
                    raise
                print("DirectML initialization failed:", exc, file=sys.stderr)
        self._open(None)

    def _open(self, adapter):
        import onnxruntime as ort

        options = ort.SessionOptions()
        if self.profile and adapter is not None:
            options.enable_profiling = True
            options.profile_file_prefix = self.profile
        options.intra_op_num_threads = min(7, os.cpu_count() or 1)
        providers = ["CPUExecutionProvider"]
        if adapter is not None and self.cuda:
            providers.insert(0, ("CUDAExecutionProvider", {
                "device_id": adapter, "use_tf32": 0, "cudnn_conv_algo_search": "HEURISTIC",
            }))
        elif adapter is not None:
            options.enable_mem_pattern = False
            options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
            providers.insert(0, ("DmlExecutionProvider", {"device_id": adapter}))
        self.session = ort.InferenceSession(self.path, options, providers=providers)
        self.session.disable_fallback()
        if self.cuda and adapter is not None:
            if "CUDAExecutionProvider" not in self.session.get_providers():
                raise RuntimeError("CUDA unavailable")
            self.device = f"CUDA {adapter}"
            return
        self.device = (f"DirectML {adapter}" if adapter is not None and
                       "DmlExecutionProvider" in self.session.get_providers() else "cpu")

    def _run(self, x):
        scores, = self.session.run(["scores"], {"patch": x})
        if scores.shape != (1, *self.shape) or not np.isfinite(scores).all():
            raise ValueError("推理输出异常")
        # ORT returns a fresh array on every run. The isolated worker copies
        # it directly into shared memory before the next run.
        return scores[0].astype(np.float32, copy=not self.strict)

    def __call__(self, patch):
        x = np.ascontiguousarray(patch, dtype=np.float32)[None, None]
        if self.device != "cpu":
            try:
                return self._run(x)
            except Exception as exc:
                if self.strict:
                    raise
                print("DirectML failed, retrying on CPU:", exc, file=sys.stderr)
            self.session = None
            self._open(None)
        return self._run(x)
