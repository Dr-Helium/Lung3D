"""Windows x64 diagnostics. No machine serials, UUIDs or device paths."""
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


def adapters():
    # IDXGIFactory::EnumAdapters, IDXGIAdapter::GetDesc (x64).
    def method(obj, slot, *args):
        table = c.cast(obj, c.POINTER(c.POINTER(c.c_void_p))).contents
        return c.WINFUNCTYPE(c.c_long, c.c_void_p, *args)(table[slot])

    from uuid import UUID
    iid = UUID("7b7166ec-21c7-44ae-b21a-c9ae321ae369").bytes_le
    factory = c.c_void_p()
    if c.WinDLL("dxgi.dll", winmode=0x800).CreateDXGIFactory(iid, c.byref(factory)):
        raise OSError("DXGI")
    result = []
    try:
        for index in range(64):
            adapter = c.c_void_p()
            if method(factory, 7, c.c_uint, c.c_void_p)(factory, index, c.byref(adapter)):
                break
            try:
                info = c.create_string_buffer(304)
                if not method(adapter, 8, c.c_void_p)(adapter, info):
                    vendor, model, _, _, vram, _, _, luid = struct.unpack_from("<4I4Q", info.raw, 256)
                    if vendor != 0x1414:
                        result.append((index, vendor, model, vram >> 20, luid))
            finally:
                method(adapter, 2)(adapter)
    finally:
        method(factory, 2)(factory)
    return result


def cuda_devices():
    driver = c.WinDLL("nvcuda.dll", winmode=0x800)
    count = c.c_int()
    if driver.cuInit(0) or driver.cuDeviceGetCount(c.byref(count)):
        raise RuntimeError("CUDA driver")
    for i in range(count.value):
        gpu, luid, nodes = c.c_int(), c.c_uint64(), c.c_uint()
        if driver.cuDeviceGet(c.byref(gpu), i):
            continue
        if driver.cuDeviceGetLuid(c.byref(luid), c.byref(nodes), gpu):
            luid.value = 0
        yield i, luid.value


def choose():
    # OPENFILENAMEW; keep the current directory unchanged.
    class Dialog(c.Structure):
        _fields_ = [(k, c.c_uint32 if k in ("size", "max", "index", "capacity", "title_size",
                                             "flags", "offsets", "reserved", "extra") else c.c_void_p)
                    for k in ("size", "owner", "instance", "filter", "custom", "max", "index",
                              "file", "capacity", "file_title", "title_size", "dir", "title", "flags",
                              "offsets", "extension", "data", "hook", "template", "ptr", "reserved", "extra")]
    buf = c.create_unicode_buffer(32768)
    filt = c.create_unicode_buffer("CT (ZIP / RAR / 7Z)\0*.zip;*.rar;*.7z\0\0")
    title = c.create_unicode_buffer("选择本地 CT 压缩包 · 自动测试层数最多的序列")
    d = Dialog(size=c.sizeof(Dialog), filter=c.addressof(filt), file=c.addressof(buf),
               capacity=len(buf), title=c.addressof(title), flags=0x180c, index=1)
    if c.windll.comdlg32.GetOpenFileNameW(c.byref(d)):
        return buf.value
    if c.windll.comdlg32.CommDlgExtendedError():
        raise OSError("dialog")
    return ""


def mac_info():
    import subprocess
    def sysctl(key):
        return int(subprocess.check_output(["/usr/sbin/sysctl", "-n", key]))
    return sysctl("hw.physicalcpu"), sysctl("hw.memsize") / 2**30


def mac_choose():
    import subprocess
    result = subprocess.run(["/usr/bin/osascript", "-e",
        'POSIX path of (choose file with prompt "选择 CT 压缩包（ZIP、RAR 或 7Z）")'],
        capture_output=True, text=True)
    if result.returncode and "-128" not in result.stderr:
        raise OSError("dialog")
    return result.stdout.rstrip("\n")
