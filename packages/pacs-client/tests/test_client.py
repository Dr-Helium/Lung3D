import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from pacs_client import CheckError, DownloadCancelled, PACSClient, select
from pacs_client.cli import main


class ClientTest(unittest.TestCase):
    def test_library_is_noninteractive_and_private(self):
        output = io.StringIO()
        with (
            redirect_stdout(output),
            patch("builtins.input", side_effect=AssertionError),
            PACSClient() as client,
        ):
            (study,) = client.search("TEST001")
            series = client.list_series(study)
            self.assertNotIn("TEST001", repr(study))
            self.assertNotIn(series[0].uid, repr(series[0]))
            self.assertEqual(sum(s.count for s in series), 668)
            self.assertEqual(select(series, "201,201")[0].count, 343)
            self.assertEqual(len(select(series, "101,201")), 2)
            self.assertEqual(select(series, series[1].uid), [series[1]])
            self.assertEqual(client.search("TEST001", page=2), [])
        self.assertEqual(output.getvalue(), "")
        with self.assertRaises(CheckError):
            client.search("TEST001")
        with PACSClient() as other:
            with self.assertRaises(CheckError):
                other.list_series(study)
            with self.assertRaises(CheckError):
                other.download(series, ".")

    def test_progress_cancel_and_resume(self):
        with TemporaryDirectory() as root, PACSClient() as client:
            (study,) = client.search("TEST001")
            groups = client.list_series(study)
            events = []
            with self.assertRaises(DownloadCancelled):
                client.download(
                    groups, root, progress=events.append, cancelled=lambda: len(events) == 1
                )
            self.assertEqual(events[0].total, 668)
            self.assertEqual(client.download(groups, root, probe=True).reused, 1)
            result = client.download(groups[0], root)
            self.assertEqual((result.total, result.downloaded, result.reused), (2, 1, 1))
            self.assertEqual(len(list(Path(root).rglob("*.dcm"))), 2)

    def test_config_defaults_and_validation(self):
        with TemporaryDirectory() as root:
            path = Path(root) / "site.json"
            cfg = {
                "base": "https://example.invalid",
                "objects": [],
                "public_key_sha256": "0" * 64,
                "modalities": "CT,PET",
                "lookback_days": 2,
            }
            path.write_text(json.dumps(cfg))
            with PACSClient(path) as client:
                with self.assertRaises(CheckError):
                    client.search("TEST001")
                with (
                    patch.object(client._provider, "login"),
                    patch.object(client._provider, "search", return_value=[]) as search,
                ):
                    client.login("test", "synthetic")
                    client.search("TEST001", end="2026-01-01")
                    self.assertEqual(search.call_args.args[0]["start"], "2025-12-31")
                    self.assertEqual(search.call_args.args[0]["types"], "CT,PET")
            for k, v in (
                ("timeout_seconds", 0),
                ("download_retries", -1),
                ("lookback_days", True),
                ("max_page_mib", "16"),
            ):
                path.write_text(json.dumps({**cfg, k: v}))
                with self.assertRaises(CheckError):
                    PACSClient(path)

    def test_cli_probe(self):
        with TemporaryDirectory() as root, redirect_stdout(io.StringIO()):
            self.assertEqual(main(["--types", "PET", "--probe", "--yes", "--out", root]), 0)
            self.assertEqual(len(list(Path(root).rglob("*.dcm"))), 1)
            self.assertEqual(main(["--search-only", "--page", "2"]), 2)

    def test_config_credentials(self):
        cfg = {"base": "https://example.invalid", "objects": [], "public_key_sha256": "0" * 64}
        with TemporaryDirectory() as root, redirect_stdout(io.StringIO()) as output:
            path = Path(root) / "site.local.json"
            for user, password in [
                ("", ""),
                ("synthetic", ""),
                ("", "fake-secret"),
                ("synthetic", "fake-secret"),
            ]:
                path.write_text(json.dumps({**cfg, "username": user, "password": password}))
                with (
                    patch("builtins.input", return_value="prompted") as prompt,
                    patch("getpass.getpass", return_value="typed") as hidden,
                    patch("pacs_client.hospital.Hospital.login") as login,
                    patch("pacs_client.hospital.Hospital.search", return_value=[]),
                ):
                    code = main(
                        [
                            "--config",
                            str(path),
                            "--log-dir",
                            root,
                            "--acc",
                            "TEST001",
                            "--search-only",
                        ]
                    )
                    self.assertEqual(code, 2)
                    self.assertEqual(prompt.called, not user)
                    self.assertEqual(hidden.called, not password)
                    login.assert_called_once_with(user or "prompted", password or "typed")
            with PACSClient(path) as client, patch.object(client._provider, "login") as login:
                client.login("override", "override-password")
                login.assert_called_once_with("override", "override-password")
            for text in [output.getvalue(), *(f.read_text() for f in Path(root).glob("*.log"))]:
                self.assertNotIn("fake-secret", text)
                self.assertNotIn("synthetic", text)
