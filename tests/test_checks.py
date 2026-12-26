"""Offline checks on submitted inputs, output snapshots and measured duration."""

import unittest

from app.checks import evaluate, validate


def rule(op, value=None, path="v", source="output"):
    return {"source": source, "path": path, "op": op, "value": value}


class ChecksTest(unittest.TestCase):
    def check(self, actual, op, expected, outcome):
        (result,) = evaluate([rule(op, expected)], {}, {"v": actual}, None)
        self.assertIs(result["passed"], outcome)
        self.assertIsInstance(result["actual"], str)
        self.assertLessEqual(len(result["actual"]), 180)
        self.assertEqual(bool(result["reason"]), not outcome)
        return result

    def test_normalization_is_detached_and_repeatable(self):
        self.assertEqual(validate(None), [])
        self.assertEqual(evaluate([], {}, {}, None), [])
        self.assertEqual(len(validate([rule("exists")] * 24)), 24)
        raw = [
            {"source": "input", "op": "exists", "path": "  高清 图片.宽度 "},
            rule("eq", {"seed": [7]}),
        ]
        saved = validate(raw)
        self.assertEqual(saved[0], rule("exists", None, "高清 图片.宽度", "input"))
        self.assertEqual(saved, validate(saved))
        saved[1]["value"]["seed"].append(99)
        self.assertEqual(raw[1]["value"], {"seed": [7]})

    def test_invalid_rules_fail_before_evaluation(self):
        invalid = [
            False,
            {},
            "rules",
            [rule("exists")] * 25,
            [None],
            [{}],
            [rule("eq", 3, source="runtime")],
            [rule("exists", source="run")],
            [rule("unknown")],
            [rule("exists") | {"label": "?"}],
            [{"source": "output", "path": "files", "op": "eq"}],
        ]
        invalid.extend(
            [rule("exists", path=x)]
            for x in (None, "", " ", ".files", "a..0", "v.", "a. .x", "a\x00b")
        )
        invalid.extend(
            [rule(op, expected)]
            for op, expected in (
                ("type", "int"),
                ("type", []),
                ("gte", True),
                ("gte", "1"),
                ("lte", float("inf")),
                ("count_gte", 1.5),
                ("count_gte", -1),
                ("count_gte", False),
                ("suffix", ""),
                ("suffix", 5),
                ("same_input", "a..b"),
                ("eq", float("nan")),
                ("eq", {2: 3}),
                ("contains", {"x": (1, 2)}),
                ("exists", False),
            )
        )
        cyclic = []
        cyclic.append(cyclic)
        invalid.append([rule("eq", cyclic)])
        for value in invalid:
            with (
                self.subTest(rules=value),
                self.assertRaisesRegex(ValueError, "[一-龥]"),
            ):
                validate(value)

    def test_concrete_job_report(self):
        inputs = {"settings": {"seed": 42, "prompt": "纸雕风景"}}
        outputs = {"files": ["作品.PNG"], "info": [{"seed": 42}]}
        rules = [
            rule("contains", "纸雕", "settings.prompt", "input"),
            rule("count_gte", 1, "files"),
            rule("suffix", ".png", "files.0"),
            rule("same_input", "settings.seed", "info.0.seed"),
            rule("lte", 12, "duration", "run"),
        ]
        results = evaluate(rules, inputs, outputs, 12)
        self.assertEqual(len(results), len(rules))
        for expected, result in zip(rules, results, strict=True):
            self.assertEqual(
                result,
                {**expected, "actual": result["actual"], "passed": True, "reason": ""},
            )
        self.assertIn("作品.PNG", results[2]["actual"])
        self.assertFalse(evaluate(rules, inputs, outputs, 13)[-1]["passed"])
        self.assertFalse(evaluate(rules, inputs, outputs, None)[-1]["passed"])

    def test_missing_fields_do_not_equal_null_and_bad_indexes_are_not_read(self):
        self.check(None, "eq", None, True)
        rules = [
            rule("eq", None, "missing"),
            rule("same_input", "missing", "existing"),
            rule("same_input", "one", "missing"),
            rule("exists", path="files.-1"),
            rule("exists", path="files.9"),
            rule("exists", path="files." + "9" * 800),
            rule("exists", path="files.length"),
            rule("exists", path="text.0"),
        ]
        data = {"existing": None, "files": [1], "text": "abc"}
        for item in evaluate(rules, {}, data, 2):
            self.assertFalse(item["passed"])
            self.assertTrue(item["reason"])
        numeric = rule("eq", False, "0.panel-id:4.0")
        self.assertTrue(
            evaluate([numeric], {}, {"0": {"panel-id:4": [False]}}, None)[0]["passed"]
        )

    def test_exists_and_nonempty(self):
        for value in (False, 0, "", "   ", [], {}):
            self.check(value, "exists", None, True)
        self.check(None, "exists", None, False)
        for value in (None, [], {}, "", "\n\t　 "):
            self.check(value, "nonempty", None, False)
        for value in (False, 0, [None], {"x": False}, " x "):
            self.check(value, "nonempty", None, True)

    def test_numbers_and_booleans_are_distinct_recursively(self):
        for value, kind in (
            ("3", "string"),
            (3, "number"),
            (3.5, "number"),
            (True, "boolean"),
            ([], "array"),
            ({}, "object"),
            (3, "integer"),
        ):
            self.check(value, "type", kind, True)
        for value, kind in (
            (1, "boolean"),
            (False, "number"),
            (True, "integer"),
            (2.0, "integer"),
            (None, "string"),
            ("3", "number"),
        ):
            self.check(value, "type", kind, False)
        self.check(1, "eq", 1.0, True)
        self.check({"a": [False]}, "eq", {"a": [0]}, False)
        self.check([{"a": [True]}], "contains", {"a": [1]}, False)
        self.assertFalse(
            evaluate([rule("same_input", "v")], {"v": [1]}, {"v": [True]}, 2)[0][
                "passed"
            ]
        )
        for op in ("gte", "lte"):
            self.check(0.5, op, 0.5, True)
            self.check(True, op, 1, False)
            self.check("1", op, 1, False)

    def test_contains_count_and_suffix(self):
        self.check("中国", "count_gte", 2, True)
        self.check("中国", "count_gte", 3, False)
        self.check(["a"], "count_gte", 2, False)
        self.check({"a": 1}, "count_gte", 1, False)
        self.check({"a": None}, "contains", "a", True)
        self.check([None, 0], "contains", None, True)
        self.check("123", "contains", 1, False)
        self.check(["x.PNG"], "suffix", ".png", False)
        self.check("x.png.bak", "suffix", ".png", False)

    def test_actual_text_is_bounded_but_comparison_uses_full_value(self):
        value = "中文\n" * 50000 + ".mp4"
        result = self.check(value, "suffix", ".MP4", True)
        self.assertIn("中文", result["actual"])
        self.assertNotIn("\n", result["actual"])
        self.assertNotIn(value, self.check([value], "nonempty", None, True)["actual"])
