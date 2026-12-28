import io
import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from pydicom.dataset import FileDataset, FileMetaDataset
from pydicom.uid import (
    CTImageStorage,
    ExplicitVRLittleEndian,
    PositronEmissionTomographyImageStorage,
    SecondaryCaptureImageStorage,
)

from .rsvs import RSVS

ROOT = "2.25.3328855001750138280034471"
SAMPLE = [
    (101, "Scout", 2, 0.38),
    (201, "1.0 x 1.0_lung", 343, 90.67),
    (202, "5.0 x 5.0_med", 68, 12.59),
    (203, "5.0 x 5.0_lung", 68, 16.39),
    (204, "2.0 x 2.0 MPR-Cor_lung", 186, 77.87),
    (10001, "Dose Report", 1, 0.04),
]


def dicom(study, series, sop, cls, modality):
    meta = FileMetaDataset()
    meta.TransferSyntaxUID = ExplicitVRLittleEndian
    ds = FileDataset(None, {}, file_meta=meta, preamble=bytes(128))
    ds.StudyInstanceUID, ds.SeriesInstanceUID = study, series
    ds.SOPInstanceUID, ds.SOPClassUID = sop, cls
    ds.Modality, ds.PatientID = modality, "SYNTHETIC"
    ds.SeriesNumber, ds.InstanceNumber = int(series.split(".")[-1]), int(sop.split(".")[-1])
    ds.Rows = ds.Columns = 16
    ds.BitsAllocated = ds.BitsStored = 16
    ds.HighBit, ds.SamplesPerPixel, ds.PixelRepresentation = 15, 1, 0
    ds.PhotometricInterpretation = "MONOCHROME2"
    ds.PixelData = int(ds.InstanceNumber).to_bytes(2, "little") * 256
    buf = io.BytesIO()
    ds.save_as(buf, enforce_file_format=True)
    return buf.getvalue()


class Demo(RSVS):
    def __init__(self):
        self.cfg = json.loads(Path(__file__).with_name("rsvs.example.json").read_text())
        self.cfg["login"] = None
        self.base = self.cfg["base"]
        self.objects = {}

    def fetch(self, url, body=None, image=False):
        p = urlsplit(url)
        args = parse_qs(body.decode() if body else p.query)
        if image:
            return dicom(*self.objects[p.path])
        if p.path == "/Home/GetWorkListView":
            html = "<table>"
            if args["StartTime"][0] <= "2026-01-01" <= args["EndTime"][0] and args[
                "CurrentPageIndex"
            ] == ["1"]:
                for typ in args["StudiesModalities"][0].split(","):
                    html += f"<tr><td>TEST001</td><td>2026-01-01</td><td>{typ}</td><td>{1 if typ == 'CT' else 2}</td></tr>"
            return (html + "</table>").encode()
        if p.path == "/Report/Report/":
            study = ROOT + "." + args["Checkparams"][0]
            return f'<input id="hidAccessionNumber" value="TEST001"><input id="hidCurrentStudiesInstUID" value="{study}">'.encode()
        study = args["StudyUID"][0]
        pet = study.endswith(".2")
        typ = "PT" if pet else "CT"
        js = ["<script>v.EmptyImageList();"]
        for n, desc, count, mib in [(301, "PET", 4, 0.1)] if pet else SAMPLE:
            series = f"{study}.{n}"
            js.append(f"v.SetSeriesInfo('{series}',{n},'{desc}','{typ}');")
            for i in range(1, count + 1):
                sop = f"{series}.{i}"
                cls = (
                    PositronEmissionTomographyImageStorage
                    if pet
                    else (SecondaryCaptureImageStorage if n == 101 else CTImageStorage)
                )
                self.objects["/" + sop] = study, series, sop, cls, typ
                js.append(
                    f"v.AddImageEx('{cls}','{sop}',{i},'/{sop}',{round(mib * 1048576 / count)});"
                )
        return ("\n".join(js) + "v.StartStudy();</script>").encode()
