"""Keep the queue preview and claim authorization aligned for file inputs."""

import unittest
from copy import deepcopy

from app import ops, scheduler


KEY = "video.overlay"


def inputs(*roles):
    return {"keys": [KEY], "asset_inputs": {KEY: list(roles)}}


class AssetRoutingTest(unittest.TestCase):
    def setUp(self):
        self.now = 1_700_000_000
        self.state = {
            "servers": [],
            "tasks": [],
            "assets": [
                dict(id="clip", kind="video", mime="video/mp4", size=18, enabled=True),
                dict(id="photo", kind="portrait", mime="image/png", size=20, enabled=True),
            ],
        }
        self.node = self.register("a")
        self.both = inputs("video", "portrait")

    def apply(self, action, **data):
        return ops.apply(self.state, action, data, "fixture", self.now)

    def register(self, name, bound=True):
        return self.apply(
            "server.create",
            name=name,
            host=f"{name}.example.test:8188",
            capabilities=[{"name": KEY}] if bound else [],
            slots=4,
        )

    def submit(self, *ids, **options):
        return self.apply("task.create", name="短片", key=KEY, asset_ids=list(ids), **options)

    def beat(self, node, **data):
        self.apply("worker.heartbeat", id=node["id"], **data)

    def claim(self, node, **data):
        return self.apply("worker.claim", id=node["id"], **data)

    def preview(self, task, node=None):
        before = deepcopy(self.state)
        rows = scheduler.preview(self.state, self.now, node)
        self.assertEqual(before, self.state)
        return next(row for row in rows if row["id"] == task["id"])

    def test_only_an_explicitly_bound_matching_node_can_claim(self):
        job = self.submit("photo", "clip", input={"ratio": "16:9"})
        self.assertTrue(job["asset_delivery"])
        old = self.register("old")
        wildcard = self.register("wildcard", bound=False)
        self.beat(old, keys=[KEY])
        self.beat(wildcard, **self.both)
        self.beat(self.node, **inputs("video"))
        self.assertTrue(self.preview(job)["blocked"])
        self.assertEqual(self.claim(wildcard, **self.both), {})
        self.assertEqual(self.claim(old, keys=[KEY]), {})
        self.assertEqual(self.claim(old, **self.both), {})
        self.assertEqual(self.claim(self.node, **inputs("video")), {})
        self.assertEqual(self.claim(self.node, **self.both), {})
        self.assertNotIn("_schedule_credit", self.state)

        self.beat(self.node, **self.both)
        self.assertFalse(self.preview(job)["blocked"])
        self.assertTrue(self.preview(job, old)["blocked"])
        for stale in ({}, {"keys": [KEY]}, inputs("video"), inputs("portrait")):
            self.assertEqual(self.claim(self.node, **stale), {})
        result = self.claim(self.node, **inputs("portrait", "video"))
        self.assertEqual(result["assets"]["video"]["id"], "clip")
        self.assertEqual(result["assets"]["portrait"]["id"], "photo")
        self.assertEqual(result["input"], {"ratio": "16:9"})
        self.assertNotIn("asset_ids", result)
        self.assertNotIn("assets", job)

    def test_exact_roles_pinned_node_and_legacy_plain_input(self):
        still = self.register("still")
        self.beat(self.node, **self.both)
        self.beat(still, **inputs("portrait"))
        pinned = self.submit("photo", server=self.node["id"])
        plain = self.submit()
        single = self.submit("photo")
        self.assertTrue(self.preview(pinned)["blocked"])
        self.assertTrue(self.preview(plain)["blocked"])
        self.assertFalse(self.preview(single)["blocked"])
        self.assertEqual(self.claim(self.node), {})
        self.assertEqual(self.claim(self.node, **self.both), {})
        self.assertEqual(self.claim(still, **inputs("portrait"))["id"], single["id"])
        self.beat(self.node, keys=[KEY])
        self.assertNotIn("asset_inputs", self.node)
        self.assertTrue(self.preview(pinned)["blocked"])
        self.assertEqual(self.claim(self.node, **self.both), {})
        self.assertEqual(self.claim(self.node)["id"], plain["id"])

    def test_reject_malformed_declarations_without_changing_advertised_roles(self):
        self.beat(self.node, **self.both)
        before = deepcopy(self.state)
        for bad in (
            {"asset_inputs": {KEY: ["video"]}},
            {"keys": ["other"], "asset_inputs": {KEY: ["video"]}},
            {"keys": [KEY], "asset_inputs": None},
            {"keys": [KEY], "asset_inputs": {KEY: "video"}},
            inputs(), inputs("other"), inputs("video", "video"), inputs([]),
        ):
            for verb in ("worker.heartbeat", "worker.claim"):
                with self.subTest(verb=verb, bad=bad), self.assertRaises(ValueError):
                    self.apply(verb, id=self.node["id"], **bad)
                self.assertEqual(before, self.state)

    def test_disabling_an_asset_blocks_already_queued_tasks(self):
        task = self.submit("clip", "photo")
        self.beat(self.node, **self.both)
        self.state["assets"][1]["enabled"] = False
        self.assertIn("停用", self.preview(task)["reason"])
        self.assertEqual(self.claim(self.node, **self.both), {})
        self.state["assets"][1]["enabled"] = True
        self.assertEqual(self.claim(self.node, **self.both)["id"], task["id"])

    def test_no_implicit_delivery_of_historical_tracking_links(self):
        self.beat(self.node, **self.both)
        task = self.submit("clip", "photo")
        del task["asset_delivery"]
        self.assertIn("复制", self.preview(task)["reason"])
        self.assertEqual(self.claim(self.node, **self.both), {})
        self.apply("task.cancel", id=task["id"])
        with self.assertRaisesRegex(ValueError, "复制"):
            self.apply("task.retry", id=task["id"])
        self.assertEqual(task["status"], "cancelled")
        self.assertEqual(task["attempt"], 1)

    def test_demo_task_has_no_download_manifest_and_never_goes_to_real_node(self):
        virtual = self.register("test")
        virtual["simulated"] = True
        self.beat(virtual)
        self.beat(self.node, **self.both)
        task = self.submit("clip", "photo")
        task.update(_virtual=True, simulated=True)
        self.assertFalse(self.preview(task)["blocked"])
        self.assertEqual(self.claim(self.node, **self.both), {})
        claimed = self.claim(virtual)
        self.assertEqual(claimed["id"], task["id"])
        for field in ("assets", "asset_ids", "asset_delivery"):
            self.assertNotIn(field, claimed)
