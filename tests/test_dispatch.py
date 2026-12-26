"""End-to-end policy changes and group permissions over the account API."""

import unittest

if __package__:
    from . import test_api as api
else:
    import test_api as api


class DispatchTest(unittest.TestCase):
    setUp = api.WorkspaceTest.setUp
    live = api.WorkspaceTest.live
    start = api.WorkspaceTest.start
    state = api.WorkspaceTest.state
    post = api.WorkspaceTest.post
    act = api.WorkspaceTest.act

    def login_as(self, name, role):
        person = api.account(name, role)
        self.act("member.create", person)
        client = self.app.test_client()
        self.post("auth/login", person, client=client)
        return client

    def test_policy_concurrency_audit_and_restart(self):
        self.live()
        cfg = self.state()["scheduler"]
        self.assertEqual(self.state()["schedule_revision"], 0)
        self.act("scheduler.update", dict(config=cfg, revision=0), 400)
        cfg["aging_seconds"] = 200
        result = self.act("scheduler.update", dict(config=cfg, revision=0))
        self.assertEqual(result["revision"], 1)
        row = self.client.get("/api/audit?action=scheduler.update").json["result"][
            "items"
        ][0]
        self.assertEqual(
            (row["before"]["aging_seconds"], row["after"]["aging_seconds"]), (300, 200)
        )
        self.assertEqual((row["before"]["revision"], row["after"]["revision"]), (0, 1))
        cfg["aging_seconds"] = 100
        self.act("scheduler.update", dict(config=cfg, revision=0), 400)
        cfg["weights"]["P3"] = 0
        self.act("scheduler.update", dict(config=cfg, revision=1), 400)
        self.start()
        self.post("auth/login", api.account("admin"))
        self.assertEqual(self.state()["scheduler"], result["config"])
        self.assertEqual(self.state()["schedule_revision"], 1)

    def test_group_ids_and_product_references(self):
        self.live()
        cfg = self.state()["scheduler"]
        cfg["products"].append(dict(id="film", tier="P3", name="短片"))
        self.act("scheduler.update", dict(config=cfg, revision=0))
        group = self.act(
            "task.create",
            dict(
                name="夏日",
                key="draw",
                product="film",
                priority_card=True,
                children=[dict(name="片头"), dict(name="片尾")],
            ),
        )
        self.assertTrue(group["id"].startswith("G-"))
        self.assertEqual(group["total"], 2)
        self.assertEqual(
            self.client.get("/api/tasks/" + group["id"]).json["result"], group
        )
        for child in group["child_ids"]:
            view = self.client.get("/api/tasks/" + child).json["result"]
            self.assertEqual(view["parent_id"], group["id"])
            self.assertTrue(view["priority_card"])
            self.assertEqual(view["product"], "film")
        cfg["products"].pop()
        self.act("scheduler.update", dict(config=cfg, revision=1), 400)
        self.assertEqual(len(self.state()["queue_preview"]), 2)
        self.assertEqual(self.state()["schedule_revision"], 1)

    def test_operator_and_template_user(self):
        self.live()
        editor = self.login_as("editor", "designer")
        operator = self.login_as("runner", "operator")
        self.assertFalse(
            set(self.state(editor))
            & {"scheduler", "queue_preview", "schedule_revision", "groups"}
        )
        cfg = self.state(operator)["scheduler"]
        cfg["weights"]["P1"] = 7
        self.act("scheduler.update", dict(config=cfg, revision=0), 403, client=operator)
        args = dict(name="商品图", key="draw")
        self.act("task.create", dict(**args, priority_card=True), 403, client=operator)
        for patch in ({"priority_card": True}, {"server": "private-node"}):
            self.act(
                "task.create",
                dict(**args, children=[dict(name="子项", **patch)]),
                403,
                client=operator,
            )
        self.assertFalse(self.state()["tasks"])
        group = self.act(
            "task.create", dict(**args, children=[dict(name="子项")]), client=operator
        )
        self.assertEqual(editor.get("/api/tasks/" + group["id"]).status_code, 403)
        self.assertEqual(operator.get("/api/tasks/" + group["id"]).status_code, 200)
        id_ = group["child_ids"][0]
        self.act("task.update", dict(id=id_, priority_card=True), 403, client=operator)
        self.act(
            "task.batch",
            dict(ids=[id_], action="update", priority_card=True),
            403,
            client=operator,
        )
        self.act("task.update", dict(id=id_, priority_card=True))
        self.assertTrue(self.state(operator)["tasks"][0]["priority_card"])
        self.assertNotIn("private-node", str(self.state(operator)["queue_preview"]))
