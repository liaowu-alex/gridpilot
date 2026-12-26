"""Password sign-in supersedes every 2.3 demo role and mounted preview."""

import secrets
import unittest

from app import create_app

if __package__:
    from . import test_api as api
else:
    import test_api as api


class DemoViewsTest(unittest.TestCase):
    state = api.WorkspaceTest.state
    post = api.WorkspaceTest.post
    act = api.WorkspaceTest.act

    def setUp(self):
        api.WorkspaceTest.setUp(self)
        self.config = {"DEMO": True, "DATABASE": self.database}
        self.app = create_app(self.config)
        self.client = self.app.test_client()
        self.guest = self.state()
        self.assertEqual(set(self.guest), {"ok", "csrf", "login", "demo", "setup"})
        self.assertTrue(self.guest["login"] and self.guest["demo"])
        self.assertFalse(self.guest["setup"])

    def signed_in(self, name):
        client = self.app.test_client()
        api.demo_login(client, self.database, name)
        return client

    def test_previews_and_role_selection_are_retired_in_both_modes(self):
        self.post("auth/demo", {"role": "admin"}, 403)
        self.post("auth/demo", {"member": 2}, 403)
        self.post("auth/login", {"username": "ops_admin"}, 400)
        self.post("auth/login", {"username": "ops_admin", "password": ""}, 403)
        self.post("auth/setup", api.account("other"), 403)
        for uid in (2, 3, 4):
            prefix = f"/demo/{uid}"
            response = self.client.get(prefix + "/")
            self.assertEqual(response.status_code, 302)
            self.assertEqual(response.location, "/")
            self.assertEqual(self.client.get(prefix + "/api/state").status_code, 404)
            self.assertTrue(self.state()["login"])
        for previous in ({"demo_role": "admin"}, {"demo_member": 2, "version": 1}):
            with self.client.session_transaction() as session:
                session.clear()
                session.update(previous)
            self.assertEqual(self.client.get("/api/auth/status").json, {"login": True})
            self.assertTrue(self.state()["login"])
        live = create_app({"DATABASE": self.database + ".live"}).test_client()
        self.assertEqual(live.get("/demo/2/").status_code, 404)
        self.assertTrue(self.state(live)["setup"])

    def test_password_login_for_seeded_identities(self):
        creds = api.demo_credentials(self.database)
        roles = {"ops_admin": "admin", "林溪": "designer", "陈果": "tester", "周屿": "ops"}
        self.assertEqual(set(creds), set(roles))
        for name, role in roles.items():
            with self.subTest(name=name):
                email, secret = creds[name]
                self.post("auth/login", {"username": email.upper(), "password": secret})
                state = self.state()
                self.assertEqual(state["me"]["username"], name)
                self.assertEqual(state["me"]["role"], role)
                self.assertEqual(bool(state["users"]), role == "admin")
                self.assertEqual(bool(state["servers"]), role in ("admin", "ops"))
                self.assertTrue(all(p not in str(state) for _, p in creds.values()))
                self.assertNotIn("password_hash", str(state))
                self.post("auth/logout", {})
                self.assertTrue(self.state()["login"])

    def test_admin_changes_survive_reopen_and_demo_reset(self):
        api.demo_login(self.client, self.database)
        root = self.state()
        uid = next(u["id"] for u in root["users"] if u["username"] == "林溪")
        lin = self.signed_in("林溪")
        chen = self.signed_in("陈果")
        grants = [*root["policy"]["roles"]["designer"], "servers.read"]
        self.act("member.update", {"id": uid, "permissions": grants})
        self.assertEqual(lin.get("/api/auth/status").json, {"login": True})
        api.demo_login(lin, self.database, "林溪")
        self.assertTrue(self.state(lin)["servers"])
        self.assertFalse(self.state(chen)["servers"])
        self.act("member.update", {"id": uid, "active": False})
        self.assertTrue(self.state(lin)["login"])
        self.assertEqual(self.state(chen)["me"]["username"], "陈果")
        password = api.demo_credentials(self.database)["林溪"][1]
        self.post(
            "auth/login", {"username": "林溪", "password": password}, 403, client=lin
        )
        self.act("member.update", {"id": uid, "active": True})
        self.act("demo.reset")
        self.app = create_app(self.config)
        updated = self.state(self.signed_in("林溪"))
        self.assertEqual(updated["me"]["id"], uid)
        self.assertTrue(updated["me"]["custom"])
        self.assertCountEqual(updated["me"]["permissions"], grants)
        self.assertTrue(updated["servers"])

    def test_created_member_can_sign_in_and_change_password(self):
        api.demo_login(self.client, self.database)
        user = api.account("newmember", "operator")
        uid = self.act("member.create", user)["id"]
        client = self.app.test_client()
        other = self.app.test_client()
        for c in (client, other):
            self.post("auth/login", user, client=c)
        replacement = secrets.token_urlsafe(18)
        changed_email = "updated@example.test"
        self.act(
            "account.update",
            {
                "email": changed_email,
                "password": replacement,
                "current": user["password"],
            },
            client=client,
        )
        self.assertTrue(self.state(other)["login"])
        self.assertEqual(self.state(client)["me"]["id"], uid)
        self.post("auth/login", user, 403, client=other)
        self.post(
            "auth/login",
            {"email": changed_email, "password": replacement},
            client=other,
        )
        self.assertEqual(self.state(other)["me"]["role"], "operator")
        self.assertNotIn(replacement, str(self.state()))

    def test_tester_media_requires_password_and_uses_regular_routes(self):
        client = self.signed_in("陈果")
        record = next(
            row
            for row in self.state(client)["evaluations"]
            if row["task"] == "T-10446" and row["attempt"] == 1
        )
        path = f"/api/evaluations/{record['id']}/media"
        metadata = client.get(path)
        self.assertEqual(metadata.status_code, 200)
        for side, mime in (("input", "image/png"), ("output", "video/mp4")):
            item = metadata.json["result"][side]
            self.assertEqual(item["url"], path + "/" + side)
            response = client.get(item["url"])
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.mimetype, mime)
            self.assertEqual(len(response.data), item["size"])
            self.assertEqual(self.client.get(item["url"]).status_code, 401)
