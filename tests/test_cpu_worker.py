"""Offline example of a custom CPU tool using the worker API and JSON results."""

import unittest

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
