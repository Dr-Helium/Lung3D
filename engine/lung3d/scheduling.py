"""Physical CPU and memory limits for desktop child processes."""
import os
import sys
import ctypes as c
import struct


def masks(records, allowed):
    cores = []
    pos = 0
    while pos < len(records):
        kind, size = struct.unpack_from("<II", records, pos)
        if size < 8 or pos + size > len(records):
            raise ValueError("invalid processor record")
        if kind == 0:
            if size < 48 or struct.unpack_from("<H", records, pos+30)[0] != 1:
                raise ValueError("unexpected core layout")
            mask, group = struct.unpack_from("<QH", records, pos+32)
            available = mask & allowed
            if group == 0 and available:
                cores.append((records[pos+9], available & -available))
        pos += size
    if not cores:
        raise ValueError("empty processor set")
    best = max(level for level, _ in cores)
    return sum(bit for _, bit in cores), sum(bit for level, bit in cores if level == best)


def topology():
    kernel = c.WinDLL("kernel32", use_last_error=True)
    if kernel.GetActiveProcessorGroupCount() != 1:
        raise RuntimeError("multi-group CPU unsupported")
    length = c.c_ulong()
    query = kernel.GetLogicalProcessorInformationEx
    query(0, None, c.byref(length))
    data = c.create_string_buffer(length.value)
    allowed, system = c.c_size_t(), c.c_size_t()
    if not query(0, data, c.byref(length)) or not kernel.GetProcessAffinityMask(
            c.c_void_p(-1), c.byref(allowed), c.byref(system)):
        raise c.WinError(c.get_last_error())
    return masks(data.raw[:length.value], allowed.value)


def bind(mask):
    kernel = c.WinDLL("kernel32", use_last_error=True)
    if not kernel.SetProcessAffinityMask(c.c_void_p(-1), c.c_size_t(mask)):
        raise c.WinError(c.get_last_error())


def free_gib():
    data = c.create_string_buffer(64)
    struct.pack_into("<I", data, 0, 64)
    if not c.windll.kernel32.GlobalMemoryStatusEx(data):
        return 0
    return min(struct.unpack_from("<Q", data, i)[0] for i in (16, 32)) / 2**30


def mac_info():
    import subprocess
    def sysctl(key):
        return int(subprocess.check_output(["/usr/sbin/sysctl", "-n", key]))
    return sysctl("hw.physicalcpu"), sysctl("hw.memsize") / 2**30


def split_masks(mask, fast, jobs):
    # Distribute highest-class cores evenly before assigning efficiency cores.
    bits = [1 << i for i in range(mask.bit_length()) if mask & (1 << i)]
    bits.sort(key=lambda b: not (b & fast))
    return [sum(bits[i::jobs]) for i in range(jobs)]


def resources():
    try:
        if sys.platform == "win32":
            mask, fast = topology()
            return mask.bit_count(), free_gib(), mask, fast
        if sys.platform == "darwin":
            n, total = mac_info()
            return n, total * 0.8, 0, 0
    except (OSError, ValueError, RuntimeError, struct.error):
        pass
    return min(4, os.cpu_count() or 1), 0, 0, 0


def geometry_workers(n, gib):
    return max(1, min(8, n if n <= 2 else n - 1, int((gib - 3) / 2)))


def cpu_plan(n, gib, mask, fast, patches):
    limit = min(8 if mask else 2, n // 3, int((gib - 4) / 5), patches)
    jobs = next(k for k in (8, 4, 2, 1) if k <= max(1, limit))
    threads = min(8, n // jobs)
    return [(threads, bits) for bits in split_masks(mask, fast, jobs)]


def configure(mask):
    if mask:
        try:
            bind(mask)
        except OSError:
            pass
    for key in ("OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "OMP_NUM_THREADS",
                "VECLIB_MAXIMUM_THREADS", "VTK_SMP_MAX_THREADS"):
        os.environ[key] = "1"
