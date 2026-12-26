"""Bounded Windows diagnostic records. Never serialize exception text or paths."""
import sys
from threading import Lock

_output = Lock()

MODULES = ("engine", "dicom_io", "dicom_source", "archive_io", "inference",
           "inference.isolated", "inference.onnx_backend", "inference.sliding_window",
           "parallel", "scheduling", "inference.cpu", "geometry", "tubes", "regions", "lesions")
ERRORS = ("MemoryError", "TimeoutError", "ImportError", "ModuleNotFoundError",
          "FileNotFoundError", "PermissionError", "OSError", "ValueError",
          "RuntimeError", "EOFError", "BrokenPipeError", "Fail", "InvalidArgument",
          "InvalidGraph", "NoSuchFile", "NotImplemented", "RuntimeException", "EPFail")


def emit(event, *values):
    if sys.platform == "win32":
        try:
            with _output:
                print("L3D", event, *values, file=sys.stderr, flush=True)
        except (OSError, ValueError):
            pass


def failure(exc):
    code = type(exc).__name__
    if code not in ERRORS:
        code = "MemoryError" if isinstance(exc, MemoryError) else "Other"
    text = str(exc).lower()
    reason = "unknown"
    for token, name in (("out of memory", "oom"), ("failed to allocate", "oom"),
                        ("bad allocation", "oom"), ("paging file", "commit"),
                        ("dll load", "dll"), ("device removed", "device_removed"),
                        ("device hung", "device_hung"), ("推理输出异常", "scores")):
        if token in text:
            reason = name
            break
    module, line = "other", 0
    tb = exc.__traceback__
    while tb:
        source = tb.tb_frame.f_globals.get("__name__")
        if source in ("__main__", "__mp_main__"):
            source = "engine"
        if source in MODULES:
            module, line = source, tb.tb_lineno
        tb = tb.tb_next
    return code, reason, module, line, getattr(exc, "winerror", None) or 0
