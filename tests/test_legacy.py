"""Synthetic fixtures only. No live database or MongoDB client is needed."""

import io
import json
import unittest
from collections import Counter
from contextlib import redirect_stdout
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from app import create_app, ops, seed, store
from legacy import convert, import_folder

NOW = 1_700_000_000


class DemoDataTests(unittest.TestCase):
    def test_seed_is_isolated_and_consistent(self):
        state = seed.demo(NOW)
        self.assertEqual(state, seed.demo(NOW))
        self.assertFalse(any(seed.empty().values()))
        nodes = {n["id"]: n for n in state["servers"]}
        self.assertEqual(len(nodes), 12)
        self.assertEqual(sum(n["enabled"] and n["online"] for n in nodes.values()), 9)
        self.assertEqual(sum(not n["enabled"] for n in nodes.values()), 1)
        self.assertTrue(all(n["simulated"] for n in nodes.values()))
        templates = {p["id"]: p for p in state["templates"]}
        active = Counter()
        for task in state["tasks"]:
            self.assertTrue(task["simulated"])
            self.assertEqual(task["key"], templates[task["template"]]["key"])
            self.assertLessEqual(NOW - 86400, task["created"])
            self.assertLessEqual(task["created"], task["updated"])
            if task["status"] == "running":
                node = nodes[task["server"]]
                active[node["id"]] += 1
                self.assertTrue(node["online"] and node["enabled"])
                if node["capabilities"]:
                    self.assertIn(
                        task["key"], [c["name"] for c in node["capabilities"]]
                    )
        self.assertTrue(all(active[k] <= node["slots"] for k, node in nodes.items()))
        counts = Counter(t["status"] for t in state["tasks"])
        self.assertEqual(counts["running"], 16)
        self.assertEqual(counts["queued"], 6)
        self.assertAlmostEqual(
            counts["success"] / (counts["success"] + counts["failed"]), 0.95, 2
        )
        self.assertEqual(counts["failed"] - len(state["acks"]), 2)
        self.assertEqual(
            state["tasks"], sorted(state["tasks"], key=lambda t: -t["created"])
        )
        samples = state["metrics"]
        self.assertEqual(
            [m["at"] for m in samples], list(range(NOW - 48 * 3600, NOW + 1, 300))
        )
        self.assertEqual(samples[-1]["running"], counts["running"])
        self.assertEqual(samples[-1]["queued"], counts["queued"])
        state["templates"][0]["input"].clear()
        self.assertTrue(seed.demo(NOW)["templates"][0]["input"])


class LegacyTests(unittest.TestCase):
    def setUp(self):
        self.source = {
            "comfyuiServers": [
                {
                    "_id": {"$oid": "node1"},
                    "host": "render.example:8188",
                    "name": "节点一",
                    "valid": True,
                    "live": True,
                    "tasks": [{"name": "poster", "priority": {"$numberDouble": "2.5"}}],
                    "created_at": {"$date": {"$numberLong": "1699999999000"}},
                }
            ],
            "templates": [
                {
                    "_id": {"$oid": "template1"},
                    "task": "poster",
                    "key": "tpl-1",
                    "template": "A",
                    "status": 0,
                    "input": {"count": {"$numberInt": "2"}},
                    "create_time": "2023-11-15T06:13:20+08:00",
                }
            ],
            "tasks": [
                {
                    "_id": {"$oid": "a"},
                    "task": "poster",
                    "key": "sub-1",
                    "template": "A",
                    "status": "executing",
                    "input": {"text": "新年"},
                    "progress": 51,
                    "create_time": {"$date": "2023-11-14T22:13:20Z"},
                }
            ],
            "jobs": [
                {
                    "_id": {"$oid": "exec1"},
                    "task_id": {"$oid": "a"},
                    "queue_id": "q1",
                    "server_host": "render.example",
                    "server_port": 8188,
                    "task": "poster",
                    "status": "running",
                }
            ],
        }

    def test_offline_extended_json_and_dispatch_hold(self):
        original = deepcopy(self.source)
        state = convert(self.source, NOW)
        self.assertEqual(self.source, original)
        self.assertEqual(len(state["tasks"]), 1)
        node, template, task = [state[k][0] for k in ("servers", "templates", "tasks")]
        self.assertFalse(node["online"])
        self.assertIsNone(node["heartbeat"])
        self.assertEqual(node["created"], NOW - 1)
        self.assertEqual(node["capabilities"], [{"name": "poster", "priority": 2.5}])
        self.assertEqual(task["server"], node["id"])
        self.assertEqual(template["input"], {"count": 2})
        self.assertEqual(task["template"], template["id"])
        self.assertEqual(template["key"], "poster")
        self.assertEqual(task["created"], NOW)
        self.assertEqual(template["created"], NOW)
        self.assertEqual(task["status"], "queued")
        self.assertTrue(task["held"])
        self.assertEqual(task["legacy"]["status"], "executing")
        self.assertEqual(task["legacy"]["progress"], 51)
        self.assertEqual(task["legacy"]["jobs"][0]["queue_id"], "q1")
        worker = {"id": node["id"]}
        ops.apply(state, "worker.heartbeat", worker, "测试", NOW)
        self.assertEqual(ops.apply(state, "worker.claim", worker, "测试", NOW), {})
        ops.apply(state, "task.update", {"id": task["id"], "held": False}, "测试", NOW)
        claimed = ops.apply(state, "worker.claim", worker, "测试", NOW)
        self.assertEqual(claimed["input"], {"text": "新年"})

    def test_prior_executions_and_orphan_jobs(self):
        self.source["jobs"] += [
            {
                "_id": "exec2",
                "task_id": "a",
                "end_time": NOW + 10,
                "status": "success",
                "server_host": "render.example:8188",
                "output": ["poster.png"],
            },
            {
                "_id": "exec3",
                "task_id": "other",
                "status": "error",
                "key": "sub-1",
                "error_message": "素材不存在",
                "retry": 2,
            },
        ]
        state = convert(self.source, NOW + 20)
        self.assertEqual(len(state["tasks"]), 2)
        tasks = {t["legacy"]["source"]: t for t in state["tasks"]}
        result = tasks["tasks"]
        self.assertEqual(result["output"], {"value": ["poster.png"]})
        self.assertEqual(result["progress"], 100)
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["finished"], NOW + 10)
        self.assertEqual(result["attempt"], 2)
        self.assertEqual(len(result["legacy"]["jobs"]), 2)
        self.assertEqual(tasks["jobs"]["status"], "failed")
        self.assertEqual(tasks["jobs"]["attempt"], 3)
        self.assertEqual(tasks["jobs"]["message"], "素材不存在")

    def test_ambiguous_links_are_not_guessed(self):
        tasks = [
            {"key": "same", "status": "append", "template": "A"},
            {"key": "same", "status": "cancelled", "excute_id": "q5"},
        ]
        jobs = [{"queue_id": "q5", "key": "same"}, {"key": "same", "status": "unknown"}]
        templates = self.source["templates"] + [
            {"task": "poster", "template": "A", "status": 1}
        ]
        state = convert({"tasks": tasks, "jobs": jobs, "templates": templates}, NOW)
        self.assertEqual(len(state["tasks"]), 3)
        self.assertEqual(len({t["name"] for t in state["templates"]}), 2)
        self.assertEqual(sum(t["enabled"] for t in state["templates"]), 1)
        self.assertFalse(any(t["template"] for t in state["tasks"]))
        cancelled = next(t for t in state["tasks"] if t["status"] == "cancelled")
        self.assertEqual(cancelled["legacy"]["jobs"][0]["queue_id"], "q5")
        self.assertTrue(
            all(t["held"] for t in state["tasks"] if t["status"] == "queued")
        )

    def test_folder_allows_only_known_exports(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "servers.json").write_text(
                json.dumps(self.source["comfyuiServers"])
            )
            (root / "jobs.jsonl").write_text(
                '{"status":"queued"}\n{"status":"success"}\n'
            )
            (root / "tasks.ndjson").write_text(
                '{"status":"error","callback_url":"unused"}'
            )
            (root / "users.json").write_text("intentionally not JSON")
            state = import_folder(root, NOW)
            self.assertEqual(len(state["tasks"]), 3)
            self.assertEqual(len(state["servers"]), 1)
            self.assertNotIn("callback_url", json.dumps(state))
            self.assertNotIn("users", state)
            (root / "jobs.json").write_text("[]")
            with self.assertRaises(ValueError):
                import_folder(root, NOW)

    def test_invalid_export_is_rejected(self):
        for data in (
            {},
            {"servers": [{"host": "invalid"}]},
            {"tasks": {}},
            {"jobs": [None]},
            {"tasks": [{"_id": "1"}, {"_id": "1"}]},
            {"tasks": [{"input": {"v": {"$numberDouble": "NaN"}}}]},
        ):
            with self.subTest(data=data), self.assertRaises(ValueError):
                convert(data, NOW)
        with TemporaryDirectory() as tmp:
            (Path(tmp) / "tasks.json").write_text('{"status":"queued"}\n{')
            with self.assertRaisesRegex(ValueError, "tasks.json"):
                import_folder(tmp, NOW)

    def test_import_is_atomic_and_only_into_new_live_store(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            export = root / "export"
            export.mkdir()
            for name, records in self.source.items():
                (export / f"{name}.json").write_text(json.dumps(records))
            live = create_app({"DATABASE": str(root / "test-live.db"), "DEMO": False})
            with live.app_context():
                (export / "tasks.json").write_text("broken")
                with self.assertRaises(ValueError):
                    store.import_legacy(export)
                with store.transaction() as (_, state):
                    self.assertEqual(state, seed.empty())
                (export / "tasks.json").write_text(json.dumps(self.source["tasks"]))
                with redirect_stdout(io.StringIO()):
                    store.import_legacy(export)
                with store.transaction() as (db, state):
                    self.assertFalse(state["servers"][0]["online"])
                    self.assertTrue(state["tasks"][0]["held"])
                    self.assertEqual(
                        db.execute("SELECT COUNT(*) FROM accounts").fetchone()[0], 0
                    )
                with self.assertRaises(ValueError):
                    store.import_legacy(export)
                with store.transaction() as (_, after):
                    self.assertEqual(after, state)
            demo = create_app({"DATABASE": str(root / "test-demo.db"), "DEMO": True})
            with demo.app_context(), self.assertRaises(ValueError):
                store.import_legacy(export)


if __name__ == "__main__":
    unittest.main()
