"""Keep a stalled native inference call outside the interactive CT process."""
from math import prod
import multiprocessing as mp
import os
import sys
from time import monotonic, monotonic_ns

import numpy as np

from .diagnostics import emit, failure


def _worker(pipe, buffer, folder, config, device):
    sys.stdout = sys.stderr
    from .onnx_backend import Predictor

    try:
        pipe.send(("metric", ("runtime",)))
        if device.startswith("cuda:"):
            from .cuda import load_runtime
            ort = load_runtime(folder.parents[1])
        else:
            import onnxruntime as ort
        pipe.send(("metric", ("session", *map(int, ort.__version__.split(".")[:3]),
                                int("DmlExecutionProvider" in ort.get_available_providers()),
                                int("CUDAExecutionProvider" in ort.get_available_providers()))))
        model = Predictor(folder, config, device, strict=True)
        scores = np.frombuffer(buffer, np.float32).reshape(model.shape)
        pipe.send(("ready", model.device))
        while pipe.recv():
            # The parent owns the input until it signals us. Overwrite only
            # after inference finishes, then give ownership back to the parent.
            scores[:] = model(scores[0])
            pipe.send(("done", model.device))
    except (EOFError, BrokenPipeError):
        pass
    except Exception as exc:
        pipe.send(("metric", ("error", *failure(exc))))
        pipe.send(("error", str(exc)[:140]))
    finally:
        pipe.close()


class IsolatedPredictor:
    gpu_timeout = 90
    cpu_timeout = 300

    def __init__(self, folder, config, status):
        self.folder, self.config, self.status = folder, config, status
        self.adapter = os.environ.get("LUNG_DEVICE", "0")
        self.device = ("CUDA" if self.adapter.startswith("cuda:") else
                       "CPU" if self.adapter == "cpu" else f"DirectML {self.adapter}")
        self.init_ns = 0
        self.fallback = False
        self.ctx = mp.get_context("spawn")
        shape = (config["classes"], *config["patch_size"])
        self.buffer = self.ctx.RawArray("f", prod(shape))
        self.scores = np.frombuffer(self.buffer, np.float32).reshape(shape)
        self.process = None
        self.first = True

    def _wait(self, phase):
        timeout = self.cpu_timeout if self.adapter == "cpu" else self.gpu_timeout
        start = monotonic()
        while True:
            elapsed = monotonic() - start
            if elapsed >= timeout:
                emit("timeout", timeout, int(self.first))
                raise TimeoutError(f"{phase}超过 {timeout} 秒")
            if elapsed >= 5:
                self.status(f"{self.device} · {phase} {int(elapsed)} 秒")
            if self.pipe.poll(min(5, timeout - elapsed)):
                event, info = self.pipe.recv()
                if event == "metric":
                    emit(*info)
                    continue
                if event == "error":
                    raise RuntimeError(info)
                if event == "ready" and self.adapter != "cpu" and info == "cpu":
                    raise RuntimeError("显卡不可用")
                if self.adapter != "cpu":
                    self.device = info
                return

    def _start(self):
        self.status(f"{self.device} · 初始化分割网络")
        self.pipe, child = self.ctx.Pipe()
        proc = self.ctx.Process(target=_worker, daemon=True,
                                args=(child, self.buffer, self.folder, self.config, self.adapter))
        try:
            proc.start()
            self.process = proc
            emit("worker", proc.pid)
        except Exception:
            self.pipe.close()
            raise
        finally:
            child.close()
        self._wait("初始化网络")
        if self.adapter.startswith("cuda:"):
            emit("cuda_ready", int(self.device.split()[1]))
        else:
            emit("ready", -1 if self.adapter == "cpu" else int(self.adapter))

    def close(self):
        if self.process is None:
            return
        self.pipe.close()
        proc, self.process = self.process, None
        proc.join(0.2)
        if proc.is_alive():
            emit("terminate", proc.pid)
            proc.kill()
            proc.join(2)
        if proc.is_alive():
            raise RuntimeError("推理进程未退出，请重启后选择 CPU")
        emit("exit", proc.exitcode)
        emit("worker", 0)
        proc.close()

    def __call__(self, patch):
        while True:
            try:
                if self.process is None:
                    start = monotonic_ns()
                    try:
                        self._start()
                    finally:
                        self.init_ns += monotonic_ns() - start
                phase = "计算首个图块" if self.first else "计算图块"
                if self.first:
                    emit("first")
                    self.status(f"{self.device} · {phase}")
                self.scores[0] = patch
                self.pipe.send(True)
                self._wait(phase)
                if self.first:
                    emit("inferred")
                self.first = False
                return self.scores.copy()
            except (EOFError, OSError, RuntimeError) as exc:
                emit("error", *failure(exc))
                self.close()
                if self.adapter == "cpu":
                    raise RuntimeError(f"CPU 推理失败 · {exc or '进程退出'}") from exc
                self.fallback = self.first = True
                if self.adapter.startswith("cuda:"):
                    parts = self.adapter.split(":")
                    if len(parts) == 3:
                        emit("cuda_fallback", int(parts[1]))
                        self.adapter = os.environ["LUNG_DEVICE"] = parts[1]
                        self.device = f"DirectML {self.adapter}"
                        self.status(f"CUDA 不可用，切换到 {self.device}")
                        continue
                    raise RuntimeError("CUDA benchmark failed") from exc
                emit("fallback", int(self.adapter))
                # Keep the second network on CPU for the same reconstruction.
                self.adapter = os.environ["LUNG_DEVICE"] = "cpu"
                self.device = "CPU（显卡超时）" if isinstance(exc, TimeoutError) else "CPU（显卡异常）"
                self.first = True
