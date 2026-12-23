import io
import json
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
from threading import Event

import engine
import zipfile

import numpy as np

from engine import package, segment, refine


class TestLesion(unittest.TestCase):
    def setUp(self):
        self.spacing = [.6, .8, 1.5]
        self.seed = dict(id=1, xyz=[32, 25, 12], radius=12, grow=0)
        z, y, x = np.ogrid[-12:13, -25:26, -32:33]
        self.volume = np.where(
            (x*.6)**2 + (y*.8)**2 + (z*1.5)**2 <= 25, -100, -850
        ).astype('int16')
        self.volume[12, 25, 49:52] = -100

    def test_mask_and_roundtrip(self):
        target = segment(self.volume, self.spacing, self.seed)
        mask = np.zeros_like(self.volume, dtype=bool)
        for k, y, start, end in target['runs']:
            mask[k, y, start:end+1] = True
        self.assertTrue(mask[11:14, 25, 32].all())
        self.assertFalse(mask[12, 25, 50])
        self.assertFalse(target['clipped'])
        extent = np.ptp(np.argwhere(mask), axis=0)*self.spacing[::-1]
        np.testing.assert_allclose(extent, 10, atol=2)
        meta = dict(shape=list(self.volume.shape[::-1]), spacing=self.spacing, origin=[0]*3)
        data = package(meta, self.volume, [target], b'')
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            saved = json.loads(z.read('manifest.json'))['targets'][0]
            self.assertEqual(saved['runs'], target['runs'])

    def test_adjacent_vessels(self):
        target = segment(self.volume, self.spacing, self.seed)
        labels = np.zeros(self.volume.shape, np.uint8)
        for label in (3, 4):
            labels[12, 25, 37:52] = label
            result = refine(target, labels)
            self.assertEqual(result["review"], "corrected")
            self.assertEqual(result["originalRuns"], target["runs"])
            self.assertGreater(result["removedPct"], 0)
            self.assertFalse(any(labels[z,y,a:b+1].any() for z,y,a,b in result["runs"]))
            self.assertTrue(any(z==12 and y==25 and a<=32<=b for z,y,a,b in result["runs"]))
        labels[12, 25, 37:52] = 1
        self.assertEqual(refine(target, labels)["review"], "clear")

    def test_uncertain_overlap_preserves_mask(self):
        target = segment(self.volume, self.spacing, self.seed)
        labels = np.zeros(self.volume.shape, np.uint8)
        for index, state in [(33, "internal"), (32, "seed")]:
            labels[12, 25, index] = 3
            result = refine(target, labels)
            self.assertEqual(result["review"], state)
            self.assertEqual(result["runs"], target["runs"])
        labels.fill(4)
        labels[12, 25, 32] = 0
        result = refine(target, labels)
        self.assertEqual(result["review"], "large")
        self.assertEqual(result["runs"], target["runs"])

    def test_build_then_mark_and_save(self):
        meta = dict(shape=list(self.volume.shape[::-1]), spacing=self.spacing, origin=[0]*3)
        labels = np.zeros(self.volume.shape, np.uint8)
        labels[12, 25, 37:52] = 3
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"test.lung3d"
            events = []
            def requests():
                yield json.dumps(dict(op="open", path="ct.zip"))
                yield json.dumps(dict(op="select", index=0))
                yield json.dumps(dict(op="build"))
                yield json.dumps(dict(op="segment", seed=self.seed))
                point = events[-1]["lesion"]
                point["name"] = "右上叶结节"
                self.assertEqual(point["review"], "corrected")
                yield json.dumps(dict(op="save", path=str(path), points=[point]))
                yield json.dumps(dict(op="open", path=str(path)))

            with (patch.object(engine, "scan", return_value=[(meta, [])]),
                  patch.object(engine, "read", return_value=self.volume),
                  patch.object(engine, "predict_lobes", return_value=labels),
                  patch("regions.regions", return_value=b"anatomy"),
                  patch("tubes.lobar_meshes", return_value=b"branches"),
                  patch.object(engine, "predict", return_value=labels) as predict,
                  patch.object(engine, "geometry", return_value=b"surface"),
                  patch("tubes.schematic", return_value=b"mesh"),
                  patch.object(engine, "send", side_effect=lambda **e: events.append(e)),
                  patch("sys.stdin", requests()), patch("sys.stdout")):
                engine.run()
            predict.assert_called_once()
            original = next(e["lesion"] for e in events if "lesion" in e)
            restored = events[-1]["meta"]["targets"][0]
            self.assertEqual(restored["name"], "右上叶结节")
            for key in ("runs", "originalRuns", "review", "removedPct"):
                self.assertEqual(restored[key], original[key])
            self.assertEqual(events[-1]["model"], engine.encode(b"mesh"))
            self.assertEqual(events[-1]["lobar"], engine.encode(b"branches"))
            self.assertEqual(events[-1]["regions"], engine.encode(b"anatomy"))
            self.assertEqual(events[-1]["original"], engine.encode(b"surface"))

    def test_slice_requests_during_inference(self):
        entered, release = Event(), Event()
        events = []

        def predict(volume, spacing):
            entered.set()
            if not release.wait(5):
                raise TimeoutError("slice response blocked")
            return np.zeros(volume.shape, np.uint8)

        def requests():
            yield json.dumps(dict(op="open", path="ct.zip"))
            yield json.dumps(dict(op="select", index=0))
            yield json.dumps(dict(op="build"))
            try:
                self.assertTrue(entered.wait(2))
                for seq, z, window in [(1,12,[1500,-600]), (2,0,[1500,-600]), (3,12,[350,45])]:
                    yield json.dumps(dict(op="slice", z=z, seq=seq, window=window))
                    self.assertEqual(events[-1]["seq"], seq)
                    self.assertEqual(events[-1]["image"], engine.encode(engine.jpeg(
                        self.volume[z], *window, quality=97)))
                self.assertFalse(any("model" in e or "buildError" in e for e in events))
            finally:
                release.set()
            yield json.dumps(dict(op="segment", seed=self.seed))

        meta = dict(spacing=self.spacing)
        with (patch.object(engine, "scan", return_value=[(meta, [])]),
              patch.object(engine, "read", return_value=self.volume),
              patch.object(engine, "predict_lobes", return_value=None),
              patch.object(engine, "predict", side_effect=predict),
              patch.object(engine, "geometry", return_value=b"surface"),
              patch("tubes.schematic", return_value=b"mesh"),
              patch.object(engine, "send", side_effect=lambda **e: events.append(e)),
              patch("sys.stdin", requests()), patch("sys.stdout")):
            engine.run()
        self.assertEqual(events[-2]["model"], engine.encode(b"mesh"))
        self.assertIn("lesion", events[-1])

    def test_background_and_limit(self):
        with self.assertRaises(ValueError):
            segment(np.full_like(self.volume, -850), self.spacing, self.seed)
        target = segment(self.volume, self.spacing, dict(self.seed, radius=3))
        self.assertTrue(target['clipped'])


if __name__ == '__main__':
    unittest.main()
