"""Read CT inputs without extracting archive paths or persisting image copies."""

import ctypes as C
import io
import os
from pathlib import Path
import stat
import sys
import zipfile

MAX_ENTRIES = 20_000
MAX_TOTAL = 8 * 1024**3
MAX_FILE = 32_000_000
CHANGED = "导入期间文件已发生变化，请重新选择。"
ENCRYPTED = "不支持加密压缩包，请先解压到文件夹后再导入。"
UNREADABLE = "无法读取压缩包，请检查文件是否完整。加密、分卷或不兼容的压缩包请先解压到文件夹。"


def _check_limits(count, total):
    if count > MAX_ENTRIES or total > MAX_TOTAL:
        raise ValueError("文件过多或总大小超过限制，请单独选择目标 CT 序列。")


def _identity(info):
    return info.st_dev, info.st_ino, info.st_mtime_ns, info.st_size


def _folders(root, wanted, report):
    def fail(error):
        raise error

    entries = []
    total = count = 0
    for folder, dirs, files in os.walk(root, onerror=fail):
        dirs[:] = [d for d in dirs if d != "__MACOSX" and not d.startswith(".")
                   and not (sys.platform == "win32" and Path(folder, d).is_junction())]
        count += len(files) + len(dirs)
        _check_limits(count, total)
        for name in files:
            if name.startswith("."):
                continue
            path = Path(folder, name)
            info = path.lstat()
            if not stat.S_ISREG(info.st_mode):
                continue
            total += info.st_size
            _check_limits(count, total)
            key = (path, _identity(info))
            if 0 < info.st_size <= MAX_FILE and (wanted is None or key in wanted):
                entries.append(key)

    for i, key in enumerate(entries):
        if i % 40 == 0:
            report(100 * i / len(entries))
        with key[0].open("rb") as stream:
            if _identity(os.fstat(stream.fileno())) != key[1]:
                raise ValueError(CHANGED)
            yield key, stream


def _zip(path, wanted, report):
    with zipfile.ZipFile(path) as archive:
        files = archive.infolist()
        _check_limits(len(files), sum(f.file_size for f in files))
        for i, f in enumerate(files):
            if i % 40 == 0:
                report(100 * i / len(files))
            if f.flag_bits & 1:
                raise ValueError(ENCRYPTED)
            if f.is_dir() or f.file_size > MAX_FILE or "__MACOSX" in f.filename:
                continue
            key = (i, f.CRC, f.file_size)
            if wanted is None or key in wanted:
                with archive.open(f) as stream:
                    yield key, stream


def _libarchive():
    # Never search the selected folder for code.
    if sys.platform == "win32":
        lib = C.CDLL(str(Path(__file__).resolve().with_name("archive.dll")))
    else:
        lib = C.CDLL("/usr/lib/libarchive.2.dylib" if sys.platform == "darwin" else "libarchive.so.13")
    ptr = C.c_void_p

    def bind(name, result, *args):
        fn = getattr(lib, "archive_" + name)
        fn.argtypes, fn.restype = args, result

    bind("read_new", ptr)
    for name in ("read_support_format_7zip", "read_support_format_rar",
                 "read_support_format_rar5", "read_free", "entry_is_encrypted"):
        bind(name, C.c_int, ptr)
    if sys.platform == "win32":
        bind("read_open_filename_w", C.c_int, ptr, C.c_wchar_p, C.c_size_t)
    else:
        bind("read_open_filename", C.c_int, ptr, C.c_char_p, C.c_size_t)
    bind("read_next_header", C.c_int, ptr, C.POINTER(ptr))
    bind("entry_pathname", C.c_char_p, ptr)
    bind("entry_filetype", C.c_uint, ptr)
    bind("entry_size", C.c_int64, ptr)
    bind("read_data", C.c_ssize_t, ptr, ptr, C.c_size_t)
    bind("filter_bytes", C.c_int64, ptr, C.c_int)
    return lib


def _compressed(path, wanted, report):
    # RAR and solid 7z need sequential access. Decode each archive once per
    # pass, then place selected slices in physical order in the output array.
    lib = _libarchive()
    reader = lib.archive_read_new()
    if not reader:
        raise MemoryError()
    try:
        formats = ("7zip",) if path.suffix.lower() == ".7z" else ("rar", "rar5")
        for fmt in formats:
            if getattr(lib, "archive_read_support_format_" + fmt)(reader) != 0:
                raise ValueError(UNREADABLE)
        if sys.platform == "win32":
            status = lib.archive_read_open_filename_w(reader, str(path), 65536)
        else:
            status = lib.archive_read_open_filename(reader, os.fsencode(path), 65536)
        if status != 0:
            raise ValueError(UNREADABLE)
        entry = C.c_void_p()
        total = count = 0
        info = path.stat()
        identity = _identity(info)
        packed = max(info.st_size, 1)
        while True:
            status = lib.archive_read_next_header(reader, C.byref(entry))
            if status == 1:  # ARCHIVE_EOF
                break
            if status != 0:
                raise ValueError(UNREADABLE)
            if lib.archive_entry_is_encrypted(entry):
                raise ValueError(ENCRYPTED)
            size = lib.archive_entry_size(entry)
            if size < 0:
                raise ValueError(UNREADABLE)
            count += 1
            total += size
            _check_limits(count, total)
            if count % 40 == 1:
                report(min(99, 100 * lib.archive_filter_bytes(reader, -1) / packed))
            name = lib.archive_entry_pathname(entry) or b""
            if not stat.S_ISREG(lib.archive_entry_filetype(entry)) or b"__MACOSX" in name:
                continue
            key = (identity, count, name, size)
            if not 0 < size <= MAX_FILE or (wanted is not None and key not in wanted):
                continue
            buf = C.create_string_buffer(size + 1)
            used = 0
            while used <= size:
                n = lib.archive_read_data(reader, C.byref(buf, used), size + 1 - used)
                if n < 0:
                    raise ValueError(UNREADABLE)
                if not n:
                    break
                used += n
            if used != size:
                raise ValueError(UNREADABLE)
            with io.BytesIO(buf[:size]) as stream:
                yield key, stream
    finally:
        lib.archive_read_free(reader)


def entries(path, report, wanted=None):
    """Yield stable keys and streams valid until the next iteration."""
    try:
        if isinstance(path, (str, os.PathLike)):
            path = Path(path)
            if path.is_dir():
                yield from _folders(path, wanted, report)
                return
            if path.suffix.lower() in (".rar", ".7z"):
                yield from _compressed(path, wanted, report)
                return
        yield from _zip(path, wanted, report)
    except (zipfile.BadZipFile, NotImplementedError) as error:
        raise ValueError(UNREADABLE) from error
    except PermissionError as error:
        raise ValueError("无法访问所选文件或子目录，请检查读取权限。") from error
    except (OSError, AttributeError) as error:
        raise ValueError("读取失败，请确认文件可访问，或先将压缩包解压到文件夹。") from error
