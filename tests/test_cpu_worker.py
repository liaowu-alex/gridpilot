"""Offline example of a custom CPU tool using the worker API and JSON results."""

import unittest

import text_worker

if __package__:
    from . import test_api as api
else:
    import test_api as api


class CpuWorkerTest(unittest.TestCase):
    setUp = api.WorkspaceTest.setUp
    start = api.WorkspaceTest.start
    state = api.WorkspaceTest.state
    post = api.WorkspaceTest.post
    act = api.WorkspaceTest.act
    live = api.WorkspaceTest.live
    worker = api.WorkspaceTest.worker

    def register(self, name, key):
        config = {
            "name": name,
            "host": name + ".example.test:8000",
            "capabilities": [{"name": key}],
        }
        node = self.act("server.create", config)
        token = self.act("token.issue", {"id": node["id"]})["token"]
        self.worker(node["id"], token, "heartbeat")
        return node["id"], token

    def test_registered_tool_template_to_worker_and_quality(self):
        self.live()
        sample = {"text": "你好\n\nAI"}
        expected = {"nonempty_lines": 2, "characters": 6}
        tool = self.act(
            "tool.create",
            dict(
                name="文本统计",
                key="text.count",
                kind="worker",
                input=sample,
                output=expected,
            ),
        )
        node, token = self.register("counter", tool["key"])
        wildcard = api.WorkspaceTest.node(self, "wildcard")
        self.worker(*wildcard, "heartbeat", keys=[tool["key"]])
        template = self.act(
            "template.create",
            dict(name="统计投稿", key=tool["key"], input=tool["input"]),
        )
        self.act(
            "quality.publish",
            dict(
                key=tool["key"],
                name="统计样文",
                base=0,
                enabled=True,
                manual="",
                rules=[
                    dict(source="output", path=k, op="eq", value=v)
                    for k, v in expected.items()
                ],
                example_input=sample,
                example_output=expected,
                example_seconds=1,
            ),
        )
        headers = {"Authorization": "Bearer " + token}

        def control(path, body):
            # Exercise the actual HTTP handlers and temporary SQLite transaction.
            resp = self.app.test_client().post(path, headers=headers, json=body)
            self.assertEqual(resp.status_code, 200)
            return resp.json

        created = self.act("task.create", dict(name="首篇", template=template["id"]))
        self.assertEqual(created["input"], sample)
        self.assertEqual(created["key"], tool["key"])
        self.assertEqual(self.worker(*wildcard, "claim", keys=[tool["key"]]), {})
        result = text_worker.step(control, node)
        self.assertEqual(result["id"], created["id"])
        self.assertEqual(result["output"], expected)
        self.assertEqual(result["status"], "success")
        state = self.state()
        report = next(r for r in state["evaluations"] if r["task"] == created["id"])
        self.assertEqual((report["decision"], report["passed"]), ("pass", 2))
        worker = next(r for r in state["servers"] if r["id"] == node)
        self.assertEqual(worker["reported_keys"], ["text.count"])
        self.assertEqual(text_worker.step(control, node), {})

    def test_counter_rejects_unsupported_parameter_shapes(self):
        for params in (None, {}, {"text": 1}, {"text": "ok", "path": "extra"}):
            with self.subTest(params=params), self.assertRaises(ValueError):
                text_worker.count_text(params)

    def test_text_count_routing_and_acceptance(self):
        self.live()
        cpu = self.register("counter", "text.count")
        other = self.register("extractor", "pdf.extract")
        sample = {"text": "你好\n\nAI"}
        expected = {"nonempty_lines": 2, "characters": 6}  # Includes both newlines.
        spec = {
            "key": "text.count",
            "name": "Text count fixture",
            "base": 0,
            "enabled": True,
            "manual": "",
            "rules": [
                dict(source="output", path=k, op="eq", value=v)
                for k, v in expected.items()
            ],
            "example_input": sample,
            "example_output": expected,
            "example_seconds": 1,
        }
        self.act("quality.publish", spec)

        request = dict(name="Count", key="text.count", input=sample)
        for decision in ("pass", "fail"):
            with self.subTest(decision=decision):
                task = self.act("task.create", request)
                self.assertEqual(self.worker(*other, "claim"), {})
                job = self.worker(*cpu, "claim")
                self.assertEqual(job["id"], task["id"])
                self.assertEqual(job["quality_version"], 1)

                text = job["input"]["text"]
                output = {
                    "nonempty_lines": sum(bool(s.strip()) for s in text.splitlines()),
                    "characters": len(text),
                }
                self.assertEqual(output, expected)
                if decision == "fail":
                    output["characters"] -= 1  # Simulate a tool returning a bad count.
                result = self.worker(
                    *cpu,
                    "report",
                    task=job["id"],
                    attempt=job["attempt"],
                    progress=100,
                    status="success",
                    output=output,
                )
                self.assertEqual(result["status"], "success")
                rows = self.state()["evaluations"]
                row = next(r for r in rows if r["task"] == job["id"])
                self.assertEqual(row["decision"], decision)
                self.assertEqual(row["passed"], 2 if decision == "pass" else 1)
