"""Registered tool bindings and the worker's local handlers both limit claims."""

import unittest
from copy import deepcopy
from unittest.mock import patch

from app import ops, scheduler
from worker import Worker


class ToolRoutingTest(unittest.TestCase):
    def setUp(self):
        self.now = 1_700_000_000
        self.node = dict(
            id="n1", name="CPU", online=True, enabled=True, slots=4, capabilities=[]
        )
        self.state = {"servers": [self.node], "tasks": []}
        self.job = self.apply("task.create", name="Text", key="text.count")
        self.state["tools"] = [
            dict(id="a", key="text.count", enabled=True, legacy=False),
            dict(id="b", key="image", enabled=True, legacy=True),
        ]

    def apply(self, action, **data):
        return ops.apply(self.state, action, data, "fixture", self.now)

    def claim(self, **data):
        return self.apply("worker.claim", id="n1", **data)

    def preview(self, node=None):
        before = deepcopy(self.state)
        rows = scheduler.preview(self.state, self.now, node)
        self.assertEqual(self.state, before)
        return next(r for r in rows if r["id"] == self.job["id"])

    def test_explicit_binding_required_for_new_keys_but_not_old_keys(self):
        legacy = self.apply("task.create", name="Legacy", key="image")
        self.apply("worker.heartbeat", id="n1", keys=["text.count", "image"])
        self.assertTrue(self.preview()["blocked"])
        self.assertIs(self.claim(), legacy)
        self.assertEqual(self.claim(keys=["text.count"]), {})
        self.node["capabilities"] = [{"name": "text.count", "priority": 1}]
        self.assertFalse(self.preview()["blocked"])
        self.assertIs(self.claim(), self.job)

    def test_empty_intersection_does_not_become_a_wildcard(self):
        self.node["capabilities"] = [{"name": "text.count", "priority": 1}]
        self.apply("task.create", name="Legacy", key="image")
        for keys in ([], ["image"]):
            self.apply("worker.heartbeat", id="n1", keys=keys)
            self.assertTrue(self.preview()["blocked"])
            self.assertTrue(self.preview(self.node)["blocked"])
            self.assertEqual(self.claim(keys=["text.count", "image"]), {})
            self.assertNotIn("_schedule_credit", self.state)
        self.apply("worker.heartbeat", id="n1")
        self.assertNotIn("reported_keys", self.node)
        self.assertFalse(self.preview()["blocked"])
        self.assertEqual(self.claim(keys=[]), {})
        self.assertEqual(self.claim(keys=["image"]), {})
        self.assertIs(self.claim(), self.job)

    def test_stale_or_malformed_reports_do_not_change_grants(self):
        self.apply("worker.heartbeat", id="n1", keys=["other"])
        before = deepcopy(self.state)
        for invalid in (
            None,
            "image",
            [[]],
            [""],
            [" image"],
            ["x", "x"],
            ["x" * 129],
            [str(i) for i in range(257)],
        ):
            for action in ("worker.heartbeat", "worker.claim"):
                with self.subTest(action=action, invalid=invalid):
                    with self.assertRaises(ValueError):
                        self.apply(action, id="n1", keys=invalid)
                    self.assertEqual(self.state, before)

    def test_pinned_node_must_match_even_if_another_node_supports_key(self):
        self.node["capabilities"] = [{"name": "text.count", "priority": 1}]
        other = self.node | {"id": "n2", "reported_keys": ["text.count"]}
        self.state["servers"].append(other)
        self.apply("worker.heartbeat", id="n1", keys=[])
        self.assertFalse(self.preview()["blocked"])
        self.job["server"] = "n1"
        self.assertTrue(self.preview()["blocked"])
        self.assertEqual(self.apply("worker.claim", id="n2"), {})
        self.assertEqual(self.claim(), {})
        self.apply("worker.heartbeat", id="n1", keys=["text.count"])
        self.assertFalse(self.preview()["blocked"])
        self.assertIs(self.claim(), self.job)

    @patch("worker.cpu_ticks", return_value=None)
    def test_comfy_worker_cannot_take_unmapped_tool(self, _ticks):
        self.node["capabilities"] = [{"name": "text.count", "priority": 1}]
        received = []

        def control(path, data):
            received.append((path, data["keys"]))
            verb = path.rsplit("/", 1)[1]
            return {"ok": True, "result": self.apply("worker." + verb, **data)}

        def comfy(path):
            self.assertEqual(path, "/system_stats")
            return {"system": {"ram_total": 4000, "ram_free": 1000}}

        Worker(control, "n1", comfy, {"image": ({}, {}, set())}).step()
        self.assertEqual(
            received,
            [("/api/worker/heartbeat", ["image"]), ("/api/worker/claim", ["image"])],
        )
        self.assertEqual(self.job["status"], "queued")
        self.assertTrue(self.preview()["blocked"])
