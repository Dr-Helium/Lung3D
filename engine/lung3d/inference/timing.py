"""Only fixed phase names, counters and backend identifiers leave this module."""
from contextlib import contextmanager
from datetime import datetime
import os
from pathlib import Path
import sys
from time import monotonic_ns

from .diagnostics import emit


def record(stage, duration, task=0, backend="none", fallback=False):
    backend = backend.lower().split()[0].split("（")[0]
    if backend not in ("cpu", "mps", "directml", "none"):
        backend = "unknown"
    line = f"{stage} task={task} ms={duration // 1000000} backend={backend} fallback={int(fallback)}"
    write("timing", line)


def write(event, *values):
    if os.environ.get("LUNG_TIMING") == "stderr":
        print("L3D", event, *values, file=sys.stderr, flush=True)
    elif sys.platform == "win32":
        emit(event, *values)
    elif sys.platform == "darwin" and os.environ.get("LUNG_TIMING") == "1":
        try:
            folder = Path.home() / "Library/Logs/Lung3D"
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / "timing.log"
            if path.exists() and path.stat().st_size > 2 * 1024 * 1024:
                path.replace(folder / "timing.previous.log")
            with path.open("a", encoding="utf8") as log:
                print(datetime.now().isoformat(timespec="milliseconds"), os.getpid(), "L3D", event, *values, file=log)
        except OSError:
            pass


@contextmanager
def timed(stage, task=0):
    start = monotonic_ns()
    try:
        yield
    finally:
        record(stage, monotonic_ns() - start, task)
