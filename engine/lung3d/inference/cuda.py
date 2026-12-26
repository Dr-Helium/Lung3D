"""Resolve a Windows DXGI LUID in the isolated CUDA worker, never by GPU name."""
import ctypes as c
import os
from pathlib import Path
import sys


def cuda_ordinal(device, driver=None):
    parts = device.split(":")
    if len(parts) == 2:  # command-line self-test uses the CUDA ordinal directly
        return int(parts[1])
    luid = int(parts[2], 16)
    driver = driver or c.WinDLL("nvcuda.dll", winmode=0x800)  # System32
    count = c.c_int()
    if driver.cuInit(0) or driver.cuDeviceGetCount(c.byref(count)):
        raise RuntimeError("CUDA driver unavailable")
    for ordinal in range(count.value):
        gpu, key, mask = c.c_int(), c.c_uint64(), c.c_uint()
        if not driver.cuDeviceGet(c.byref(gpu), ordinal) and not driver.cuDeviceGetLuid(
                c.byref(key), c.byref(mask), gpu) and key.value == luid and luid:
            return ordinal
    raise RuntimeError("No CUDA device matched the selected DXGI adapter")


_handles = []


def load_runtime(root):
    # Use a separate package tree: DirectML and GPU wheels share a module name.
    folder = Path(root) / "cuda"
    if not (folder / "onnxruntime/capi/onnxruntime_providers_cuda.dll").is_file():
        raise FileNotFoundError("CUDA add-on missing")
    sys.path.insert(0, str(folder))
    for path in (folder / "nvidia").glob("*/bin"):
        _handles.append(os.add_dll_directory(str(path)))
    import onnxruntime as ort
    if not Path(ort.__file__).is_relative_to(folder):
        raise RuntimeError("Incorrect ONNX Runtime")
    ort.preload_dlls(directory="")
    return ort
