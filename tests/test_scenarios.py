"""REQ-002/003/004: local execution, evidence independence and offline replay."""

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import scenarios
from app.regression import run

CLI = Path(__file__).resolve().parents[1] / "regress.py"


def index(data):
    return {case["id"]: case for case in data["cases"]}


class ScenarioTests(unittest.TestCase):
    def test_demo_keeps_the_same_total_but_blocks_the_date_regression(self):
        bundle = scenarios.demo_bundle()
        self.assertEqual(bundle, scenarios.demo_bundle())
        report = run(**bundle)
        cases = index(report)
        for side, text in scenarios.demo_prompt_texts().items():
            self.assertEqual(
                bundle[side]["prompt_hash"], hashlib.sha256(text.encode()).hexdigest()
            )
            self.assertEqual(
                sum(case[side]["status"] == "pass" for case in cases.values()), 6
            )
        self.assertEqual(cases["T-01"]["change"], "fixed")
        self.assertEqual(cases["T-01"]["candidate"]["final"]["fee_fen"], 12800)
        self.assertEqual(cases["P-01"]["change"], "regressed")
        self.assertEqual(cases["P-01"]["baseline"]["final"]["date"], "2026-05-03")
        self.assertEqual(cases["P-01"]["candidate"]["final"]["date"], "2026-05-05")
        self.assertEqual(report["summary"]["protect"]["passed"], 5)
        self.assertTrue(report["summary"]["blocked"])

    def test_three_skills_boundary_routes_and_negative_short_circuit(self):
        actual = index(scenarios.demo_bundle()["candidate"])
        self.assertEqual(len(actual["P-02"]["steps"]), 1)
        self.assertEqual(actual["P-02"]["final"], 1234)
        negative = actual["P-03"]
        self.assertEqual(negative["final"], {"fen": -1, "status": "退回"})
        self.assertEqual(
            [s["kind"] for s in negative["steps"]], ["agent", "skill", "skill", "skill"]
        )
        for key, row in (("P-04", "small"), ("P-05", "standard"), ("P-06", "standard")):
            steps = actual[key]["steps"]
            for i in (1, 2, 3):
                self.assertEqual(steps[i]["kind"], "skill")
                self.assertEqual(steps[i]["parent"], steps[i - 1]["id"])
            self.assertEqual(steps[5]["row"], row)
            self.assertEqual(steps[5]["table"], scenarios.TABLE)
            if row == "standard":
                self.assertEqual(
                    [s["kind"] for s in steps[6:]], ["handoff", "agent", "tool"]
                )
                self.assertEqual(steps[6]["input"]["fen"], actual[key]["final"]["fen"])
            else:
                self.assertEqual(steps[-1]["name"], "免审登记")

    def test_fixed_observer_reads_rules_csv_and_prompts_but_never_expected_answers(
        self,
    ):
        original = scenarios.demo_bundle()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "evals"
            shutil.copytree(scenarios.ROOT, root)
            with patch.object(scenarios, "ROOT", root):
                dataset = original["dataset"]
                sample = index(dataset)["P-02"]
                sample["final"] = 777
                sample["steps"][0]["output"] = 777
                (root / "dataset.json").write_text(
                    json.dumps(dataset), encoding="utf-8"
                )
                self.assertEqual(
                    scenarios.demo_bundle()["candidate"], original["candidate"]
                )

                skill = root / "skills/validate/SKILL.md"
                text = skill.read_text(encoding="utf-8").replace(
                    "minimum_fen: 0", "minimum_fen: 100000"
                )
                skill.write_text(text, encoding="utf-8")
                table = root / scenarios.TABLE
                text = table.read_text(encoding="utf-8").replace(
                    "standard,", "changed,"
                )
                table.write_text(text, encoding="utf-8")
                shutil.copyfile(root / "prompts/v1.txt", root / "prompts/v2.txt")
                modified = scenarios.demo_bundle()
                observed = index(modified["candidate"])
                self.assertNotEqual(
                    modified["candidate"]["config"], original["candidate"]["config"]
                )
                self.assertEqual(observed["P-04"]["final"]["status"], "退回")
                self.assertEqual(observed["P-05"]["steps"][5]["row"], "changed")
                self.assertIsNone(observed["T-01"]["final"]["fee_fen"])

    def test_right_answer_cannot_hide_wrong_row_or_missing_evidence(self):
        bundle = scenarios.demo_bundle()
        observed = index(bundle["candidate"])
        observed["P-05"]["steps"][5]["row"] = "small"
        del observed["P-06"]["steps"]
        cases = index(run(**bundle))
        self.assertEqual(cases["P-05"]["candidate"]["final"], cases["P-05"]["final"])
        self.assertEqual(cases["P-05"]["candidate"]["status"], "fail")
        self.assertEqual(cases["P-06"]["change"], "insufficient")


class OfflineTests(unittest.TestCase):
    def cli(self, *args, data=None):
        return subprocess.run(
            [sys.executable, "-I", "-S", "-B", str(CLI), *args],
            check=False,
            input=data,
            capture_output=True,
            encoding="utf-8",
            timeout=15,
        )

    def test_export_replay_and_preserve_source(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bundle.json"
            result = self.cli("--export-demo", path)
            self.assertEqual(result.returncode, 0, result.stderr)
            saved = path.read_bytes()
            self.assertEqual(json.loads(saved), scenarios.demo_bundle())
            file_run = self.cli(path)
            demo = self.cli("--demo")
            for proc in (file_run, demo):
                self.assertEqual(proc.returncode, 1, proc.stderr)
                self.assertTrue(json.loads(proc.stdout)["summary"]["blocked"])
            self.assertEqual(
                json.loads(file_run.stdout)["cases"], json.loads(demo.stdout)["cases"]
            )
            self.assertEqual(self.cli(path, "-o", path).returncode, 2)
            self.assertEqual(path.read_bytes(), saved)

    def test_non_demo_input_passes_and_invalid_bytes_fail(self):
        bundle = scenarios.demo_bundle()
        for side in bundle.values():
            side["cases"] = [index(side)["P-02"]]
        proc = self.cli("-", data=json.dumps(bundle))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["summary"]["total"], 1)
        bundle["dataset"]["schema"] = 999
        for text in (json.dumps(bundle), "[]", '{"k":1,"k":2}', "{"):
            with self.subTest(text=text[:20]):
                result = self.cli("-", data=text)
                self.assertEqual(result.returncode, 2)
                self.assertIn("error", json.loads(result.stderr))
                self.assertFalse(result.stdout)


if __name__ == "__main__":
    unittest.main()
