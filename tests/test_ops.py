"""Queue rules independent of HTTP, SQLite and running GPU workers."""

import unittest
from copy import deepcopy

from app import ops


class OperationsTest(unittest.TestCase):
    def setUp(self):
        self.state = dict(servers=[], templates=[], tasks=[], events=[], metrics=[])
        self.now = 1_700_000_000
        self.s1 = self.action("server.create", name="gpu-1", host="GPU.local:08188")[
            "id"
        ]

    def action(self, op, **body):
        return ops.apply(self.state, op, body, "ops_admin", self.now)

    def rejected(self, op, **body):
        original = deepcopy(self.state)
        with self.assertRaises(ValueError):
            self.action(op, **body)
        self.assertEqual(self.state, original, (op, body))

    def submit(self, key="image", **kwargs):
        return self.action("task.create", name="图像处理", key=key, **kwargs)["id"]

    def claim(self, server=None):
        return self.action("worker.claim", id=server or self.s1)

    def heartbeat(self, **kwargs):
        return self.action("worker.heartbeat", id=self.s1, **kwargs)

    def report(self, tid, status="running", progress=42, attempt=1, **kwargs):
        return self.action(
            "worker.report",
            id=self.s1,
            task=tid,
            attempt=attempt,
            status=status,
            progress=progress,
            **kwargs,
        )

    def test_endpoint_identity_and_metrics(self):
        node = self.state["servers"][0]
        self.assertEqual(node["host"], "gpu.local:8188")
        self.assertFalse(node["online"])
        for address in (
            "gpu.local:8188",
            "10.10.10.256:12",
            "a:0",
            "a:99999",
            "https://a:101",
            "x@y:20",
            "a:18/path",
            "localhost",
        ):
            self.rejected("server.create", name="another", host=address)
        self.rejected("server.create", name="GPU-1", host="localhost:1")
        self.rejected("server.update", id=self.s1, online=True)
        self.rejected("worker.claim", id=self.s1)
        self.rejected("worker.heartbeat", id=self.s1, cpu=88, usage=101)
        self.heartbeat(memory=11.5, usage=23)
        node = self.heartbeat(usage=None)
        self.assertIsNone(node["usage"])
        self.assertEqual(node["memory"], 11.5)
        self.assertTrue(node["online"])
        node = self.action("server.update", id=self.s1, host="[::1]:80")
        self.assertFalse(node["online"])
        self.assertIsNone(node["memory"])

    def test_template_snapshot(self):
        p = self.action(
            "template.create", name="图像模板", key="image", input={"a": [4]}
        )
        self.rejected("template.create", name="图像模板", key="new")
        self.rejected("task.create", name="海报", template=p["id"], key="video")
        task = self.action("task.create", name="海报", template=p["id"])
        self.action("template.update", id=p["id"], enabled=False, input={"a": [7]})
        self.rejected("task.create", name="海报", template=p["id"])
        self.action("template.delete", id=p["id"])
        self.assertEqual(task["input"], {"a": [4]})
        self.assertEqual(task["key"], "image")
        self.assertEqual(task["owner"], "ops_admin")

    def test_input_validation(self):
        bad = (
            {"priority": 0},
            {"priority": 5},
            {"priority": True},
            {"held": 1},
            {"input": []},
            {"input": {"value": float("nan")}},
            {"input": {"x": "a" * 262144}},
            {"attempt": 99},
            {"server": "bad"},
            {"owner": "Someone"},
            {"status": "success"},
        )
        for fields in bad:
            self.rejected("task.create", name="图片", key="image", **fields)
        for cap in (
            [{"name": "x"}, {"name": "x"}],
            [{"name": "x", "priority": -1}],
            [{"name": "y", "priority": float("inf")}],
            None,
        ):
            self.rejected("server.update", id=self.s1, capabilities=cap)

    def test_priority_capability_and_same_second_fifo(self):
        self.action(
            "server.update",
            id=self.s1,
            slots=5,
            capabilities=[
                {"name": "image", "priority": 2.5},
                {"name": "video", "priority": 5},
            ],
        )
        self.heartbeat()
        first = self.submit()
        second = self.submit()
        heavy = self.submit("video")
        urgent = self.submit(priority=4)
        self.submit("audio", priority=4)
        held = self.submit("video", held=True, priority=4)
        self.rejected("task.create", name="音频", key="audio", server=self.s1)
        ids = [self.claim()["id"] for _ in range(4)]
        self.assertEqual(ids, [urgent, heavy, first, second])
        self.assertEqual(self.claim(), {})
        self.action("task.update", id=held, held=False)
        self.assertEqual(self.claim()["id"], held)

    def test_capacity_and_drain(self):
        self.heartbeat()
        first = self.submit(server=self.s1)
        second = self.submit()
        self.assertEqual(self.claim()["id"], first)
        self.assertEqual(self.claim(), {})
        self.rejected("server.update", id=self.s1, host="worker-new:8000")
        self.rejected("server.update", id=self.s1, capabilities=[{"name": "video"}])
        self.rejected("server.delete", id=self.s1)
        self.action("server.update", id=self.s1, enabled=False)
        self.rejected("task.update", id=second, server=self.s1)
        self.assertEqual(self.report(first, "success")["progress"], 100)
        self.assertEqual(self.claim(), {})
        self.action("server.update", id=self.s1, enabled=True)
        self.assertEqual(self.claim()["id"], second)
        self.action("task.cancel", id=second)
        self.action("server.delete", id=self.s1)
        task = self.action("task.retry", id=second)
        self.assertIsNone(task["server"])

    def test_reassign_held_and_cancel_before_claim(self):
        self.heartbeat()
        other = self.action("server.create", name="备用", host="localhost:1234")
        task = self.submit(server=other["id"])
        self.rejected("server.delete", id=other["id"])
        self.assertEqual(self.claim(), {})
        self.action("task.update", id=task, server=None, held=True)
        self.action("server.delete", id=other["id"])
        self.assertEqual(self.claim(), {})
        self.action("task.cancel", id=task)
        self.rejected("task.update", id=task, held=False)
        self.assertTrue(self.action("task.retry", id=task)["held"])

    def test_release_requires_a_valid_binding(self):
        tid = self.submit(server=self.s1, held=True)
        self.action("server.update", id=self.s1, enabled=False)
        self.rejected("task.update", id=tid, held=False)
        unbound = self.action("task.update", id=tid, held=False, server=None)
        self.assertIsNone(unbound["server"])
        self.assertFalse(unbound["held"])

    def test_report_guards(self):
        self.heartbeat()
        other = self.action("server.create", name="backup", host="localhost:8000")["id"]
        self.action("worker.heartbeat", id=other)
        tid = self.submit()
        body = dict(id=self.s1, task=tid, attempt=1, progress=51, status="running")
        self.rejected("worker.report", **body)
        self.claim()
        self.report(tid)
        self.report(tid, message="仍在处理")
        for bad in (
            {"id": other},
            {"attempt": 2},
            {"attempt": True},
            {"progress": 41},
            {"progress": 109},
            {"status": "cancelled"},
            {"output": []},
        ):
            self.rejected("worker.report", **(body | bad))
        self.action("task.cancel", id=tid)
        self.rejected("worker.report", **body)
        self.action("task.retry", id=tid)
        self.assertEqual(self.claim()["attempt"], 2)
        self.rejected("worker.report", **body)
        self.report(tid, "success", attempt=2, output={"filename": "result.png"})
        self.rejected("worker.report", **(body | {"attempt": 2}))
        self.rejected("task.retry", id=tid)

    def test_atomic_batch(self):
        self.heartbeat()
        ids = [self.submit(), self.submit(), self.submit()]
        for invalid in ([], ids * 2, [*ids, "bad"], 1, [None]):
            self.rejected("task.batch", ids=invalid, action="cancel")
        self.rejected("task.batch", ids=ids, action="delete")
        self.action("task.batch", ids=ids[:2], action="update", priority=4, held=True)
        self.assertEqual(self.claim()["id"], ids[2])
        self.rejected("task.batch", ids=ids, action="update", priority=1)
        self.action("task.batch", ids=ids, action="cancel")
        result = self.action("task.batch", ids=ids, action="retry")
        self.assertEqual(result, {"ids": ids, "count": 3})
        self.assertTrue(all(t["attempt"] == 2 for t in self.state["tasks"]))

    def test_expire_and_recover(self):
        self.heartbeat()
        tid = self.submit()
        self.claim()
        self.report(tid, progress=25, output={"step": 3}, message="采样中")
        self.assertEqual(ops.expire(self.state, self.now + 89), 0)
        self.now += 90
        self.assertEqual(ops.expire(self.state, self.now), 1)
        self.assertEqual(ops.expire(self.state, self.now), 0)
        task = self.state["tasks"][0]
        self.assertEqual(
            (task["status"], task["progress"], task["output"]),
            ("failed", 25, {"step": 3}),
        )
        self.assertIn("采样中", task["message"])
        self.heartbeat()
        self.assertEqual(self.claim(), {})
        self.action("task.retry", id=tid)
        retry = self.claim()
        self.assertEqual(
            (retry["attempt"], retry["progress"], retry["output"]), (2, 0, {})
        )
        self.assertIn("任务中断", [e["action"] for e in self.state["events"]])

    def test_event_limit(self):
        for i in range(2003):
            ops.log(self.state, "ops_admin", "操作", "s1", str(i), self.now + i)
        events = self.state["events"]
        self.assertEqual(
            (len(events), events[0]["detail"], events[-1]["detail"]),
            (2000, "2002", "3"),
        )
