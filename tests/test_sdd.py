"""Cheap checks for stale acceptance criteria, headings and missing test records."""

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class SpecificationChecks(unittest.TestCase):
    def setUp(self):
        self.plan = json.loads((ROOT / ".sdd/tasks.json").read_text())
        self.prd = (ROOT / "docs/PRD.md").read_text()

    def test_acceptance_mapping(self):
        ac = re.findall(r"^- (AC-\d+) (.*)", self.prd, re.MULTILINE)
        self.assertTrue(ac)
        self.assertEqual(len(ac), len(dict(ac)))
        criteria = {f"[{key}] {body}" for key, body in ac}
        features = {f["id"]: f for f in self.plan["features"]}
        self.assertEqual(len(features), len(self.plan["features"]))
        req = set(re.findall(r"^#+ (REQ-\d+) ", self.prd, re.MULTILINE))
        self.assertEqual(
            req, {r for f in features.values() for r in f["source_requirements"]}
        )
        self.assertEqual(
            set(features), {t["source_feature"] for t in self.plan["tasks"]}
        )
        recorded = {c for t in self.plan["tasks"] for c in t["acceptanceCriteria"]}
        self.assertEqual(criteria, recorded)

    def test_task_sections(self):
        for task in self.plan["tasks"]:
            for ref in task["context_files"]:
                source = (ROOT / ref["path"]).read_text()
                headings = [
                    s.strip() for s in re.findall(r"^#+ (.+)$", source, re.MULTILINE)
                ]
                self.assertIn(ref["section"], headings, (task["id"], ref))

    def test_evidence_and_integration_reports(self):
        for task in self.plan["tasks"]:
            if task["status"] != "passed" and task["test_doc_status"] != "written":
                continue
            key = task["id"]
            plan = ROOT / f"docs/tests/{key}.md"
            self.assertTrue(plan.is_file(), key)
            if task["status"] != "passed":
                continue
            docs = [
                plan,
                ROOT / f"docs/tests/{key}-impl.md",
                ROOT / f"docs/acceptance/{task['source_feature']}.md",
            ]
            if task["type"] == "integration":
                docs.append(ROOT / f".sdd/test-reports/test-{key}.md")
            for doc in docs:
                self.assertTrue(doc.is_file(), doc)
                body = doc.read_text()
                self.assertTrue(body.strip(), doc)
                if doc.parent.name != "test-reports":
                    for criterion in task["acceptanceCriteria"]:
                        self.assertIn(criterion.split("]")[0][1:], body, doc)
                for href in re.findall(r"\]\(([^)]+)\)", body):
                    if ":" not in href and not href.startswith("#"):
                        local = href.split("#")[0]
                        self.assertTrue((doc.parent / local).exists(), (doc, href))
