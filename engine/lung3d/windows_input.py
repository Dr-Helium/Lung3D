"""Line protocol for Windows anonymous pipes, with no blocking read during a build."""
import os
import sys
import time


def _pipe_available(fd):
    import ctypes as c
    import msvcrt
    from ctypes import wintypes

    handle = msvcrt.get_osfhandle(fd)
    peek = c.WinDLL("kernel32", use_last_error=True).PeekNamedPipe
    peek.argtypes = [wintypes.HANDLE, c.c_void_p, wintypes.DWORD,
                     c.c_void_p, c.POINTER(wintypes.DWORD), c.c_void_p]
    peek.restype = wintypes.BOOL
    count = wintypes.DWORD()

    def available():
        if peek(handle, None, 0, None, c.byref(count), None):
            return count.value
        error = c.get_last_error()
        if error in (109, 232, 233):  # pipe closed by host
            return -1
        raise c.WinError(error)

    return available


def _lines(active, available, read):
    pending = bytearray()
    while True:
        size = 65536
        if active():
            ready = available()
            if ready < 0:
                return
            if not ready:
                time.sleep(0.02)
                continue
            size = min(size, ready)
        chunk = read(size)
        if not chunk:
            return
        pending.extend(chunk)
        while (end := pending.find(b"\n")) >= 0:
            line = pending[:end].decode("utf-8").rstrip("\r")
            del pending[:end + 1]
            yield line


def commands(active):
    # Use the same raw reader for the entire session: TextIOWrapper can
    # prefetch the next command and leave the OS pipe apparently empty.
    fd = sys.stdin.fileno()
    return _lines(active, _pipe_available(fd), lambda size: os.read(fd, size))
