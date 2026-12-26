"""FLOW-001. A correct final answer must not conceal incorrect execution."""
import json
import unittest
from copy import deepcopy
from pathlib import Path

from app.regression import run, validate_dataset


class RegressionTests(unittest.TestCase):
    def setUp(self):
        self.case = {
            "id": "renew",
            "title": "仅补费用",
            "group": "protect",
            "critical": True,
            "input": {"date": "2026-12-21", "amount": 100},
            "steps": [
                {"id": "a", "parent": None, "kind": "agent", "name": "planner"},
                {"id": "b", "parent": "a", "kind": "handoff", "name": "clerk",
                 "input": {"amount": 100}},
                {"id": "c", "parent": "b", "kind": "agent", "name": "clerk"},
                {"id": "d", "parent": "c", "kind": "skill", "name": "bill"},
                {"id": "e", "parent": "d", "kind": "table", "name": "read",
                 "table": "fees.csv", "row": 3, "output": {"band": "large"}},
                {"id": "f", "parent": "d", "kind": "skill", "name": "large"},
                {"id": "g", "parent": "f", "kind": "skill", "name": "write",
                 "output": {"ok": True}},
                {"id": "h", "parent": "f", "kind": "tool", "name": "save"},
            ],
            "forbid": ["send"],
            "preserve": ["date"],
            "final": {"date": "2026-12-21", "fee": 10},
        }
        self.data = {"schema": 1, "id": "fees", "version": "1", "cases": [self.case]}
        self.obs = {
            "id": "renew",
            "input": {"amount": 100, "date": "2026-12-21"},
            "steps": [
                {"id": "1", "parent": None, "kind": "agent", "name": "planner"},
                {"id": "2", "parent": "1", "kind": "handoff", "name": "clerk",
                 "input": {"amount": 100}},
                {"id": "3", "parent": "2", "kind": "agent", "name": "clerk"},
                {"id": "4", "parent": "3", "kind": "skill", "name": "bill"},
                {"id": "5", "parent": "4", "kind": "table", "name": "read",
                 "table": "fees.csv", "row": 3, "output": {"band": "large"}},
                {"id": "6", "parent": "4", "kind": "skill", "name": "large"},
                {"id": "7", "parent": "6", "kind": "skill", "name": "write",
                 "output": {"ok": True}},
                {"id": "8", "parent": "6", "kind": "tool", "name": "save"},
            ],
            "final": {"fee": 10, "date": "2026-12-21"},
        }
        self.new = {"dataset_id": "fees", "dataset_version": "1", "prompt_version": "v2",
                    "prompt_hash": "second", "model": "demo", "config": "fixed", "cases": [self.obs]}
        self.old = dict(deepcopy(self.new), prompt_version="v1", prompt_hash="first")

    def report(self):
        return run(self.data, self.old, self.new)

    def test_replay_with_unrelated_event_ids_and_same_prompt(self):
        self.assertEqual(validate_dataset(self.data), self.data)
        before = deepcopy((self.data, self.old, self.new))
        report = self.report()
        self.assertEqual(self.report(), report)
        self.assertEqual(before, (self.data, self.old, self.new))
        self.assertEqual(report["summary"]["protect"]["passed"], 1)
        self.assertFalse(report["summary"]["blocked"])
        self.assertEqual(json.loads(json.dumps(report)), report)
        self.assertEqual(report["cases"][0]["candidate"]["steps"], self.obs["steps"])
        self.new.update(prompt_hash="first", prompt_version="v1")
        self.assertTrue(self.report()["warnings"])
        self.new["prompt_hash"] = "second"
        self.assertTrue(self.report()["warnings"])

    def test_wrong_steps_even_when_final_is_unchanged(self):
        for index, delta, path in [
            (4, {"table": "legacy.csv"}, "table"),
            (4, {"row": "3"}, "row"),
            (4, {"output": {"band": "small"}}, "output.band"),
            (1, {"input": {"amount": 99}}, "input.amount"),
            (5, {"name": "small"}, "name"),
            (6, {"output": {"ok": 1}}, "output.ok"),
            (6, {"parent": "3"}, "parent"),
            (7, {"kind": "agent"}, "kind"),
        ]:
            with self.subTest(delta=delta):
                before = self.obs["steps"][index]
                self.obs["steps"][index] = dict(before, **delta)
                info = self.report()["cases"][0]
                self.assertEqual(info["change"], "regressed")
                failures = [c["path"] for c in info["candidate"]["checks"] if c["status"] == "fail"]
                self.assertIn(f"steps[{index}].{path}", failures)
                self.obs["steps"][index] = before

    def test_extra_omitted_order_duplicate_and_forbidden(self):
        steps = self.obs["steps"]
        for bad, reason in [
            (steps[::-1][:2], "顺序"),
            ([], "漏调"),
            ([steps[-2], dict(steps[-2], id="9"), steps[-1]], "重复"),
            ([*steps[-2:], dict(steps[-1], id="9", name="send")], "禁止"),
            ([*steps[-2:], dict(steps[-1], id="9", name="post")], "额外"),
        ]:
            with self.subTest(reason=reason):
                self.obs["steps"] = steps[:-2] + bad
                info = self.report()["cases"][0]
                self.assertEqual(info["change"], "regressed")
                self.assertTrue(any(reason in c["label"] and c["status"] == "fail"
                                    for c in info["candidate"]["checks"]))
        self.obs["steps"] = []
        self.assertEqual(self.report()["cases"][0]["candidate"]["status"], "fail")

    def test_wrong_baseline_row_and_still_broken(self):
        self.old["cases"][0]["steps"][4]["row"] = 2
        info = self.report()["cases"][0]
        self.assertEqual(info["change"], "fixed")
        row = next(c for c in info["baseline"]["checks"] if c["path"] == "steps[4].row")
        self.assertEqual((row["expected"], row["actual"]), (3, 2))
        self.obs["steps"][4]["row"] = 2
        self.assertEqual(self.report()["cases"][0]["change"], "failed")

    def test_duplicate_replacing_a_tool_and_missing_output(self):
        steps = self.obs["steps"]
        steps[-1] = dict(steps[-2], id="rerun")
        del steps[4]["output"]
        report = self.report()
        info = report["cases"][0]
        self.assertTrue(report["summary"]["blocked"])
        self.assertEqual(info["change"], "regressed")
        checks = info["candidate"]["checks"]
        self.assertTrue(any(c["status"] == "missing" and c["path"] == "steps[4].output"
                            for c in checks))
        self.assertTrue(any("重复" in c["label"] and c["actual"] == "write" for c in checks))
        self.assertTrue(any("漏调" in c["label"] and c["expected"] == "save" for c in checks))

    def test_report_is_a_snapshot_not_an_alias_for_runner_state(self):
        report = self.report()
        self.obs["steps"][2]["name"] = "changed"
        self.case["input"].clear()
        self.assertEqual(report["cases"][0]["candidate"]["steps"][2]["name"], "clerk")
        self.assertEqual(report["cases"][0]["input"]["amount"], 100)

    def test_required_repeated_step_is_not_an_extra_call(self):
        self.case["steps"].append(dict(self.case["steps"][-1], id="next"))
        self.old["cases"][0]["steps"].append(dict(self.obs["steps"][-1], id="old-next"))
        self.obs["steps"].append(dict(self.obs["steps"][-1], id="new-next"))
        self.assertEqual(self.report()["cases"][0]["change"], "passed")
        self.obs["steps"][-1]["parent"] = "1"
        self.assertEqual(self.report()["cases"][0]["change"], "regressed")

    def test_fix_does_not_cancel_critical_regression(self):
        self.data["cases"].append(dict(self.case, id="fee", group="target", critical=False))
        self.old["cases"].insert(0, dict(deepcopy(self.obs), id="fee", final={"fee": 0}))
        self.new["cases"].append(dict(deepcopy(self.obs), id="fee"))
        del self.obs["final"]["date"]
        report = self.report()
        self.assertEqual(report["summary"]["target"]["fixed"], 1)
        self.assertEqual(report["summary"]["protect"]["regressed"], 1)
        self.assertTrue(report["summary"]["blocked"])
        self.assertIn("阻断", report["recommendation"])
        self.assertTrue(any("renew" in reason for reason in report["reasons"]))
        checks = report["cases"][0]["candidate"]["checks"]
        self.assertTrue(any("保留" in c["label"] and c["status"] == "fail" for c in checks))
        self.assertTrue(any(c["path"] == "final.date" and c["status"] == "fail" for c in checks))
        self.case["critical"] = False
        self.assertFalse(self.report()["summary"]["blocked"])

    def test_input_or_config_change_is_not_a_prompt_regression(self):
        for field in ("model", "config"):
            with self.subTest(field=field):
                side = dict(self.new, **{field: "other"})
                report = run(self.data, self.old, side)
                self.assertTrue(report["warnings"])
                self.assertEqual(report["cases"][0]["change"], "insufficient")
        self.obs["input"]["amount"] = 99
        report = self.report()
        self.assertTrue(report["warnings"])
        self.assertEqual(report["cases"][0]["change"], "insufficient")
        self.assertFalse(report["summary"]["blocked"])

    def test_evidence_missing_vs_observed_null(self):
        for location, field in [(self.obs, key) for key in ("input", "steps", "final")] + [
            (self.obs["steps"][4], "row"), (self.obs["steps"][4], "table"),
            (self.obs["steps"][1], "input"), (self.obs["steps"][6], "output"),
        ]:
            with self.subTest(field=field):
                value = location.pop(field)
                info = self.report()["cases"][0]
                self.assertEqual(info["change"], "insufficient")
                self.assertEqual(info["candidate"]["status"], "missing")
                self.assertTrue(any(c["status"] == "missing" for c in info["candidate"]["checks"]))
                location[field] = value
        self.obs["final"] = None
        self.assertEqual(self.report()["cases"][0]["change"], "regressed")
        for side in (None, dict(self.new, cases=[])):
            report = run(self.data, side, self.new)
            self.assertEqual(report["summary"]["protect"]["insufficient"], 1)
            self.assertEqual(report["cases"][0]["baseline"]["status"], "missing")

    def test_invalid_schema_and_association(self):
        for key, value in [("id", ""), ("version", 1), ("schema", True), ("schema", 2),
                           ("cases", []), ("cases", [self.case] * 2), ("code", "anything")]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate_dataset(dict(self.data, **{key: value}))
        for delta in [{"critical": 1}, {"group": "both"}, {"forbid": ["clerk"]},
                      {"preserve": ["fee"]}, {"preserve": ["date", "date"]}, {"steps": []},
                      {"steps": [{"id":"x", "parent":None, "kind":"table", "name":"read"}]}]:
            with self.subTest(delta=delta), self.assertRaises(ValueError):
                validate_dataset(dict(self.data, cases=[dict(self.case, **delta)]))
        for delta in [{"dataset_id": "other"}, {"dataset_version": "2"}, {"prompt_hash": ""},
                      {"cases": [self.obs] * 2}, {"cases": [{"id": "other"}]}, {"config": {}}]:
            with self.subTest(delta=delta), self.assertRaises(ValueError):
                run(self.data, self.old, dict(self.new, **delta))

    def test_invalid_depth_parent_and_id(self):
        for delta in [{"parent": "absent"}, {"parent": "5"}, {"parent": "6"},
                      {"parent": []}, {"id": "1"}, {"kind": "shell"}, {"row": True}]:
            with self.subTest(delta=delta), self.assertRaises(ValueError):
                side = deepcopy(self.new)
                side["cases"][0]["steps"][4].update(delta)
                run(self.data, self.old, side)
        steps = [dict(self.case["steps"][0], id=str(i), parent=str(i-1) if i else None)
                 for i in range(13)]
        self.case["steps"] = steps
        with self.assertRaises(ValueError):
            validate_dataset(self.data)
        self.case["steps"] = [dict(steps[0], id=str(i)) for i in range(65)]
        with self.assertRaises(ValueError):
            validate_dataset(self.data)

    def test_bounded_json(self):
        cycle = []
        cycle.append(cycle)
        for bad in [cycle, float("nan"), float("inf"), (1,),
                    b"str", {1: 2}, "\ud800", "x" * 2**21, [None] * 100001]:
            with self.subTest(value=type(bad)), self.assertRaises(ValueError):
                self.obs["final"] = bad
                self.report()
        nested = {}
        for _ in range(24):
            nested = {"deep": nested}
        self.obs["final"] = nested
        with self.assertRaises(ValueError):
            self.report()

    def test_protocol_example(self):
        text = (Path(__file__).parents[1] / "docs" / "regression-schema.md").read_text()
        bundle = json.loads(text.split("```json")[1].split("```")[0])
        self.assertEqual(run(**bundle)["summary"]["protect"]["fixed"], 1)
