import io
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs

from pacs_client.cli import main
from pacs_client.demo import Demo
from pacs_client.download import save, verify
from pacs_client.rsvs import RSVS, Page, calls, parse_manifest, uid

QUERY = {"acc": "TEST001", "start": "2026-01-01", "end": "2026-01-01", "types": "CT", "page": 1}


class Tests(unittest.TestCase):
    def setUp(self):
        self.d = Demo()
        self.study, self.groups = self.d.series(self.d.search(QUERY)[0])
        self.series = self.groups[0]["uid"]
        self.item = self.groups[0]["items"][0]

    def test_search(self):
        self.assertFalse(self.d.search(dict(QUERY, page=2)))
        self.assertFalse(self.d.search(dict(QUERY, acc="MISSING")))
        self.assertEqual(len(self.d.search(dict(QUERY, types="CT,PET"))), 2)
        self.assertEqual(sum(len(s["items"]) for s in self.groups), 668)

    def test_encoding(self):
        self.assertEqual(Page("<tr><td>影像</td></tr>".encode("gb2312")).rows, [["影像"]])
        self.assertEqual(
            next(
                iter(
                    calls(r"""// AddImageEx(1)
        v.AddImageEx('A\'B',,"x,y",null);""")
                )
            )[1],
            ["A'B", "", "x,y", ""],
        )

    def test_malformed(self):
        series = "SetSeriesInfo('1.2',1,'x','CT');"
        img = "AddImageEx('1.4','1.3',1,'/img',5);"
        for bad in (img, series, series + img * 2, series + "AddImageEx(run());"):
            with self.assertRaises(ValueError):
                parse_manifest(("<script>" + bad + "StartStudy();</script>").encode(), self.d.cfg)
        with self.assertRaises(ValueError):
            uid("../a")
        with self.assertRaises(ValueError):
            RSVS(self.d.cfg).fetch("https://unapproved.invalid/")

    def test_integrity(self):
        data = self.d.retrieve(self.item)
        for bad in (b"<html>", data[:-15], self.d.retrieve(self.groups[0]["items"][1])):
            with self.assertRaises(ValueError):
                verify(bad, self.study, self.series, self.item)

    def test_resume(self):
        with tempfile.TemporaryDirectory() as td:
            args = self.d, Path(td), self.study, self.series, self.item
            with (
                patch.object(self.d, "retrieve", return_value=b"bad"),
                self.assertRaises(ValueError),
            ):
                save(*args)
            self.assertFalse(list(Path(td).rglob("*.dcm")))
            self.assertTrue(save(*args))
            self.assertFalse(save(*args))
            next(Path(td).rglob("*.dcm")).write_bytes(b"bad")
            self.assertTrue(save(*args))

    def test_cancel(self):
        with (
            patch("sys.argv", ["pacs.py", "--series", "101"]),
            patch("builtins.input", return_value="n"),
            patch("sys.stdout", io.StringIO()),
        ):
            self.assertEqual(main(), 130)

    def test_http(self):
        demo = self.d

        class Handler(BaseHTTPRequestHandler):
            failures = 0

            def log_message(self, *args):
                pass

            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                if self.path == "/example/login" and parse_qs(body).get(b"password") == [b"test"]:
                    self.send_response(200)
                    self.send_header("Set-Cookie", "session=ok; Path=/")
                    self.end_headers()
                    self.wfile.write(b'{"success":true}')
                else:
                    self.do_GET(body)

            def do_GET(self, body=None):
                if self.headers.get("Cookie") != "session=ok":
                    return self.send_error(401)
                image = self.path in demo.objects
                if image and not Handler.failures:
                    Handler.failures += 1
                    return self.send_error(503)
                data = demo.fetch(self.path, body, image)
                self.send_response(200)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        with HTTPServer(("127.0.0.1", 0), Handler) as server, tempfile.TemporaryDirectory() as td:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                cfg = dict(
                    demo.cfg,
                    base=f"http://127.0.0.1:{server.server_port}",
                    login={
                        "path": "/example/login",
                        "fields": {"password": "{password}"},
                        "success_key": "success",
                        "success_value": True,
                    },
                )
                provider = RSVS(cfg)
                provider.login("test", "test")
                study, groups = provider.series(provider.search(QUERY)[0])
                item = groups[0]["items"][0]
                self.assertTrue(save(provider, Path(td), study, groups[0]["uid"], item))
                self.assertEqual(next(Path(td).rglob("*.dcm")).read_bytes(), demo.retrieve(item))
                self.assertEqual(Handler.failures, 1)
            finally:
                server.shutdown()
                thread.join()


if __name__ == "__main__":
    unittest.main()
