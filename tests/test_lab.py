"""Regression runs are immutable records separate from per-call production decisions."""

import unittest
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy

if __package__:
    from . import test_api as api
else:
    import test_api as api


class LabTests(unittest.TestCase):
    setUp = api.WorkspaceTest.setUp
    start = api.WorkspaceTest.start
    state = api.WorkspaceTest.state
    post = api.WorkspaceTest.post
    act = api.WorkspaceTest.act

    def get(self, url="", client=None):
        res = (client or self.client).get("/api/lab" + url)
        self.assertEqual(res.status_code, 200, res.data[:200])
        return res.json["result"]

    def run_lab(self, data=None):
        return self.post("lab/run", data or {"demo": True})["result"]

    def test_example_readonly_repeat_history_and_reset(self):
        self.start(True)
        self.assertEqual(self.client.get("/admin/regression").status_code, 200)
        preview = self.get("/example")
        self.assertTrue(preview["report"]["summary"]["blocked"])
        self.assertEqual(len(preview["prompts"]), 2)
        self.assertFalse(self.get()["items"])
        count = len(self.state()["evaluations"])
        a = self.run_lab()
        b = self.run_lab(a["bundle"])
        self.assertNotEqual(a["id"], b["id"])
        self.assertEqual(a["report"], b["report"])
        self.assertEqual(b["source"], "import")
        self.assertEqual(len(self.state()["evaluations"]), count)
        self.assertEqual(len(self.get()["items"]), 2)
        self.start(True)
        self.assertEqual(self.get("/" + a["id"]), a)
        self.act("demo.reset")
        self.assertFalse(self.get()["items"])
        self.assertEqual(self.client.get("/api/lab/" + a["id"]).status_code, 400)

    def test_version_conflict_and_bad_import_atomic(self):
        self.start(True)
        original = self.run_lab()
        bad = deepcopy(original["bundle"])
        bad["dataset"]["cases"][0]["title"] = "改名"
        self.post("lab/run", bad, 400)
        for invalid in [
            {},
            {"demo": 1},
            {"demo": True, "dataset": {}},
            {"dataset": None, "baseline": None, "candidate": None},
        ]:
            self.post("lab/run", invalid, 400)
        self.assertEqual(len(self.get()["items"]), 1)
        self.assertEqual(self.get("/" + original["id"]), original)
        bad["dataset"]["version"] = "2.0.0"
        for side in ["baseline", "candidate"]:
            bad[side]["dataset_version"] = "2.0.0"
        self.assertNotEqual(self.run_lab(bad)["dataset_hash"], original["dataset_hash"])

    def test_narrow_prompt_passes_same_set_without_overwriting_first_report(self):
        self.start(True)
        old = self.run_lab()
        fixed = self.run_lab({"demo": True, "variant": "fee_only"})
        self.assertEqual(old["dataset_hash"], fixed["dataset_hash"])
        self.assertEqual(old["bundle"]["baseline"], fixed["bundle"]["baseline"])
        self.assertEqual(fixed["report"]["candidate"]["prompt_version"], "v3")
        self.assertEqual(fixed["report"]["summary"]["target"]["fixed"], 1)
        self.assertEqual(fixed["report"]["summary"]["protect"]["passed"], 6)
        self.assertTrue(
            all(c["candidate"]["status"] == "pass" for c in fixed["report"]["cases"])
        )
        self.assertTrue(self.get("/" + old["id"])["report"]["summary"]["blocked"])
        self.post("lab/run", {"demo": True, "variant": "unknown"}, 400)

    def test_access(self):
        self.start()
        self.assertEqual(self.client.get("/api/lab/example").status_code, 401)
        self.post("auth/setup", api.account("admin"))
        result = self.run_lab()
        self.post("lab/run", {"demo": True}, 403, csrf="bad")
        for role in ["viewer", "operator"]:
            who = api.account(role, role)
            self.act("member.create", who)
            c = self.app.test_client()
            self.post("auth/login", who, client=c)
            self.get("/" + result["id"], c)
            self.post("lab/run", result["bundle"], 403, client=c)
            self.post(
                "lab/run", {"demo": True}, 403 if role == "viewer" else 200, client=c
            )

    def test_concurrent_version_publication(self):
        self.start(True)
        v = self.get("/example")["bundle"]
        other = deepcopy(v)
        other["dataset"]["cases"][0]["title"] = "另一份标准"

        def send(data):
            c = self.app.test_client()
            api.demo_login(c, self.database)
            return c.post(
                "/api/lab/run",
                json=data,
                headers={"X-CSRF-Token": self.state(c)["csrf"]},
            ).status_code

        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(send, [v, other])), [200, 400])
        self.assertEqual(len(self.get()["items"]), 1)
