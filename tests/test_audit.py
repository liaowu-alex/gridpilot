"""Administrative history, with real sessions and disposable SQLite workspaces."""

import unittest
from contextlib import closing
from urllib.parse import quote

from app import access, ops, store

if __package__:
    from . import test_api as api
    from . import test_media as media
    from . import test_quality_flow as flow
else:
    import test_api as api
    import test_media as media
    import test_quality_flow as flow


class AuditTest(unittest.TestCase):
    setUp = api.WorkspaceTest.setUp
    start = api.WorkspaceTest.start
    live = api.WorkspaceTest.live
    state = api.WorkspaceTest.state
    post = api.WorkspaceTest.post
    act = api.WorkspaceTest.act
    node = api.WorkspaceTest.node
    worker = api.WorkspaceTest.worker
    ready = flow.QualityFlowTest.ready
    submit = flow.QualityFlowTest.submit
    claim = flow.QualityFlowTest.claim
    report = flow.QualityFlowTest.report
    upload = media.MediaTest.upload

    def history(self, **params):
        response = self.client.get("/api/audit", query_string=params)
        self.assertEqual(response.status_code, 200, response.data[:200])
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        return response.json["result"]

    def change(self, action, data, reason, status=200):
        response = self.client.post(
            "/api/action/" + action,
            headers={
                "X-CSRF-Token": self.state()["csrf"],
                "X-Change-Reason": quote(reason, safe=""),
            },
            json=data,
        )
        self.assertEqual(response.status_code, status)
        return self.history(action=action)["items"][0]

    def test_effective_grants_and_explicit_reason_survive_restart(self):
        self.live()
        uid = self.act("member.create", api.account("Jules"))["id"]
        why = "本周代班 + 排队调度 / 仅限 1 周"
        row = self.change(
            "member.update", {"id": uid, "permissions": ["tasks.write"]}, why
        )
        self.assertEqual((row["actor_id"], row["actor"]), (1, "admin"))
        self.assertEqual((row["reason_source"], row["reason"]), ("user", why))
        self.assertEqual(row["target"], f"Jules (#{uid})")
        self.assertEqual(row["before"]["permissions"], access.ROLES["viewer"])
        self.assertEqual(row["after"]["permissions"], access.expand("tasks.write"))
        self.assertTrue(row["after"]["custom"])
        self.assertIn("新增 tasks.write", row["result"])
        self.assertIn("quality.read", row["result"])
        self.act("member.update", {"id": uid, "active": False})
        self.start()
        self.post("auth/login", api.account("admin"))
        more, same = self.history(action="member.update")["items"]
        self.assertEqual(same, row)
        self.assertEqual(more["before"], same["after"])
        self.assertFalse(more["after"]["active"])
        self.assertEqual(more["reason_source"], "system")
        self.assertIn("账号状态", more["reason"])
        self.assertEqual(self.history(q="代班")["items"], [same])
        self.assertEqual(self.history(q="jules")["total"], 3)

    def test_admin_gate_failures_and_pagination(self):
        self.live()
        client = self.app.test_client()
        self.assertEqual(client.get("/api/audit").status_code, 401)
        viewer = api.account("reader")
        uid = self.act("member.create", viewer | {"permissions": ["events.read"]})["id"]
        self.post("auth/login", viewer, client=client)
        self.assertEqual(client.get("/api/audit").status_code, 403)
        self.act("member.update", {"id": 1, "role": "viewer"}, 403, client=client)
        self.assertNotIn("audit_log", self.state(client))
        self.act("member.update", {"id": uid, "active": False})
        self.assertEqual(client.get("/api/audit").status_code, 401)
        self.act("task.create", {}, 401, client=client)
        self.act("member.create", viewer, 409)
        self.act("member.password", {"id": uid}, 403, csrf="stale")
        self.act("template.create", {"name": "a" * 600000}, 413)
        page = self.history(status="failed", limit=2)
        self.assertEqual(page["total"], 5)
        self.assertTrue(page["more"])
        rest = self.history(status="failed", limit=3, offset=2)
        self.assertFalse(rest["more"])
        rows = page["items"] + rest["items"]
        self.assertEqual([row["code"] for row in rows], [413, 403, 409, 401, 403])
        self.assertEqual(rows[-1]["actor"], "reader")
        for row in rows:
            self.assertFalse(row["before"] or row["after"])
            self.assertTrue(row["result"])
        self.assertEqual(self.history(q="%")["total"], 0)
        for bad in (
            "limit=0",
            "limit=101",
            "offset=-1",
            "offset=abc",
            "status=no",
            "action=bad",
        ):
            self.assertEqual(self.client.get("/api/audit?" + bad).status_code, 400)

    def test_rollback_and_batch_snapshots_are_atomic(self):
        self.live()
        with self.app.app_context(), closing(store.connect()) as con:
            con.executescript("""
                CREATE TRIGGER reject_success BEFORE INSERT ON audit_log
                WHEN NEW.status='success' AND NEW.action='member.create'
                BEGIN SELECT RAISE(ABORT,'simulated error'); END;
            """)
        self.act("member.create", api.account("rolledback"), 409)
        self.assertEqual(len(self.state()["users"]), 1)
        self.assertEqual(
            self.history(action="member.create")["items"][0]["status"], "failed"
        )
        ids = [
            self.act("task.create", {"name": n, "key": "draw"})["id"]
            for n in ("A", "B")
        ]
        self.act("task.batch", {"action": "update", "ids": ids, "held": True})
        self.act("task.cancel", {"id": ids[1]})
        self.change("task.batch", {"action": "cancel", "ids": ids}, "终止重复派发", 400)
        failed, ok = self.history(action="task.batch")["items"]
        self.assertEqual(
            (failed["status"], failed["reason"]), ("failed", "终止重复派发")
        )
        self.assertEqual(set(ok["before"]), set(ids))
        for ident in ids:
            self.assertFalse(ok["before"][ident]["held"])
            self.assertTrue(ok["after"][ident]["held"])
        self.assertEqual(self.state()["tasks"][1]["status"], "queued")
        self.assertEqual(self.history(action="task.create")["total"], 2)

    def test_sensitive_edits_retain_field_names_without_raw_values(self):
        self.live()
        template = self.act("template.create", {"name": "示例", "key": "draw"})
        row = self.change(
            "template.update",
            {"id": template["id"], "name": "示例", "input": {"prompt": "private-text"}},
            "逐步调整细节",
        )
        self.assertIn("输入参数", row["result"])
        self.assertNotIn("名称", row["result"])
        self.assertNotIn("private-text", str(row))
        account = api.account("admin")
        row = self.change(
            "account.update",
            {"current": account["password"], "email": "edited@example.test"},
            "迁移联系地址",
        )
        self.assertEqual(row["result"], "已更新邮箱")
        self.assertNotIn("edited@example.test", str(row))

    def test_private_values_are_excluded_from_sqlite_history(self):
        self.live()
        member = api.account("owner")
        uid = self.act("member.create", member)["id"]
        new = "audit-private-credential"
        self.change("member.password", {"id": uid, "password": new}, new)
        self.act(
            "account.update",
            {"current": member["password"], "email": "internal@example.test"},
        )
        node, token = self.node()
        self.act("token.revoke", {"id": node})
        self.act("server.update", {"id": node, "slots": 4})
        self.act("server.delete", {"id": node})
        template = self.act(
            "template.create",
            {
                "name": "公司内用",
                "description": "private-description",
                "key": "draw",
                "input": {"prompt": "private-input"},
            },
        )
        self.change(
            "template.update",
            {"id": template["id"], "enabled": False},
            "Bearer " + token,
        )
        self.act("template.delete", {"id": template["id"]})
        self.assertEqual(
            self.history(action="server.update")["items"][0]["after"]["slots"], 4
        )
        self.assertFalse(
            self.history(action="template.update")["items"][0]["after"]["enabled"]
        )
        with self.app.app_context(), closing(store.connect()) as con:
            raw = str([dict(row) for row in con.execute("SELECT * FROM audit_log")])
            hashed = con.execute(
                "SELECT password_hash FROM accounts WHERE id=?", (uid,)
            ).fetchone()[0]
        for secret in (
            new,
            member["password"],
            hashed,
            "@example.test",
            token,
            "private-input",
            "private-description",
            "gpu1.example.test",
            self.state()["csrf"],
        ):
            self.assertNotIn(secret, raw)

    def test_quality_media_and_replay_without_preview_or_worker_noise(self):
        self.ready()
        spec = {"key": "txt2img", "name": "内部检查", "manual": "只校对本轮图片"}
        self.act("quality.preview", spec)
        self.act("quality.publish", spec)
        task = self.submit()
        self.claim(task)
        self.report(task)
        review = self.state()["evaluations"][0]
        self.assertEqual(self.upload(review, name="internal-only.png").status_code, 200)
        self.assertEqual(self.upload(review).status_code, 400)
        self.act(
            "quality.review", {"id": review["id"], "passed": True, "note": "清晰度达标"}
        )
        report = self.post("lab/run", {"demo": True})["result"]
        self.post("lab/run", {"dataset": "sealed-dataset"}, 400)
        rows = self.history()["items"]
        self.assertEqual(
            [r["action"] for r in rows],
            [
                "lab.run",
                "lab.run",
                "quality.review",
                "media.bind",
                "media.bind",
                "task.create",
                "quality.publish",
                "token.issue",
                "server.create",
                "auth.setup",
            ],
        )
        self.assertEqual(rows[1]["target"], report["id"])
        self.assertIn(report["verdict"], rows[1]["result"])
        self.assertEqual(
            (rows[2]["reason_source"], rows[2]["reason"]), ("review", "清晰度达标")
        )
        self.assertEqual(
            (rows[2]["before"]["decision"], rows[2]["after"]["decision"]),
            ("review", "pass"),
        )
        for text in ("internal-only.png", "sealed-dataset", "白桦林", "只校对本轮图片"):
            self.assertNotIn(text, str(rows))

    def test_demo_reset_and_event_rotation_do_not_delete_audit_history(self):
        self.start(True)
        self.act("task.create", {"name": "临时任务", "key": "draw"})
        first = self.history()["items"][0]
        with self.app.app_context(), store.transaction() as (_, state):
            for i in range(2001):
                ops.log(state, "系统", "任务完成", i, "测试", self.now)
            self.assertEqual(len(state["events"]), 2000)
        self.act("demo.reset")
        reset, same = self.history()["items"]
        self.assertEqual(reset["action"], "demo.reset")
        self.assertEqual(same, first)
