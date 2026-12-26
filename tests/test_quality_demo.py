"""Example standards and artifacts must be reproducible and isolated."""

import json
import unittest
from collections import Counter
from copy import deepcopy

from app import checks, quality_demo, seed

NOW = 1_700_000_000


class QualityDemoTests(unittest.TestCase):
    def test_standards_cover_all_templates_with_fresh_examples(self):
        rows = quality_demo.standards(NOW)
        self.assertEqual(len(rows), 7)
        self.assertEqual(
            [(r["key"], r["name"]) for r in rows],
            [(key, name) for key, name, _, _ in seed._WORKFLOWS],
        )
        for row in rows:
            with self.subTest(key=row["key"]):
                self.assertEqual(row["version"], 1)
                self.assertEqual(row["created"], NOW - 30 * 86400)
                self.assertTrue(row["enabled"])
                self.assertEqual(row["actor"], "ops_admin")
                self.assertGreater(row["example_seconds"], 0)
                out = row["example_output"]
                self.assertTrue(out["simulated"])
                self.assertEqual(out["duration_seconds"], row["example_seconds"])
                self.assertEqual(out["files"], [out["file"]])
                self.assertEqual(out["artifacts"][0]["file"], out["file"])
                self.assertGreater(out["artifacts"][0]["bytes"], 0)
                ext = ".mp4" if row["key"] in ("img2vid", "interpolate") else ".png"
                self.assertTrue(out["file"].endswith(ext))
                self.assertEqual(
                    {r["source"] for r in row["rules"]}, {"input", "output", "run"}
                )
                evaluated = checks.evaluate(
                    row["rules"], row["example_input"], out, row["example_seconds"]
                )
                self.assertTrue(all(c["passed"] for c in evaluated), evaluated)
        self.assertTrue(rows[0]["manual"])
        original = deepcopy(rows)
        rows[0]["rules"][0].clear()
        rows[0]["example_input"].clear()
        rows[0]["example_output"]["artifacts"].clear()
        self.assertEqual(quality_demo.standards(NOW), original)

    def test_txt2img_checks_both_dimensions_prompt_file_type_and_runtime(self):
        spec = next(r for r in quality_demo.standards(NOW) if r["key"] == "txt2img")
        inputs = spec["example_input"]
        inputs["prompt"] = "   "
        out = spec["example_output"]
        out["artifacts"][0].update(width=1, height=2)
        out["files"] = ["wrong.mp4"]
        evaluated = checks.evaluate(spec["rules"], inputs, out, 600)
        self.assertEqual(
            {c["path"] for c in evaluated if not c["passed"]},
            {
                "prompt",
                "artifacts.0.width",
                "artifacts.0.height",
                "files.0",
                "duration",
            },
        )

    def test_retries_do_not_repeat_seeded_faults(self):
        task = {"key": "txt2img", "input": {"width": 1152, "height": 896}}
        for ident in ("T-10434", "T-10373"):
            task["id"] = ident
            seeded = quality_demo.output(task, 40, seeded=True)
            if ident == "T-10434":
                self.assertEqual(seeded["files"], [])
                self.assertEqual(seeded["artifacts"], [])
            else:
                self.assertNotEqual(seeded["artifacts"][0]["width"], 1152)
            result = quality_demo.output(task, 40)
            self.assertEqual(result["files"], [ident + ".png"])
            self.assertEqual(result["artifacts"][0]["width"], 1152)
            self.assertEqual(result["artifacts"][0]["height"], 896)
            self.assertEqual(result["task"], ident)
            self.assertEqual(result["duration_seconds"], 40)

    def test_custom_tool_and_unusual_json_never_echo_task_input(self):
        for value in (None, False, 0, -1, 1.25, "text", [], {"x": 3}, 10**100):
            for data in (value, {"width": value, "height": value, "scale": value}):
                for key in ("custom.tool", "upscale", value):
                    task = {"id": "T-999", "key": key, "input": data}
                    before = deepcopy(task)
                    out = quality_demo.output(task, 9)
                    self.assertEqual(task, before)
                    self.assertNotIn("input", out)
                    self.assertGreater(out["artifacts"][0]["width"], 0)
                    self.assertGreater(out["artifacts"][0]["height"], 0)
                    json.dumps(out, allow_nan=False)

    def test_history_includes_all_demo_scenarios(self):
        rows = {r["key"]: r for r in quality_demo.standards(NOW)}
        counts = Counter()
        for task in seed.demo(NOW)["tasks"]:
            if task["status"] != "success":
                continue
            before = deepcopy(task)
            seconds = task["finished"] - task["started"]
            out = quality_demo.output(task, seconds, seeded=True)
            self.assertEqual(task, before)
            self.assertEqual(out["duration_seconds"], seconds)
            self.assertEqual(out, quality_demo.output(task, seconds, seeded=True))
            row = rows[task["key"]]
            evaluated = checks.evaluate(row["rules"], task["input"], out, seconds)
            failed = {c["path"] for c in evaluated if not c["passed"]}
            if "files" in failed:
                counts["empty"] += 1
            elif "artifacts.0.width" in failed:
                counts["size"] += 1
            elif "duration" in failed:
                counts["slow"] += 1
            else:
                self.assertFalse(failed)
                counts["review" if row["manual"] else "automatic"] += 1
        self.assertEqual(set(counts), {"empty", "size", "slow", "review", "automatic"})
        self.assertLess(
            counts["empty"] + counts["size"] + counts["slow"], sum(counts.values()) // 6
        )


if __name__ == "__main__":
    unittest.main()
