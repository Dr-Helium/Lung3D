import json
import tempfile
import threading
import unittest
from contextlib import ExitStack
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from pacs_client import PACSClient
from pacs_client import diagnostics as diag
from pacs_client import hospital as h
from pacs_client.demo import dicom

Q = {"acc": "TEST999", "types": "CT,PET", "start": "2026-01-01", "end": "2026-01-02", "page": 1}
ROW = ["42|11|TEST999|77|88", "", "", "", "", "CT", "TEST999", "2026-01-02", "12:00"] + [""] * 18
WORK = (
    '<input id="hidResultTotal" value="1"><tr>'
    + "".join("<td>" + v + "</td>" for v in ROW)
    + "</tr>"
)
REPORT = "".join(
    f'<input id="hid{k}" value="{v}">'
    for k, v in {
        "AccessionNumber": "TEST999",
        "CurrentPatientsID": "88",
        "CurrentStudiesIndex": "42",
        "CurrentResultIndex": "11",
        "CurrentStudiesInstUID": "1.2.3",
        "StudiesBodiesAlias": "中文",
    }.items()
)
MANIFEST = """<script>v.EmptyImageList();
v.SetSeriesInfo('','','1.2.3','','1.2.4','','','','','','','CT',201,'TEST');
v.AddImageEx('1.2.840.10008.5.1.4.1.1.2','1.2.5',1,'/image?Signature=TESTSECRET',512);
v.StartStudy();</script>"""


class HospitalTests(unittest.TestCase):
    def test_mapping(self):
        self.assertIn(b"StudiesModalities=CT%252CPET&", h.work_form(Q))
        row = h.work_rows(WORK.encode(), Q)[0]
        self.assertEqual(parse_qs(urlsplit(h.report_path(row)).query)["PatientsID"], ["88"])
        study, path = h.manifest_path(REPORT.encode("gbk"), row)
        self.assertIn("BodiesAlias=%u4E2D%u6587", path)
        self.assertEqual(study, "1.2.3")
        with self.assertRaises(ValueError):
            h.manifest_path(REPORT.replace("TEST999", "DIFFERENT").encode(), row)

    def test_diagnostics(self):
        with self.assertLogs("pacs_client", level="INFO") as capture:
            diag.failure(RuntimeError("Signature=TESTSECRET"))
        self.assertNotIn("TESTSECRET", str(capture.output))

    def test_native(self):
        import base64
        import hashlib

        from Crypto.Cipher import PKCS1_v1_5
        from Crypto.PublicKey import RSA

        key = RSA.generate(1024)
        der = key.public_key().export_key(format="DER")
        pin = hashlib.sha256(der).hexdigest()
        page = (
            b'<input id="textUserPassword"><script>encrypt.setPublicKey("'
            + base64.b64encode(der)
            + b'");"/Home/UserLogin"</script>'
        )
        with self.assertRaises(ValueError):
            h.public_key(page, "mismatch")
        with self.assertRaises(ValueError):
            h.public_key(page + b'<input id="txtVCode">', pin)

        class Handler(BaseHTTPRequestHandler):
            count = 0

            def log_message(self, *a):
                pass

            def reply(self, data, cookie="", mime="text/html"):
                self.send_response(200)
                if cookie:
                    self.send_header("Set-Cookie", cookie + "; Path=/; HttpOnly")
                self.send_header("Content-Type", mime)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                if self.path == "/Home/GetWorkListView":
                    if body != h.work_form(Q):
                        return self.send_error(400)
                    return self.do_GET()
                if self.headers.get("Cookie") != "session=fresh":
                    return self.send_error(401)
                if self.path == "/Home/GetDoctorInfo":
                    return self.reply(b"{}")
                if self.path != "/Home/UserLogin":
                    return self.send_error(404)
                Handler.count += 1
                d = parse_qs(body)
                cipher = base64.b64decode(d[b"LoginPassword"][0])
                raw = PKCS1_v1_5.new(key).decrypt(cipher, b"")
                if d[b"LoginUserCode"] == [b"SYNTHETIC_USER"] and raw == "测试!abc123".encode():
                    return self.reply('{"success":true,"msg":"成功"}'.encode("gbk"), "session=ok")
                self.reply(b'{"success":false}')

            def do_GET(self):
                path = urlsplit(self.path).path
                if path == "/":
                    return self.reply(page, "session=fresh")
                if self.headers.get("Cookie") != "session=ok":
                    return self.send_error(401)
                if path == "/image":
                    return self.reply(
                        dicom("1.2.3", "1.2.4", "1.2.5", "1.2.840.10008.5.1.4.1.1.2", "CT"),
                        mime="application/dicom",
                    )
                self.reply(
                    {
                        "/Home/MainFrame": "txtAccessionNumber WorkList.js",
                        "/Home/GetWorkListView": WORK,
                        "/Report/Report/": REPORT,
                        "/Report/LoadImages/": MANIFEST,
                    }[path].encode("gbk")
                )

        with ExitStack() as stack, self.assertLogs("pacs_client", level="INFO") as logs:
            server = stack.enter_context(HTTPServer(("127.0.0.1", 0), Handler))
            threading.Thread(target=server.serve_forever, daemon=True).start()
            stack.callback(server.shutdown)
            cfg = {
                "base": f"http://127.0.0.1:{server.server_port}",
                "objects": [],
                "public_key_sha256": pin,
            }
            root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
            cfg["request_interval_seconds"] = 0
            path = root / "site.local.json"
            path.write_text(json.dumps(cfg))
            with self.assertRaises(ValueError):
                PACSClient(path)
            with PACSClient(path, allow_http=True) as client, self.assertRaises(ValueError):
                client.login("SYNTHETIC_USER", "wrong")
            self.assertEqual(Handler.count, 1)
            cfg["public_key"] = base64.b64encode(der).decode("ascii")
            path.write_text(json.dumps({**cfg, "public_key_sha256": "0" * 64}))
            with self.assertRaisesRegex(ValueError, "本地公钥与指纹不一致"):
                PACSClient(path, allow_http=True)
            path.write_text(json.dumps(cfg))
            with self.assertRaisesRegex(ValueError, "登录公钥已变化"):
                h.public_key(page, pin, b"other")
            with PACSClient(path, allow_http=True) as client:
                client.login("SYNTHETIC_USER", "测试!abc123")
                (study,) = client.search(
                    Q["acc"], start=Q["start"], end=Q["end"], modalities=Q["types"]
                )
                groups = client.list_series(study)
                self.assertEqual(client.download(groups, root).downloaded, 1)
        for marker in (
            "TESTSECRET",
            "TEST999",
            "1.2.840.10008",
            "session=ok",
            "SYNTHETIC_USER",
            "测试!abc123",
        ):
            self.assertNotIn(marker, str(logs.output))
