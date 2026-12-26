"""Local synchronous capture, independent of the demo replay implementation."""

import hashlib
import json
import unittest
from pathlib import Path

from app.regression import run
from evals.capture import Trace, capture

ROOT = Path(__file__).resolve().parents[1]
COMMON = {"model": "local-only", "config": "test-v1"}
VERSIONS = {
    "baseline": {**COMMON, "prompt_version": "a", "prompt": "原样"},
    "candidate": {**COMMON, "prompt_version": "b", "prompt": "补录"},
}


class CaptureTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(
            (ROOT / "evals/dataset.json").read_text(encoding="utf-8")
        )
        self.data["cases"] = self.data["cases"][:2]

    def test_isolated_inputs_nested_events_and_prompt_hash(self):
        seen = []

        def invoke(data, prompt, trace):
            self.assertNotIn("final", data)
            seen.append((prompt, data["receipt"]["fee_fen"]))
            with trace.step("agent", "报销助理") as agent:
                with trace.step("tool", "读取票据") as tool:
                    receipt = data.pop("receipt")
                    tool["output"] = receipt
                data.pop("task")
                if prompt == "补录" and data["fee_fen"] is None:
                    data["fee_fen"] = receipt["fee_fen"]
                receipt.clear()
                agent["output"] = data
                return data

        bundle = capture(self.data, invoke, **VERSIONS)
        self.assertEqual(
            seen, [("原样", 12800), ("原样", 5600), ("补录", 12800), ("补录", 5600)]
        )
        for side, meta in VERSIONS.items():
            self.assertEqual(
                bundle[side]["prompt_hash"],
                hashlib.sha256(meta["prompt"].encode()).hexdigest(),
            )
            self.assertNotIn("prompt", bundle[side])
            self.assertEqual(
                bundle[side]["cases"][0]["input"], self.data["cases"][0]["input"]
            )
        report = run(**json.loads(json.dumps(bundle)))
        self.assertEqual([c["change"] for c in report["cases"]], ["fixed", "passed"])

    def test_lookup_handoff_and_parent_restore(self):
        trace = Trace()
        payload = {"to": "finance"}
        with trace.step("agent", "owner"):
            with trace.step("skill", "lookup") as skill:
                with trace.step("table", "limits", table="limits.csv") as result:
                    result["row"] = "high"
                skill["output"] = "review"
            with trace.step("handoff", "review", input=payload):
                payload.clear()
                with trace.step("agent", "finance") as agent:
                    agent["output"] = None
        events = trace.evidence()["steps"]
        self.assertEqual([e["parent"] for e in events], [None, "1", "2", "1", "4"])
        self.assertEqual(events[2]["row"], "high")
        self.assertEqual(events[3]["input"], {"to": "finance"})
        self.assertIsNone(events[4]["output"])

    def test_unobserved_is_not_an_empty_trace(self):
        def invoke(data, prompt, trace):
            if prompt == "补录":
                trace.no_calls()
            return {k: data[k] for k in ("date", "recipient", "fee_fen")}

        bundle = capture(self.data, invoke, **VERSIONS)
        self.assertNotIn("steps", bundle["baseline"]["cases"][1])
        self.assertEqual(bundle["candidate"]["cases"][1]["steps"], [])
        case = run(**bundle)["cases"][1]
        self.assertEqual(case["baseline"]["status"], "missing")
        self.assertEqual(case["candidate"]["status"], "fail")

    def test_failed_invocation_aborts(self):
        def broken(data, prompt, trace):
            with trace.step("agent", "owner"):
                raise RuntimeError("aborted")

        with self.assertRaisesRegex(RuntimeError, "aborted"):
            capture(self.data, broken, **VERSIONS)
