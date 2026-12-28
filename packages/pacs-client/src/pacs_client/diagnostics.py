"""Only program-defined messages and counts. CLI log files are scoped to one run."""

import datetime
import logging
import time
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

from .rsvs import CheckError

log = logging.getLogger("pacs_client")
log.addHandler(logging.NullHandler())
_stage = ContextVar("pacs_stage", default=("启动", 0.0))
_sink = ContextVar("pacs_sink", default=None)


@contextmanager
def logfile(folder: Path):
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / datetime.datetime.now().strftime("test-%Y%m%d-%H%M%S-%f.log")
    with path.open("x", encoding="utf-8") as stream:
        token = _sink.set(stream)
        try:
            yield path
        finally:
            _sink.reset(token)


def step(name):
    _stage.set((name, time.monotonic()))
    event("开始")


def event(message, *args):
    stage, started = _stage.get()
    elapsed = int((time.monotonic() - started) * 1000) if started else 0
    line = f"[{stage} +{elapsed}ms] " + message % args
    log.info("%s", line)
    if stream := _sink.get():
        stream.write(f"{datetime.datetime.now().isoformat(timespec='milliseconds')} {line}\n")
        stream.flush()


def category(error):
    return type(getattr(error, "reason", error)).__name__


def mime(value):
    kind = value.lower().split(";")[0].strip()
    return (
        kind
        if kind
        in (
            "text/html",
            "text/plain",
            "application/json",
            "application/dicom",
            "application/octet-stream",
            "application/zip",
            "multipart/related",
            "image/jpeg",
            "image/png",
        )
        else "other"
    )


def failure(exc):
    message = str(exc) if isinstance(exc, CheckError) else category(exc)
    event("失败 %s", message)
    return f"{_stage.get()[0]} 失败，{message}"
