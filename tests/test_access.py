"""T-005 · Real Flask sessions in isolated live and gated demo workspaces."""

import unittest
from contextlib import closing

from app import create_app, store

if __package__:
    from . import test_api as api
    from . import test_media as media
else:
    import test_api as api
    import test_media as media


class AccessTest(unittest.TestCase):
    setUp = api.WorkspaceTest.setUp
    start = api.WorkspaceTest.start
    live = api.WorkspaceTest.live
    state = api.WorkspaceTest.state
    post = api.WorkspaceTest.post
    act = api.WorkspaceTest.act
    node = api.WorkspaceTest.node
    worker = api.WorkspaceTest.worker
    upload = media.MediaTest.upload

    def member(self, name, role, **overrides):
        data = api.account(name, role)
        uid = self.act("member.create", data | overrides)["id"]
        client = self.app.test_client()
        self.post("auth/login", data, client=client)
        return uid, client

    def test_status_is_minimal_read_only_and_rechecks_current_session(self):
        def status(client):
            response = client.get("/api/auth/status")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers["Cache-Control"], "no-store")
            self.assertNotIn("Set-Cookie", response.headers)
            return response.json

        self.live()
        self.assertEqual(status(self.app.test_client()), {"login": True})
        uid, client = self.member("member1", "viewer", permissions=["servers.read"])
        self.assertEqual(
            status(client),
            {"id": uid, "role": "viewer", "permissions": ["servers.read"]},
        )
        self.act("member.update", {"id": uid, "active": False})
        self.assertEqual(status(client), {"login": True})
        self.database += ".demo"
        self.app = create_app(
            {
                "TESTING": True,
                "DEMO": True,
                "DATABASE": self.database,
            }
        )
        self.client = self.app.test_client()
        self.assertEqual(status(self.client), {"login": True})
        api.demo_login(self.client, self.database, "林溪")
        member_id = self.state()["me"]["id"]
        with self.app.app_context(), closing(store.connect()) as db:
            before = db.execute("PRAGMA data_version").fetchone()[0]
            self.now += 600
            self.assertEqual(
                status(self.client),
                {
                    "id": member_id,
                    "role": "designer",
                    "permissions": [
                        "assets.read", "assets.write", "templates.read",
                        "templates.write", "tools.read",
                    ],
                },
            )
            self.assertEqual(before, db.execute("PRAGMA data_version").fetchone()[0])
        self.post("auth/logout", {})
        self.assertEqual(status(self.client), {"login": True})

    def test_defaults_and_demo_gate(self):
        self.app = create_app({"DATABASE": self.database})
        self.client = self.app.test_client()
        first = self.state()
        self.assertTrue(first["login"] and first["setup"])
        self.assertFalse(first["demo"])
        self.post("auth/demo", {"role": "admin"}, 403)
        self.app = create_app(
            {"DEMO": True, "DEMO_GATE": False, "DATABASE": self.database + ".demo"}
        )
        self.client = self.app.test_client()
        first = self.state()
        self.assertTrue(first["demo"] and first["login"])
        self.assertFalse(first["setup"])
        self.assertFalse({"me", "tasks", "servers", "policy"} & first.keys())
        self.post("auth/demo", {"role": "admin"}, 403, csrf="bad")
        self.post("auth/login", api.account("ops_admin"), 403)
        self.post("auth/demo", {"role": "designer"}, 403)
        api.demo_login(self.client, self.database + ".demo", "林溪")
        self.assertNotEqual(self.state()["csrf"], first["csrf"])
        self.assertTrue(self.state(self.app.test_client())["login"])
        self.act("demo.reset", {}, 403)
        self.post("auth/logout", {})
        self.assertTrue(self.state()["login"])
        self.assertEqual(self.client.get("/api/lab").status_code, 401)

    def test_demo_presets_mask_state_metrics_alerts_and_records(self):
        self.app = create_app(
            {
                "TESTING": True,
                "DEMO": True,
                "DATABASE": self.database,
            }
        )
        self.client = self.app.test_client()
        self.assertTrue(self.state()["login"])
        api.demo_login(self.client, self.database)
        for role in ("operator", "viewer"):
            self.act("member.create", api.account(role, role))
        root = self.state()
        presets = root["policy"]["roles"]
        self.assertEqual(len(presets["admin"]), 21)
        self.assertEqual(len(presets), 6)
        self.assertEqual(root["me"]["permissions"], presets["admin"])
        record = next(r for r in root["evaluations"] if r["task"] == "T-10446")
        url = "/api/evaluations/" + record["id"]
        for role in ("operator", "viewer", "tester", "ops", "designer"):
            with self.subTest(role=role):
                names = {"designer": "林溪", "tester": "陈果", "ops": "周屿"}
                if role in names:
                    api.demo_login(self.client, self.database, names[role])
                else:
                    self.post("auth/login", api.account(role))
                state = self.state()
                rights = state["me"]["permissions"]
                self.assertEqual(rights, presets[role])
                self.assertFalse(state["me"]["custom"])
                for key in ("users", "workers", "events", "policy"):
                    self.assertFalse(state.get(key))
                self.assertNotIn("members.manage", rights)
                self.assertNotIn("tokens.manage", rights)
                self.assertEqual(bool(state["servers"]), role == "ops")
                self.assertEqual(bool(state["acks"]), role in ("operator", "ops"))
                self.assertEqual(
                    bool(state["tasks"]), role in ("operator", "viewer", "ops")
                )
                self.assertEqual(
                    bool(state["templates"]), role in ("operator", "viewer", "designer")
                )
                self.assertEqual(
                    bool(state["evaluations"]), role in ("operator", "viewer", "tester")
                )
                if role != "ops":
                    self.assertNotIn(root["servers"][0]["host"], str(state))
                    self.assertTrue(all(t["server"] is None for t in state["tasks"]))
                    self.assertTrue(
                        all(r["server"] is None for r in state["evaluations"])
                    )
                    self.assertTrue(
                        all(
                            set(m) <= {"at", "running", "queued"}
                            for m in state["metrics"]
                        )
                    )
                else:
                    self.assertTrue(
                        all(
                            not (
                                {"input", "output", "quality_version", "legacy"}
                                & t.keys()
                            )
                            for t in state["tasks"]
                        )
                    )
                if role in ("designer", "tester"):
                    self.assertEqual(state["metrics"], [])
                if role in ("designer", "ops"):
                    for path in (
                        url,
                        url + "/media",
                        url + "/media/input",
                        "/api/lab",
                        "/api/lab/example?download=bundle",
                        "/api/lab/example?download=report",
                    ):
                        self.assertEqual(self.client.get(path).status_code, 403)
                    media_url = url + "/media/output"
                    self.assertEqual(self.client.head(media_url).status_code, 403)
                    self.assertEqual(
                        self.client.get(
                            media_url, headers={"Range": "bytes=0-1"}
                        ).status_code,
                        403,
                    )
                    self.post(media_url[5:], {}, 403)
                else:
                    self.assertIsNone(self.client.get(url).json["result"]["server"])
                    self.assertEqual(
                        self.client.get(url + "/media/input").status_code, 200
                    )
                self.act("token.issue", {"id": root["servers"][0]["id"]}, 403)
                self.act("member.update", {"id": 1, "role": "admin"}, 403)

    def test_designer_tester_and_custom_access(self):
        self.live()
        node, _ = self.node()
        uid, designer = self.member("designer", "designer")
        _, tester = self.member("tester", "tester")
        self.act(
            "template.create", {"name": "测试模板", "key": "test"}, client=designer
        )
        self.act("template.delete", {}, 403, client=tester)
        self.act(
            "quality.publish",
            {"key": "test", "name": "试验", "manual": "请复核"},
            client=tester,
        )
        run = self.post("lab/run", {"demo": True}, client=tester)["result"]
        self.post("lab/run", run["bundle"], client=tester)
        self.post("lab/run", {"demo": True}, 403, client=designer)
        self.assertEqual(
            designer.get("/api/lab/" + run["id"] + "?download=bundle").status_code, 403
        )
        for client in (designer, tester):
            self.assertEqual(self.state(client)["servers"], [])
            self.act(
                "server.update", {"id": node, "enabled": False}, 403, client=client
            )
        self.act(
            "member.update",
            {"id": uid, "permissions": ["templates.write", "servers.read"]},
        )
        self.assertTrue(self.state(designer)["login"])
        self.post("auth/login", api.account("designer"), client=designer)
        state = self.state(designer)
        self.assertTrue(state["me"]["custom"])
        self.assertEqual(len(state["servers"]), 1)
        self.assertEqual(set(state["metrics"][0]), {"at", "cpu", "memory", "gpu"})
        self.assertCountEqual(
            state["me"]["permissions"],
            ["templates.write", "templates.read", "tools.read", "servers.read"],
        )
        self.act("server.delete", {"id": node}, 403, client=designer)
        self.act("token.issue", {"id": node}, 403, client=designer)

    def test_publishing_and_reviewing_are_independent_of_task_access(self):
        self.live()
        node, token = self.node()
        _, publisher = self.member("author", "viewer", permissions=["quality.publish"])
        uid, tester = self.member("inspector", "tester")
        spec = {"key": "test", "name": "验收", "manual": "核对原图"}
        self.act("quality.preview", spec, client=publisher)
        self.act("quality.publish", spec, client=publisher)
        task = self.act("task.create", {"name": "审核样例", "key": "test"})
        self.worker(node, token, "heartbeat")
        self.worker(node, token, "claim")
        self.worker(
            node,
            token,
            "report",
            task=task["id"],
            attempt=1,
            status="success",
            progress=100,
        )
        state = self.state(tester)
        self.assertFalse(state["tasks"] or state["templates"] or state["servers"])
        record = state["evaluations"][0]
        self.assertEqual(self.upload(record, client=publisher).status_code, 403)
        self.assertEqual(self.upload(record, client=tester).status_code, 200)
        review = {"id": record["id"], "passed": True, "note": "已核对"}
        self.act("quality.review", review, 403, client=publisher)
        result = self.act("quality.review", review, client=tester)
        self.assertEqual(result["decision"], "pass")
        self.assertIsNone(result["server"])
        self.assertEqual(self.state()["evaluations"][0]["server"], node)
        self.act("member.update", {"id": uid, "permissions": ["templates.read"]})
        url = media.url(record) + "/input"
        self.assertEqual(tester.get(url).status_code, 401)
        self.post("auth/login", api.account("inspector"), client=tester)
        self.assertEqual(tester.get(url).status_code, 403)

    def test_audit_readers_see_only_authorized_resource_details(self):
        self.live()
        node, _ = self.node("private-node")
        self.act("task.create", {"name": "保密任务", "key": "sample"})
        self.act("template.create", {"name": "可见模板", "key": "sample"})
        _, reader = self.member(
            "reader", "designer", permissions=["events.read", "templates.read"]
        )
        events = self.state(reader)["events"]
        self.assertTrue(events)
        self.assertIn("可见模板", str(events))
        self.assertNotIn(node, str(events))
        self.assertNotIn("private-node", str(events))
        self.assertNotIn("保密任务", str(events))
        self.assertNotIn("reader", str(events))
        self.assertIn(node, str(self.state()["events"]))

    def test_server_maintenance_does_not_grant_token_management(self):
        self.live()
        _, ops = self.member("operator2", "ops")
        node = self.act(
            "server.create", {"name": "维护节点", "host": "test.local:8188"}, client=ops
        )
        target = {"id": node["id"]}
        self.act("token.issue", target, 403, client=ops)
        self.act("token.issue", target)
        self.act("token.revoke", target, 403, client=ops)
        self.assertEqual(self.state(ops)["workers"], {})
        update = self.act("server.update", target | {"enabled": False}, client=ops)
        self.assertFalse(update["enabled"])
        self.assertIn(node["id"], self.state()["workers"])

    def test_dependency_closure_reactivation_and_role_reset(self):
        self.live()
        uid, user = self.member(
            "custom", "viewer", permissions=["lab.import", "tasks.write"]
        )
        expected = {
            "tasks.write",
            "tasks.read",
            "templates.read",
            "tools.read",
            "lab.read",
            "lab.run",
            "lab.import",
        }
        self.assertEqual(set(self.state(user)["me"]["permissions"]), expected)
        self.act("member.update", {"id": uid, "active": False})
        self.assertTrue(self.state(user)["login"])
        self.post("auth/login", api.account("custom"), 403, client=user)
        self.act("member.update", {"id": uid, "role": "viewer", "active": True})
        self.assertEqual(set(self.state()["users"][1]["permissions"]), expected)
        self.act("member.update", {"id": uid, "role": "ops"})
        current = self.state()["users"][1]
        self.assertFalse(current["custom"])
        self.assertEqual(current["permissions"], self.state()["policy"]["roles"]["ops"])
        self.act("member.update", {"id": uid, "permissions": []})
        self.assertEqual(self.state()["users"][1]["permissions"], [])
        self.act("member.update", {"id": uid, "role": "ops"})
        self.assertFalse(self.state()["users"][1]["custom"])
        for invalid in (
            None,
            "tasks.read",
            ["unexpected"],
            [None],
            ["members.manage"],
            ["tokens.manage"],
        ):
            self.act("member.update", {"id": uid, "permissions": invalid}, 400)
        self.act("member.update", {"id": uid, "role": "admin", "permissions": []}, 400)
        self.act("member.update", {"id": 1, "role": "viewer"}, 400)
        self.assertEqual(self.state()["users"][1], current)

    def test_assignment_and_response_boundaries(self):
        self.live()
        node, _ = self.node()
        _, operator = self.member("dispatcher", "operator")
        data = {"name": "排队", "key": "test", "server": node}
        task = self.act("task.create", data)
        self.act("task.create", data, 403, client=operator)
        self.act("task.create", data | {"server": None}, client=operator)
        patch = {"id": task["id"], "priority": 4}
        result = self.act("task.update", patch, client=operator)
        self.assertIsNone(result["server"])
        self.act("task.update", patch | {"server": node}, 403, client=operator)
        self.act(
            "task.batch",
            {"ids": [task["id"]], "action": "update", "server": None},
            403,
            client=operator,
        )
        self.assertEqual(self.state()["tasks"][1]["server"], node)
        offline = f"offline:{node}:null"
        self.act("alert.ack", {"id": offline})
        self.act("alert.ack", {"id": offline}, 403, client=operator)
        self.assertNotIn(offline, self.state(operator)["acks"])
        with self.app.app_context(), store.transaction() as (_, state):
            state["tasks"][1]["legacy"] = {"server_host": "secret"}
            state["templates"].append({"id": "p1", "legacy": {"server_host": "secret"}})
        self.assertNotIn("secret", str(self.state(operator)))
        self.assertNotIn(
            "secret", str(self.act("task.cancel", {"id": task["id"]}, client=operator))
        )

    def test_member_password_invalidates_sessions_and_is_never_logged(
        self,
    ):
        self.live()
        uid, user = self.member("person", "designer")
        new = "temporary-test-pass"
        data = {"id": uid, "password": new}
        self.act("member.password", data, 403, client=user)
        self.act("member.password", data | {"id": 1}, 400)
        self.act("member.password", data | {"password": "short"}, 400)
        self.assertEqual(self.act("member.password", data)["id"], uid)
        self.assertTrue(self.state(user)["login"])
        self.post("auth/login", api.account("person"), 403, client=user)
        self.post("auth/login", {"username": "person", "password": new}, client=user)
        self.assertNotIn(new, str(self.state()))
        self.assertNotIn("password_hash", str(self.state()))
        self.assertIn("重置", self.state()["events"][0]["action"])
        self.database += ".demo"
        self.start(True)
        target = next(row for row in self.state()["users"] if row["username"] == "林溪")
        self.act("member.password", data | {"id": target["id"]})
        self.post("auth/logout", {})
        self.assertTrue(self.state()["login"])
        self.post("auth/login", {"username": "林溪", "password": new})
        self.assertEqual(self.state()["me"]["role"], "designer")

    def test_old_database_upgrade_preserves_records_and_ids(self):
        self.live()
        member, _ = self.member("olduser", "operator")
        task = self.act("task.create", {"name": "保留", "key": "image"})
        with self.app.app_context(), store.transaction() as (db, _):
            db.execute("ALTER TABLE accounts DROP COLUMN permissions")
        self.start()
        self.post("auth/login", api.account("admin"))
        state = self.state()
        self.assertEqual(state["users"][1]["id"], member)
        self.assertEqual(state["tasks"][0], task)
        self.post("auth/logout", {})
        self.post("auth/login", api.account("olduser"))
        self.assertIn("tasks.write", self.state()["me"]["permissions"])
        self.assertFalse(self.state()["me"]["custom"])

    def test_login_retry_window_and_success_clear(self):
        self.live()
        self.post("auth/logout", {})
        bad = {"username": "Admin", "password": "incorrect password"}
        for index in range(5):
            attempt = (
                bad if index % 2 else bad | {"username": api.account("admin")["email"]}
            )
            self.post("auth/login", attempt, 403)
        self.post("auth/login", api.account("admin"), 429)
        self.now += 60
        self.post("auth/login", api.account("admin"))
        self.post("auth/logout", {})
        self.post("auth/login", bad, 403)
        self.post("auth/login", api.account("admin"))
        with self.app.app_context(), store.transaction() as (db, _):
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM login_failures").fetchone()[0], 0
            )
