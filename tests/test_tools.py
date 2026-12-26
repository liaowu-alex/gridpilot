"""T-014: isolated workspace migrations, tool lifecycle, dispatch and audit."""

import unittest

from app import access, store

if __package__:
    from . import test_access as users
    from . import test_api as api
    from . import test_audit as audit
else:
    import test_access as users
    import test_api as api
    import test_audit as audit


def counter(**override):
    return dict(
        key="text.count",
        name="文本统计",
        kind="worker",
        description="统计字符",
        input={"text": "你好"},
        output={"characters": 2},
        enabled=True,
    ) | override


class ToolTest(unittest.TestCase):
    setUp = api.WorkspaceTest.setUp
    start = api.WorkspaceTest.start
    live = api.WorkspaceTest.live
    state = api.WorkspaceTest.state
    post = api.WorkspaceTest.post
    act = api.WorkspaceTest.act
    worker = api.WorkspaceTest.worker
    node = api.WorkspaceTest.node
    change = audit.AuditTest.change
    history = audit.AuditTest.history
    member = users.AccessTest.member

    def test_register_validate_reopen_and_isolate(self):
        self.live()
        self.assertFalse(self.state()["tools_managed"])
        self.assertEqual(self.state()["tools"], [])
        for invalid in (
            {"key": ""},
            {"key": "not a key"},
            {"key": "a" * 129},
            {"kind": "shell"},
            {"input": []},
            {"output": "invalid"},
            {"enabled": 1},
            {"legacy": True},
            {"command": "forbidden"},
        ):
            self.act("tool.create", counter(**invalid), 400)
        self.assertFalse(self.state()["tools_managed"])
        actual = self.act("tool.create", counter())
        self.assertEqual(actual, dict(counter(), id=actual["id"], legacy=False))
        self.act("tool.create", counter(), 400)
        self.act("tool.update", {"id": actual["id"], "key": "other"}, 400)
        self.act("tool.delete", {"id": actual["id"]}, 400)
        self.start()
        self.post("auth/login", api.account("admin"))
        self.assertEqual(self.state()["tools"], [actual])
        self.assertTrue(self.state()["tools_managed"])
        self.database += ".other"
        self.live()
        self.assertEqual(self.state()["tools"], [])

    def test_template_defaults_and_task_snapshot(self):
        self.live()
        tool = self.act("tool.create", counter())
        template = self.act("template.create", {"name": "统计", "key": tool["key"]})
        self.assertEqual(template["input"], tool["input"])
        replacement = {"text": "你好\n\nAI"}
        self.act("template.update", {"id": template["id"], "input": replacement})
        self.assertEqual(self.state()["tools"], [tool])
        req = dict(name="统计样本", template=template["id"])
        first, second = [self.act("task.create", req) for _ in range(2)]
        single = self.act("task.create", {"name": "自定义", "key": tool["key"]})
        self.assertEqual(single["input"], tool["input"])
        self.assertEqual(first["input"], replacement)
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(first["key"], second["key"])
        self.act("tool.update", {"id": tool["id"], "input": {"text": "新默认值"}})
        self.assertEqual(self.state()["tasks"][0]["input"], tool["input"])
        self.assertEqual(self.state()["templates"][0]["input"], replacement)
        self.act("tool.create", counter(name="不同工具", key="other"))
        self.act("task.create", req | {"key": "other"}, 400)
        self.act("task.create", {"key": "typo", "name": "未知"}, 400)
        self.act("template.create", {"key": "typo", "name": "未知"}, 400)
        self.act(
            "task.create",
            dict(
                name="批量",
                key=tool["key"],
                children=[{"name": "正常"}, {"name": "无效", "key": "typo"}],
            ),
            400,
        )
        self.assertEqual(len(self.state()["tasks"]), 3)
        self.assertFalse(self.state()["groups"])

    def test_node_binding_disable_drain_and_retry(self):
        self.live()
        tool = self.act("tool.create", counter())
        key = tool["key"]
        template = self.act("template.create", {"name": "统计", "key": key})
        node, token = self.node()
        self.worker(node, token, "heartbeat")
        task = dict(name="已排队", template=template["id"], server=node)
        self.act("task.create", task, 400)
        self.act(
            "server.update", dict(id=node, capabilities=[{"name": "unknown"}]), 400
        )
        binding = dict(id=node, capabilities=[{"name": key}])
        self.act("server.update", binding)
        queued = self.act("task.create", task)
        self.act("server.update", dict(id=node, capabilities=[]), 400)
        self.act("tool.update", {"id": tool["id"], "enabled": False})
        self.act("template.create", {"name": "未启用", "key": key}, 400)
        self.act("task.create", task, 400)
        self.act("task.create", {"name": "未启用", "key": key}, 400)
        self.act("server.update", binding | {"slots": 2})
        self.act("template.update", {"id": template["id"], "enabled": False})
        self.act("template.update", {"id": template["id"], "enabled": True}, 400)
        job = self.worker(node, token, "claim")
        self.assertEqual(job["id"], queued["id"])
        self.worker(
            node, token, "report", task=job["id"], attempt=1, status="failed", progress=5
        )
        self.act("task.retry", {"id": job["id"]}, 400)
        self.act("tool.update", {"id": tool["id"], "enabled": True})
        self.act("task.retry", {"id": job["id"]})
        retry = self.worker(node, token, "claim")
        self.assertEqual((retry["attempt"], retry["id"]), (2, job["id"]))
        self.assertEqual(self.state()["evaluations"][0]["attempt"], 1)

    def test_upgrade_hides_server_keys_and_does_not_copy_inputs(self):
        self.live()
        self.act(
            "template.create",
            {"key": "old", "name": "legacy", "input": {"note": "private-input"}},
        )
        old = self.act("task.create", dict(name="legacy", key="old"))
        node, token = self.node()
        self.act("server.update", dict(id=node, capabilities=[{"name": "server-only"}]))
        self.worker(node, token, "heartbeat")
        # Reopen a pre-registry workspace, preserving existing users and tasks.
        with self.app.app_context(), store.transaction() as (_, state):
            del state["tools"]
        self.start()
        self.post("auth/login", api.account("admin"))
        first = self.state()
        self.assertFalse(first["tools_managed"])
        tools = {t["key"]: t for t in first["tools"]}
        self.assertEqual(set(tools), {"old", "server-only"})
        self.assertTrue(all(t["legacy"] for t in first["tools"]))
        self.assertNotIn("private-input", str(tools))
        self.assertEqual(first["tasks"][0]["id"], old["id"])
        _, designer = self.member("designer", "designer")
        _, editor = self.member("editor", "viewer", permissions=["tools.write"])
        hidden = tools["server-only"]
        self.assertNotIn("server-only", str(self.state(designer)))
        self.act(
            "template.create",
            {"key": "server-only", "name": "hidden"},
            400,
            client=designer,
        )
        self.act(
            "tool.update", {"id": hidden["id"], "name": "隐式授权"}, 400, client=editor
        )
        self.act("tool.create", counter())
        self.act(
            "template.create",
            {"key": " server-only ", "name": "hidden"},
            400,
            client=designer,
        )
        self.act("template.create", dict(name="老模板", key="old"), client=designer)
        self.act("server.update", dict(id=node, capabilities=[]))
        self.assertEqual(self.worker(node, token, "claim")["id"], old["id"])
        pinned = self.act("task.create", dict(name="旧任务", key="old", server=node))
        self.act("tool.update", {"id": tools["old"]["id"], "enabled": False}, 400)
        self.act("task.update", dict(id=pinned["id"], server=None))
        self.act("tool.update", {"id": tools["old"]["id"], "enabled": False})
        adopted = self.act("tool.update", {"id": hidden["id"], "name": "公开工具"})
        self.assertFalse(adopted["legacy"])
        self.assertIn(adopted, self.state(designer)["tools"])
        self.act("task.create", dict(name="新任务", key=adopted["key"], server=node), 400)

    def test_tool_permissions_and_redacted_history(self):
        self.live()
        _, admin_ops = self.member("devops", "ops")
        _, designer = self.member("designer", "designer")
        _, viewer = self.member("limited", "viewer", permissions=["servers.read"])
        secret = "do-not-log-sample"
        tool = self.act("tool.create", counter(input={"text": secret}), client=admin_ops)
        self.assertIn(tool, self.state(designer)["tools"])
        self.assertEqual(self.state(viewer)["tools"], [])
        self.assertNotIn("tools.read", self.state(viewer)["me"]["permissions"])
        self.assertIn("tools.read", access.expand("quality.publish"))
        self.assertIn("tools.read", access.expand("servers.write"))
        self.act("tool.create", counter(key="forbidden"), 403, client=designer)
        self.act("tool.update", dict(id=tool["id"], enabled=False), 403, client=viewer)
        change = self.change(
            "tool.update",
            {"id": tool["id"], "enabled": False, "output": {"example": secret}},
            "暂停接收新任务",
        )
        self.assertEqual(change["reason"], "暂停接收新任务")
        self.assertTrue(change["before"]["enabled"])
        self.assertFalse(change["after"]["enabled"])
        self.assertIn("输出样例", change["result"])
        self.assertNotIn(secret, str(self.history()))
        failed = self.history(action="tool.update", status="failed")["items"][0]
        self.assertEqual((failed["code"], failed["before"]), (403, {}))

    def test_demo_fixtures_are_safe_and_repeatable(self):
        self.start(demo=True)
        result = self.state()
        self.assertFalse(result["tools_managed"])
        examples = {t["key"]: t for t in result["tools"]}
        self.assertEqual(len(examples), 7)
        for template in result["templates"]:
            tool = examples[template["key"]]
            self.assertEqual(tool["input"], template["input"])
            self.assertEqual(tool["name"], template["name"])
            self.assertTrue(tool["legacy"])
            self.assertTrue(tool["output"]["files"])
        self.act("tool.update", {"id": examples["txt2img"]["id"], "name": "新工具"})
        self.assertTrue(self.state()["tools_managed"])
        self.act("demo.reset")
        self.assertEqual(self.state()["tools"], result["tools"])
