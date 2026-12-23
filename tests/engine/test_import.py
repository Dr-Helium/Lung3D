"""DICOM import regression tests with synthetic data only."""
import io
import unittest
import zipfile
from unittest.mock import patch

import numpy as np
from pydicom.dataset import FileDataset, FileMetaDataset
from pydicom.uid import CTImageStorage, ExplicitVRLittleEndian, generate_uid

import engine
import dicom_io


class ImportGridTests(unittest.TestCase):
    def test_large_grid_preserves_first_and_last_pixel_centres(self):
        raw = dict(shape=[1024, 1024, 336], spacing=[.34, .39, 1.2], origin=[-160, -170, 40])
        grid = engine.import_grid(raw)
        self.assertEqual(grid["sourceShape"], raw["shape"])
        self.assertEqual(grid["shape"], [512, 512, 336])
        for ijk in [[0, 0, 0], [127, 318, 93], [511, 511, 335]]:
            source = np.array(ijk) * [2, 2, 1] + [.5, .5, 0]
            np.testing.assert_allclose(
                np.array(grid["origin"]) + np.array(grid["spacing"]) * ijk,
                np.array(raw["origin"]) + np.array(raw["spacing"]) * source,
            )

    def test_small_series_unchanged(self):
        for size, count in [(512, 336), (1024, 100)]:
            raw = dict(shape=[size, size, count], spacing=[.4, .4, 1], origin=[0, 0, 0])
            self.assertEqual(engine.import_grid(raw), raw)

    def test_pool_before_windowing_preserves_slice_order(self):
        archive = io.BytesIO()
        series = generate_uid()
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
            for k in [2, 0, 1]:
                fm = FileMetaDataset()
                fm.TransferSyntaxUID = ExplicitVRLittleEndian
                fm.MediaStorageSOPClassUID = CTImageStorage
                fm.MediaStorageSOPInstanceUID = generate_uid()
                s = FileDataset("", {}, file_meta=fm, preamble=bytes(128))
                s.SeriesInstanceUID = series
                s.Modality = "CT"
                s.Rows = s.Columns = 1024
                s.ImageOrientationPatient = [1, 0, 0, 0, 1, 0]
                s.ImagePositionPatient = [0, 0, k]
                s.PixelSpacing = [.4, .3]
                s.SamplesPerPixel = 1
                s.PhotometricInterpretation = "MONOCHROME2"
                s.BitsAllocated = s.BitsStored = 16
                s.HighBit = 15
                s.PixelRepresentation = 1
                s.RescaleSlope = 2
                s.RescaleIntercept = -1000
                block = np.array([[0, 100], [500, 2000]], dtype="<i2") + k
                s.PixelData = np.tile(block, (512, 512)).tobytes()
                buf = io.BytesIO()
                s.save_as(buf, enforce_file_format=True)
                z.writestr(f"{k}.dcm", buf.getvalue())
        with patch.object(dicom_io, "MAX_VOXELS", 1000000), patch.object(engine, "progress"):
            group, = engine.scan(archive)
            data = engine.read(archive, group)
        self.assertEqual(data.shape, (3, 512, 512))
        for k, img in enumerate(data):
            self.assertTrue(np.all(img == 300 + 2*k))


if __name__ == "__main__":
    unittest.main()
