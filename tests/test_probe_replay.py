"""Re-score the archived, synthetic Qwen runs. Does not require Ollama or a GPU."""

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from app import create_app

if __package__:
    from .test_api import account
else:
    from test_api import account

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / ".sdd/test-reports"


class ProbeImport(unittest.TestCase):
    def test_prompt_change_can_fix_routing_and_still_block_release(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        config = dict(
            TESTING=True,
            DEMO=False,
            ENVIRONMENT="test",
            DATABASE=str(Path(tmp) / "trace.sqlite3"),
        )
        c = create_app(config).test_client()

        def post(action, body):
            csrf = c.get("/api/state").json["csrf"]
            r = c.post("/api/" + action, headers={"X-CSRF-Token": csrf}, json=body)
            self.assertEqual(r.status_code, 200, action)
            return r.json.get("result")

        post("auth/setup", account("labtester"))
        saved = []
        for name, passed, blocked, exit_code in [
            ("qwen3-local", 1, False, 1),
            ("qwen3-v3-v4", 2, False, 0),
            ("qwen3-agents", 5, False, 1),
            ("qwen3-agents-v4-v5", 6, True, 1),
            ("qwen3-agents-v4-v6", 7, False, 0),
        ]:
            with self.subTest(bundle=name):
                data = (REPORTS / (name + ".json")).read_bytes()
                bundle = json.loads(data)
                for side in ("baseline", "candidate"):
                    meta = bundle[side]
                    prompt = (
                        ROOT / "evals/prompts" / (meta["prompt_version"] + ".txt")
                    ).read_bytes()
                    self.assertEqual(
                        meta["prompt_hash"], hashlib.sha256(prompt).hexdigest()
                    )
                result = post("lab/run", bundle)
                saved.append((result["id"], bundle))
                report = result["report"]
                self.assertEqual(
                    sum(
                        case["candidate"]["status"] == "pass"
                        for case in report["cases"]
                    ),
                    passed,
                )
                self.assertEqual(report["summary"]["blocked"], blocked)
                if blocked:
                    changes = {case["id"]: case["change"] for case in report["cases"]}
                    self.assertEqual(changes["T-01"], "regressed")
                    self.assertEqual(
                        [changes[k] for k in ("P-05", "P-06")], ["fixed", "fixed"]
                    )
                cli = subprocess.run(
                    [sys.executable, "-B", str(ROOT / "regress.py"), "-"],
                    input=data,
                    capture_output=True,
                    timeout=12,
                )
                self.assertEqual(cli.returncode, exit_code, cli.stderr)
                actual = json.loads(cli.stdout)
                self.assertEqual(actual["cases"], report["cases"])
                self.assertEqual(actual["summary"], report["summary"])
                self.assertEqual(actual["recommendation"], report["recommendation"])
        self.assertEqual(len({k for k, _ in saved}), 5)
        c = create_app(config).test_client()
        post("auth/login", account("labtester"))
        for key, expected in saved:
            self.assertEqual(c.get(f"/api/lab/{key}?download=bundle").json, expected)
