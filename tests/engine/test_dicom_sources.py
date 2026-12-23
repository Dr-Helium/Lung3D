"""Exercise the real archive readers with small synthetic, out-of-order CT slices."""
import io
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import zipfile
from zlib import crc32

import numpy as np
from pydicom.dataset import FileDataset, FileMetaDataset
from pydicom.uid import CTImageStorage, ExplicitVRLittleEndian, generate_uid

import dicom_io
import dicom_source


def slice_bytes(uid, z):
    fm = FileMetaDataset()
    fm.TransferSyntaxUID = ExplicitVRLittleEndian
    fm.MediaStorageSOPClassUID = CTImageStorage
    fm.MediaStorageSOPInstanceUID = generate_uid()
    s = FileDataset("", {}, file_meta=fm, preamble=bytes(128))
    s.Modality = "CT"
    s.SeriesInstanceUID = uid
    s.Rows = s.Columns = 4
    s.ImageOrientationPatient = [1, 0, 0, 0, 1, 0]
    s.ImagePositionPatient = [0, 0, z]
    s.PixelSpacing = [.8, .7]
    s.SamplesPerPixel = 1
    s.PhotometricInterpretation = "MONOCHROME2"
    s.BitsAllocated = s.BitsStored = 16
    s.HighBit = 15
    s.PixelRepresentation = 1
    s.RescaleSlope = 2
    s.RescaleIntercept = -990
    s.PixelData = np.full((4, 4), z, dtype="<i2").tobytes()
    buf = io.BytesIO()
    s.save_as(buf, enforce_file_format=True)
    return buf.getvalue()


def rar4(files):
    # Stored files avoid a dependency on a commercial RAR encoder.
    def header(kind, flags, body):
        block = struct.pack("<BHH", kind, flags, len(body) + 7) + body
        return struct.pack("<H", crc32(block) & 65535) + block

    out = b"Rar!\x1a\x07\x00" + header(0x73, 0, bytes(6))
    for name, data in files.items():
        name = name.encode()
        body = struct.pack("<IIBIIBBHI", len(data), len(data), 3, crc32(data),
                           0, 20, 0x30, len(name), 0o100644)
        out += header(0x74, 0x8000, body + name) + data
    return out + header(0x7b, 0, b"")


def rar5(files):
    def vint(n):
        return bytes([n]) if n < 128 else bytes([128 | (n & 127)]) + vint(n >> 7)

    def header(body):
        block = vint(len(body)) + body
        return struct.pack("<I", crc32(block)) + block

    out = b"Rar!\x1a\x07\x01\x00" + header(bytes([1, 0, 0]))
    for name, data in files.items():
        name = name.encode()
        body = bytes([2, 2]) + vint(len(data)) + vint(4) + vint(len(data)) + vint(0o100644)
        body += struct.pack("<I", crc32(data)) + bytes([0, 1]) + vint(len(name)) + name
        out += header(body) + data
    return out + header(bytes([5, 0, 0]))


def progress(*args):
    pass


class SourceTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.source = self.root / "病例.01"
        self.source.mkdir()
        uid = generate_uid()
        self.files = {f"CT/{i}": slice_bytes(uid, z) for i, z in enumerate([2, 0, 1])}
        self.files["readme.txt"] = b"ignore me"
        for name, data in self.files.items():
            path = self.source / name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(data)

    def check_source(self, path):
        group, = dicom_io.scan(path, progress)
        self.assertEqual(group[0]["shape"], [4, 4, 3])
        volume = dicom_io.read(path, group, progress)
        for i, image in enumerate(volume):
            np.testing.assert_array_equal(image, -990 + 2*i)

    def test_inputs(self):
        for name, encode in [("old.RAR", rar4), ("new.rar", rar5)]:
            with self.subTest(name=name):
                path = self.root / name
                path.write_bytes(encode(self.files))
                self.check_source(path)
        path = self.root / "胸部.7Z"
        subprocess.run(["bsdtar", "--format", "7zip", "-cf", path, "-C", self.source, "."], check=True)
        self.check_source(path)
        path = self.root / "胸部.zip"
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            for name, data in self.files.items():
                z.writestr(name, data)
        self.check_source(path)
        self.check_source(self.source)

    def test_select_one_series_and_reject_replaced_archive(self):
        uid = generate_uid()
        other = {f"other/{i}": slice_bytes(uid, z) for i, z in enumerate([7, 5, 6, 4])}
        path = self.root / "study.rar"
        path.write_bytes(rar5({**other, **self.files}))
        first, second = dicom_io.scan(path, progress)
        self.assertEqual(first[0]["shape"][2], 4)
        self.assertEqual(second[0]["shape"][2], 3)
        data = dicom_io.read(path, second, progress)
        np.testing.assert_array_equal(data[:, 0, 0], [-990, -988, -986])
        path.write_bytes(rar5(other))
        with self.assertRaisesRegex(ValueError, "变化"):
            dicom_io.read(path, first, progress)

    def test_folder_ignores_symlinks_and_detects_missing_slice(self):
        (self.source / "loop").symlink_to(self.source)
        (self.source / "duplicate").symlink_to(self.source / "CT/1")
        self.check_source(self.source)
        group, = dicom_io.scan(self.source, progress)
        (self.source / "CT/1").unlink()
        with self.assertRaisesRegex(ValueError, "变化"):
            dicom_io.read(self.source, group, progress)

    def test_invalid_archive_and_limits(self):
        for suffix in (".7z", ".rar", ".zip"):
            path = self.root / ("broken" + suffix)
            path.write_bytes(b"invalid")
            with self.assertRaisesRegex(ValueError, "压缩包"):
                dicom_io.scan(path, progress)
        archive = self.root / "test.rar"
        archive.write_bytes(rar4(self.files))
        for source in (archive, self.source):
            with patch.object(dicom_source, "MAX_ENTRIES", 2):
                with self.assertRaisesRegex(ValueError, "限制"):
                    dicom_io.scan(source, progress)
            with patch.object(dicom_source, "MAX_TOTAL", 100):
                with self.assertRaisesRegex(ValueError, "限制"):
                    dicom_io.scan(source, progress)
