import io
import os
import tempfile
import time
from pathlib import Path
from urllib.error import HTTPError, URLError

import pydicom

from . import diagnostics as diag
from .rsvs import CheckError, require, uid


def verify(data, study, series, item):
    try:
        ds = pydicom.dcmread(io.BytesIO(data))
        require(
            (ds.StudyInstanceUID, ds.SeriesInstanceUID, ds.SOPInstanceUID, ds.SOPClassUID)
            == (study, series, item["uid"], item["class"]),
            "DICOM UID 不匹配",
        )
        meta = ds.file_meta
        require(
            meta.MediaStorageSOPInstanceUID == ds.SOPInstanceUID
            and meta.MediaStorageSOPClassUID == ds.SOPClassUID,
            "文件头 UID 不匹配",
        )
        require(bool(ds.PixelData), "无像素数据")
        if not meta.TransferSyntaxUID.is_compressed:
            from pydicom.pixels.utils import get_expected_length

            n = get_expected_length(ds)
            require(n <= len(ds.PixelData) <= n + n % 2, "像素长度不符")
        else:
            from pydicom.encaps import generate_frames

            n = int(ds.get("NumberOfFrames", 1))
            require(
                sum(1 for frame in generate_frames(ds.PixelData, number_of_frames=n) if frame) == n,
                "封装帧数量不符",
            )
    except CheckError:
        raise
    except Exception as e:
        raise CheckError("DICOM 解析失败 " + type(e).__name__) from e


def save(provider, root, study, series, item, retries=2):
    diag.step("本地目录与已有文件检查")
    folder = root / uid(study) / uid(series)
    require(not folder.parent.is_symlink() and not folder.is_symlink(), "目录包含符号链接")
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / (uid(item["uid"]) + ".dcm")
    require(not target.is_symlink(), "文件为符号链接")
    if target.exists():
        try:
            verify(target.read_bytes(), study, series, item)
            return False
        except ValueError:
            pass
    for attempt in range(retries + 1):
        try:
            data = provider.retrieve(item)
            break
        except (URLError, TimeoutError, ConnectionError) as err:
            if attempt == retries or (
                isinstance(err, HTTPError) and err.code not in (408, 429, 500, 502, 503, 504)
            ):
                raise
            diag.event("重试=%d", attempt + 1)
            time.sleep(2**attempt)
    diag.step("09 DICOM 文件、UID 和像素校验")
    verify(data, study, series, item)
    diag.step("10 原子保存")
    temp = None
    try:
        with tempfile.NamedTemporaryFile(dir=folder, suffix=".part", delete=False) as f:
            temp = Path(f.name)
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        temp.replace(target)
    finally:
        if temp:
            temp.unlink(missing_ok=True)
    return True
