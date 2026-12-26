"""Cross-check the exported archive against the CLI using a real, temporary workspace."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from app import create_app

if __package__:
    from .test_api import demo_login
else:
    from test_api import demo_login


class ArchiveAcceptance(unittest.TestCase):
    def test_t004_ac303_download_then_replay_preserves_numbers(self):
        root = Path(__file__).resolve().parents[1]
        folder = self.enterContext(tempfile.TemporaryDirectory())
        config = dict(TESTING=True, DEMO=True, DATABASE=str(Path(folder) / "lab.db"))
        client = create_app(config).test_client()
        demo_login(client, config["DATABASE"])
        headers = {"X-CSRF-Token": client.get("/api/state").json["csrf"]}
        bundle = client.get("/api/lab/example").json["result"]["bundle"]
        # Both are legal JSON numbers. Running them through JS can change the
        # dataset fingerprint and a real order ID even if no user edits the file.
        for part in bundle.values():
            case = next(case for case in part["cases"] if case["id"] == "P-05")
            case["input"].update(ratio=1.0, order_id=9007199254740993)
        first = client.post("/api/lab/run", json=bundle, headers=headers)
        self.assertEqual(first.status_code, 200)
        archive = first.json["result"]
        client = create_app(config).test_client()
        demo_login(client, config["DATABASE"])
        path = "/api/lab/" + archive["id"] + "?download="
        for kind, expected in (("bundle", bundle), ("report", archive)):
            with self.subTest(download=kind):
                response = client.get(path + kind)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.mimetype, "application/json")
                self.assertEqual(response.json, expected)
                self.assertTrue(
                    response.headers["Content-Disposition"].startswith("attachment")
                )
        payload = client.get(path + "bundle").data
        cli = subprocess.run(
            [sys.executable, "-B", "-I", "-S", str(root / "regress.py"), "-"],
            input=payload,
            capture_output=True,
            timeout=15,
        )
        self.assertEqual(cli.returncode, 1, cli.stderr)  # seeded critical regression
        replay = json.loads(cli.stdout)
        self.assertEqual(replay["cases"], archive["report"]["cases"])
        self.assertEqual(replay["dataset_hash"], archive["dataset_hash"])
        headers = {"X-CSRF-Token": client.get("/api/state").json["csrf"]}
        second = client.post(
            "/api/lab/run",
            data=payload,
            content_type="application/json",
            headers=headers,
        )
        self.assertEqual(second.status_code, 200)
        self.assertNotEqual(second.json["result"]["id"], archive["id"])
        self.assertEqual(second.json["result"]["report"], archive["report"])
        self.assertEqual(client.get(path + "report").json, archive)
