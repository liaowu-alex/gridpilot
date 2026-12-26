"""Offline HTTP integration tests using real Flask sessions and temporary SQLite."""

import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from app import create_app


def demo_credentials(database):
    """Only used with this suite's disposable, per-test database directories."""
    path = Path(database).with_name("demo-accounts.txt")
    rows = path.read_text(encoding="utf-8").splitlines()[1:]
    return {
        user: (email, password)
        for user, email, password in (r.split("\t") for r in rows)
    }


def demo_login(client, database, username="ops_admin"):
    _, password = demo_credentials(database)[username]
    response = client.post(
        "/api/auth/login",
        headers={"X-CSRF-Token": client.get("/api/state").json["csrf"]},
        json={"username": username, "password": password},
    )
    if response.status_code != 200:
        raise AssertionError(f"Demo login failed with HTTP {response.status_code}")


def account(name, role="viewer"):
    return dict(
        username=name,
        email=name + "@example.test",
        password="local-only-test-pass",
        role=role,
    )


class WorkspaceTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.database = str(Path(temp.name) / "test.sqlite3")
        self.now = int(time.time())
        # Keep Flask's session clock real. Only the workspace API sees simulated time.
        clock = patch("app.time", SimpleNamespace(time=lambda: self.now))
        clock.start()
        self.addCleanup(clock.stop)

    def start(self, demo=False):
        self.app = create_app(dict(TESTING=True, DEMO=demo, DATABASE=self.database))
        self.client = self.app.test_client()
        if demo:
            demo_login(self.client, self.database)

    def state(self, client=None):
        res = (client or self.client).get("/api/state")
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.json["ok"])
        self.assertEqual(res.headers.get("Cache-Control"), "no-store")
        return res.json

    def post(self, path, data, status=200, *, client=None, csrf=None):
        client = client or self.client
        headers = {"X-CSRF-Token": self.state(client)["csrf"] if csrf is None else csrf}
        res = client.post("/api/" + path, json=data, headers=headers)
        self.assertEqual(res.status_code, status, path)
        self.assertEqual(res.json["ok"], status == 200, path)
        return res.json

    def act(self, action, data=None, status=200, **kwargs):
        return self.post("action/" + action, data or {}, status, **kwargs).get("result")

    def live(self):
        self.start()
        self.post("auth/setup", account("admin"))

    def worker(self, node, token, verb, expected=200, **body):
        headers = {"Authorization": "Bearer " + token} if token else {}
        # Each worker request is stateless, independent of the admin's cookies.
        res = self.app.test_client().post(
            "/api/worker/" + verb, headers=headers, json={"id": node, **body}
        )
        self.assertEqual(res.status_code, expected, verb)
        self.assertEqual(res.json["ok"], expected == 200)
        return res.json.get("result")

    def node(self, name="gpu1"):
        node = self.act(
            "server.create", dict(name=name, host=name + ".example.test:8188")
        )
        token = self.act("token.issue", {"id": node["id"]})["token"]
        return node["id"], token

    def test_demo_playback_reset_and_mode_isolation(self):
        self.start(demo=True)
        first = self.state()
        self.assertTrue(first["demo"])
        self.assertTrue(first["servers"] and first["tasks"] and first["templates"])
        self.assertEqual(first["me"]["role"], "admin")
        node = first["servers"][0]["id"]
        self.post("auth/setup", account("other"), 403)
        self.act("token.issue", {"id": node}, 403)
        self.worker(node, None, "heartbeat", 403)
        task = self.act("task.create", dict(name="流程测试", key="txt2img", held=True))
        self.now += 10
        self.assertEqual(self.state()["tasks"][0]["status"], "queued")
        self.act("task.update", {"id": task["id"], "held": False})
        self.now += 10
        self.assertEqual(self.state()["tasks"][0]["status"], "running")
        self.now += 30
        self.assertGreater(self.state()["tasks"][0]["progress"], 0)
        self.now += 30
        result = self.state()["tasks"][0]
        self.assertEqual(result["status"], "success")
        self.assertTrue(result["output"]["simulated"])
        self.act("demo.reset")
        self.assertNotIn(task["id"], [t["id"] for t in self.state()["tasks"]])
        with self.assertRaises(RuntimeError):
            create_app(dict(TESTING=True, DEMO=False, DATABASE=self.database))

    def test_setup_csrf_and_logout(self):
        self.start()
        first = self.state()
        self.assertTrue(first["setup"] and first["login"])
        page = self.client.get("/admin/servers")
        self.assertEqual(page.status_code, 200)
        self.assertIn(first["csrf"], page.get_data(as_text=True))
        owner = account("admin")
        missing = self.client.post("/api/auth/setup", json=owner)
        self.assertEqual(missing.status_code, 403)
        self.post("auth/setup", owner | {"password": "short"}, 400)
        self.act("task.create", {}, 401)
        auth = self.post("auth/setup", owner)
        self.assertNotEqual(first["csrf"], auth["csrf"])
        self.assertEqual(self.state()["me"]["role"], "admin")
        self.post("auth/setup", account("other"), 403)
        self.act("task.create", {}, 403, csrf=first["csrf"])
        self.assertEqual(self.state()["tasks"], [])
        self.post("auth/logout", {})
        guest = self.state()
        self.assertTrue(guest["login"])
        self.assertFalse(guest["setup"])
        self.assertNotIn("users", guest)
        self.post("auth/login", owner)
        self.assertEqual(self.state()["me"]["username"], "admin")

    def test_login_accepts_username_or_email_in_live_workspace(self):
        self.live()
        owner = account("admin")
        for field in ("username", "email"):
            self.post("auth/logout", {})
            self.post(
                "auth/login",
                {field: owner["email"].upper(), "password": owner["password"]},
            )
            self.assertEqual(self.state()["me"]["username"], owner["username"])

    def test_old_admin_session_requires_password_again_in_both_workspaces(self):
        self.live()
        for demo in (False, True):
            with self.subTest(demo=demo):
                if demo:
                    self.database += ".demo"
                    self.start(True)
                with self.client.session_transaction() as session:
                    session.pop("password_login", None)
                self.assertEqual(
                    self.client.get("/api/auth/status").json, {"login": True}
                )
                self.assertTrue(self.state()["login"])
                self.act("member.create", {}, 401)
                if demo:
                    demo_login(self.client, self.database)
                else:
                    self.post("auth/login", account("admin"))
                self.assertEqual(self.state()["me"]["role"], "admin")

    def test_roles_and_membership_changes_invalidate_sessions(self):
        self.live()
        self.node()
        person = account("reader")
        uid = self.act("member.create", person)["id"]
        self.act("member.create", person, 409)
        self.assertEqual(len(self.state()["users"]), 2)
        self.act("member.update", dict(id=self.state()["me"]["id"], active=False), 400)
        client = self.app.test_client()
        self.post("auth/login", person, client=client)
        view = self.state(client)
        self.assertEqual((view["users"], view["workers"]), ([], {}))
        self.assertNotIn("password_hash", view["me"])
        task = dict(name="任务", key="txt2img")
        self.act("task.create", task, 403, client=client)
        self.act("member.update", dict(id=uid, role="operator"))
        self.assertTrue(self.state(client)["login"])
        self.post("auth/login", person, client=client)
        result = self.act("task.create", task, client=client)
        self.assertEqual(result["owner"], "reader")
        for op in ("member.create", "server.create", "token.issue", "template.create"):
            self.act(op, {}, 403, client=client)
        self.act("member.update", dict(id=uid, active=False))
        self.act("task.cancel", {"id": result["id"]}, 401, client=client)
        self.assertEqual(self.state()["tasks"][0]["status"], "queued")

    def test_profile_change_keeps_only_current_session(self):
        self.live()
        other = self.app.test_client()
        self.post("auth/login", account("admin"), client=other)
        edit = dict(
            current=account("admin")["password"],
            email="new@example.test",
            password="updated-local-test-pass",
        )
        self.act("account.update", edit)
        self.assertEqual(self.state()["me"]["email"], edit["email"])
        self.assertTrue(self.state(other)["login"])
        self.post(
            "auth/login",
            dict(username="admin", password=edit["password"]),
            client=other,
        )
        self.assertEqual(self.state(other)["me"]["role"], "admin")

    def test_token_scope_rotation_and_revocation(self):
        self.live()
        node, token = self.node()
        other, _ = self.node("gpu2")
        self.worker(node, None, "heartbeat", 403)
        self.worker(other, token, "heartbeat", 403)
        self.worker(node, token, "heartbeat", cpu=35)
        fresh = self.act("token.issue", {"id": node})["token"]
        self.assertNotEqual(fresh, token)
        self.worker(node, token, "heartbeat", 403)
        self.worker(node, fresh, "heartbeat")
        state = self.state()
        self.assertNotIn(fresh, str(state))
        self.assertIn(node, state["workers"])
        self.act("token.revoke", {"id": node})
        self.worker(node, fresh, "claim", 403)
        self.assertNotIn(node, self.state()["workers"])
        self.act("server.delete", {"id": other})
        self.assertNotIn(other, self.state()["workers"])

    def test_worker_lifecycle_and_persistence_after_restart(self):
        self.live()
        node, token = self.node()
        template = self.act(
            "template.create", dict(name="图像", key="image", input={"seed": 42})
        )
        task = self.act(
            "task.create", dict(name="沙漠", template=template["id"], server=node)
        )
        self.worker(node, token, "heartbeat", memory=12.5, usage=None)
        work = self.worker(node, token, "claim")
        self.assertEqual((work["id"], work["input"]), (task["id"], {"seed": 42}))
        job = dict(task=work["id"], attempt=work["attempt"])
        self.worker(node, token, "report", **job, progress=60, status="running")
        self.assertEqual(self.state()["tasks"][0]["progress"], 60)
        self.worker(
            node,
            token,
            "report",
            **job,
            progress=100,
            status="success",
            output={"files": ["a.png"]},
        )
        self.assertEqual(self.worker(node, token, "claim"), {})
        self.start()
        self.post("auth/login", account("admin"))
        state = self.state()
        result = state["tasks"][0]
        self.assertEqual(
            (result["status"], result["output"]), ("success", {"files": ["a.png"]})
        )
        self.assertEqual(state["servers"][0]["memory"], 12.5)
        self.assertTrue(any(e["target"] == task["id"] for e in state["events"]))

    def test_two_workers_cannot_claim_the_same_job(self):
        self.live()
        nodes = [self.node(name) for name in ("first", "second")]
        for node, token in nodes:
            self.worker(node, token, "heartbeat")
        task = self.act("task.create", dict(name="只有一份", key="image"))
        with ThreadPoolExecutor(max_workers=2) as pool:
            calls = [
                pool.submit(self.worker, node, token, "claim") for node, token in nodes
            ]
            claimed = [r for call in calls if (r := call.result())]
        self.assertEqual([r["id"] for r in claimed], [task["id"]])
        self.assertEqual(self.state()["tasks"][0]["server"], claimed[0]["server"])

    def test_timeout_alert_and_retry_ignore_old_attempt(self):
        self.live()
        node, token = self.node()
        self.worker(node, token, "heartbeat")
        task = self.act("task.create", dict(name="超时测试", key="txt2img"))
        self.worker(node, token, "claim")
        self.now += 91
        state = self.state()
        self.assertFalse(state["servers"][0]["online"])
        self.assertEqual(state["tasks"][0]["status"], "failed")
        alert = f"fail:{task['id']}:1"
        self.act("alert.ack", {"id": alert})
        self.assertEqual(self.state()["acks"][alert]["actor"], "admin")
        self.act("task.retry", {"id": task["id"]})
        self.worker(node, token, "heartbeat")
        self.assertEqual(self.worker(node, token, "claim")["attempt"], 2)
        self.worker(
            node,
            token,
            "report",
            400,
            attempt=1,
            task=task["id"],
            status="success",
            progress=100,
        )
        self.assertEqual(self.state()["tasks"][0]["status"], "running")

    def test_failed_batch_leaves_work_and_audit_history_unchanged(self):
        self.live()
        ids = [
            self.act("task.create", dict(name=name, key="image"))["id"]
            for name in ("A", "B")
        ]
        self.act("task.cancel", {"id": ids[1]})
        before = self.state()
        self.act("task.batch", dict(action="cancel", ids=ids), 400)
        after = self.state()
        for field in ("tasks", "events"):
            self.assertEqual(before[field], after[field])
        self.assertEqual(self.act("task.cancel", {"id": ids[0]})["status"], "cancelled")

    def test_member_insert_is_rolled_back_if_audit_fails(self):
        self.live()
        before = self.state()
        member = account("newmember")
        # Fail after the SQL insert. A validation-only failure would not exercise rollback.
        with patch("app.ops.log", side_effect=ValueError("模拟日志写入失败")) as log:
            self.act("member.create", member, 400)
            log.assert_called_once()
        after = self.state()
        self.assertEqual(after["users"], before["users"])
        self.assertEqual(after["events"], before["events"])
        self.act("member.create", member)
        self.assertEqual(len(self.state()["users"]), 2)
