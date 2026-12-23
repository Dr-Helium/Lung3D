import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import engine


class ArchiveEditTest(unittest.TestCase):
    def test_reopened_archive_is_read_only(self):
        meta = dict(version=1, shape=[8, 8, 1], spacing=[1, 1, 1], origin=[0]*3,
                    network="legacy", extra={"unknown": 42}, targets=[
                        dict(id=1, xyz=[2, 3, 0]),
                        dict(id=5, xyz=[4, 4, 0], name="旧名称", runs=[[0, 4, 3, 5]],
                             originalRuns=[[0, 4, 2, 6]], review="corrected", custom=7)])
        files = {name: name.encode() for name in ("model.glb", "regions.glb", "surface.glb",
                                                 "lobar.glb", "ct/0.jpg", "future.bin")}
        with tempfile.TemporaryDirectory() as folder:
            src, dst = [Path(folder)/name for name in ("原始.lung3d", "副本.lung3d")]
            with zipfile.ZipFile(src, "w") as z:
                z.writestr("manifest.json", json.dumps(meta))
                for key, value in files.items():
                    z.writestr(key, value)
            before = src.read_bytes()
            events = []
            commands = [dict(op="open", path=str(src)),
                        dict(op="save", path=str(dst), targets=[], points=[])]
            stream = io.StringIO("".join(json.dumps(c)+"\n" for c in commands))
            with patch("sys.stdin", stream), patch("sys.stdout"), patch.object(
                    engine, "send", side_effect=lambda **e: events.append(e)):
                engine.run()
            self.assertIn("仅供查看", events[-1]["error"])
            self.assertEqual(src.read_bytes(), before)
            self.assertFalse(dst.exists())
