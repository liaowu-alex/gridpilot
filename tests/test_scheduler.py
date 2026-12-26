"""在内存工作区走真实 worker.claim，验证启动机会、等待保护和只读预览。"""

import json
import unittest
from collections import Counter
from copy import deepcopy

from app import ops, scheduler


class SchedulerTest(unittest.TestCase):
    def setUp(self):
        self.now = 1_700_000_000
        self.node = {
            "id": "A",
            "name": "通用节点",
            "enabled": True,
            "online": True,
            "slots": 512,
            "capabilities": [],
        }
        self.policy = scheduler.demo_config()
        self.state = {"servers": [self.node], "scheduler": self.policy, "tasks": []}

    def submit(self, product="default", **changes):
        data = {"name": "生成海报", "key": "image", "product": product} | changes
        return ops.apply(self.state, "task.create", data, "用户", self.now)

    def claim(self, node="A"):
        return ops.apply(self.state, "worker.claim", {"id": node}, "节点", self.now)

    def preview(self, node=None):
        before = deepcopy(self.state)
        result = scheduler.preview(self.state, self.now, node)
        self.assertEqual(self.state, before)
        return result

    def test_100_claims_with_continuous_backlog_and_restart(self):
        # 每个等级都始终还有候选项。中途按 SQLite 工作区使用的格式重载一次。
        for _ in range(51):
            self.submit("fictionwick", priority=4, priority_card=True)
            self.submit("pausewick")
            self.submit("image", priority=1)
        predicted = self.preview()
        actual = [self.claim() for _ in range(17)]
        self.state = json.loads(json.dumps(self.state))
        self.assertEqual(
            self.preview(),
            [row | {"rank": rank} for rank, row in enumerate(predicted[17:], 1)],
        )
        actual.extend(self.claim() for _ in range(83))
        self.assertEqual([t["id"] for t in actual], [r["id"] for r in predicted[:100]])
        self.assertEqual(
            Counter(t["product"] for t in actual),
            {"fictionwick": 50, "pausewick": 30, "image": 20},
        )
        tiers = [row["tier"] for row in predicted[:100]]
        self.assertEqual(
            tiers, ["P1", "P2", "P3", "P1", "P1", "P2", "P1", "P3", "P2", "P1"] * 10
        )

    def test_multiple_products_share_one_tier(self):
        self.policy["products"].append({"id": "other", "name": "新产品", "tier": "P1"})
        for _ in range(26):
            self.submit("fictionwick")
            self.submit("other", priority_card=True)
            self.submit("image", priority=1)
        # P2 没有候选，不空转。第二个 P1 产品也不会稀释 P3 的份额。
        order = [self.claim()["product"] for _ in range(42)]
        self.assertEqual(Counter(order), {"fictionwick": 15, "other": 15, "image": 12})
        self.assertEqual(
            [p for p in order if p != "image"], ["fictionwick", "other"] * 15
        )

    def test_configurable_shares(self):
        self.policy["weights"] = {"P1": 8, "P2": 4, "P3": 1}
        for _ in range(9):
            for key in ("fictionwick", "pausewick", "image"):
                self.submit(key)
        counts = Counter(self.claim()["product"] for _ in range(13))
        self.assertEqual(counts, {"fictionwick": 8, "pausewick": 4, "image": 1})

    def test_card_changes_only_the_order_within_its_product(self):
        first = self.submit("fictionwick", priority=1)
        ordinary = self.submit("image", priority=4)
        paid = self.submit("image", priority=1)
        before = self.preview()
        paid["priority_card"] = True
        after = self.preview()
        self.assertEqual([r["product"] for r in before], [r["product"] for r in after])
        self.assertEqual(
            [r["id"] for r in before], [first["id"], ordinary["id"], paid["id"]]
        )
        self.assertIn("优先卡", after[1]["reason"])
        self.assertEqual([self.claim() for _ in after], [first, paid, ordinary])

    def test_aging_and_protection_boundaries(self):
        old = self.submit(priority=1)
        start = self.now
        self.now += 299
        new = self.submit(priority=2)
        self.assertEqual(self.preview()[0]["id"], new["id"])
        self.assertEqual(self.preview()[1]["next_boost_at"], start + 300)
        self.now += 1
        promoted = self.preview()[0]
        self.assertEqual(promoted["id"], old["id"])
        self.assertEqual(promoted["effective_priority"], 2)
        self.assertEqual(promoted["next_boost_at"], start + 600)
        self.assertEqual(old["priority"], 1)
        card = self.submit(priority=4, priority_card=True)
        self.now = start + 899
        self.assertEqual(self.preview()[0]["id"], card["id"])
        # 已达最高优先级的任务，下次变化直接指向保护时间。
        self.assertEqual(self.preview()[0]["next_boost_at"], start + 1200)
        self.now += 1
        protected = self.preview()[0]
        self.assertTrue(protected["protected"])
        self.assertIsNone(protected["next_boost_at"])
        self.assertEqual(self.claim()["id"], old["id"])
        self.assertEqual(self.claim()["id"], card["id"])

    def test_normal_job_survives_continuous_paid_arrivals(self):
        self.policy.update(aging_seconds=3, protection_seconds=10)
        normal = self.submit("image", priority=1)
        for _ in range(9):
            self.now += 1
            card = self.submit("image", priority=4, priority_card=True)
            self.assertIs(self.claim(), card)
        self.now += 1
        self.submit("image", priority=4, priority_card=True)
        self.assertIs(self.claim(), normal)

    def test_capability_filter_does_not_consume_shared_turns(self):
        self.state["servers"].append(
            self.node | {"id": "B", "capabilities": [{"name": "image", "priority": 0}]}
        )
        self.submit("image", held=True)
        self.submit("image", key="video", priority_card=True)
        self.submit("image", server="A")
        for _ in range(26):
            self.submit("fictionwick")
            self.submit("image", key="video")
        shared = []
        for _ in range(14):
            self.assertEqual(self.claim("B")["product"], "fictionwick")
            shared.append(self.claim()["product"])
        self.assertEqual(Counter(shared), {"fictionwick": 10, "image": 4})
        for row in self.preview(self.state["servers"][1]):
            self.assertEqual(row["blocked"], row["product"] == "image")
        self.assertEqual(self.preview()[0]["rank"], 1)

    def test_single_product_node_does_not_consume_peer_rotation(self):
        self.state["servers"].append(
            self.node | {"id": "B", "capabilities": [{"name": "image", "priority": 1}]}
        )
        for _ in range(7):
            self.submit("default", key="video", server="A")
            self.submit("default", server="B")
            self.submit("pausewick", key="video")
        shared = []
        for _ in range(6):
            self.assertEqual(self.claim("B")["product"], "default")
            shared.append(self.claim()["product"])
        self.assertEqual(shared, ["default", "pausewick"] * 3)

    def test_demo_snapshot_has_a_fixed_age_but_live_tasks_keep_aging(self):
        sample = self.submit(priority=1)
        sample.update(simulated=True, _demo_wait=360)
        self.now += 86400
        row = self.preview()[0]
        self.assertEqual(row["wait_seconds"], 360)
        self.assertEqual(row["effective_priority"], 2)
        self.assertEqual(row["next_boost_at"], self.now + 240)
        sample["_virtual"] = True
        self.assertTrue(self.preview()[0]["protected"])

    def test_empty_and_full_claims_are_side_effect_free(self):
        self.node["slots"] = 1
        held = self.submit("image", held=True)
        self.now += 1000
        paused = self.preview()[0]
        self.assertTrue(paused["blocked"])
        self.assertIsNone(paused["rank"])
        self.assertIsNone(paused["next_boost_at"])
        self.assertEqual(paused["wait_seconds"], 0)
        self.assertEqual(self.claim(), {})
        self.assertNotIn("_schedule_credit", self.state)
        ops.apply(
            self.state,
            "task.update",
            {"id": held["id"], "held": False},
            "用户",
            self.now,
        )
        self.assertFalse(self.preview()[0]["protected"])
        self.submit("fictionwick")
        self.claim()
        before = deepcopy(self.state)
        self.assertEqual(self.claim(), {})
        self.assertEqual(self.state, before)
        self.node["online"] = False
        blocked = self.preview()[0]
        self.assertIn("在线", blocked["reason"])
        self.assertIsNone(blocked["rank"])

    def test_protected_fifo_ignores_freshness_card_and_node_preference(self):
        self.node["capabilities"] = [
            {"name": "image", "priority": 1},
            {"name": "video", "priority": 10},
        ]
        first = self.submit(priority=1)
        second = self.submit(key="video", priority=4, priority_card=True)
        self.now += 900
        third = self.submit(key="video", priority=4, priority_card=True)
        self.assertEqual([self.claim() for _ in range(3)], [first, second, third])

    def test_legacy_fields_and_config_are_read_only(self):
        task = self.submit()
        for field in ("product", "queued_at", "priority_card"):
            task.pop(field)
        self.state.pop("scheduler")
        self.now += 310
        row = self.preview()[0]
        self.assertEqual((row["tier"], row["wait_seconds"]), ("P2", 310))
        self.assertFalse(row["priority_card"])
        self.assertEqual(row["product"], "default")
        self.assertIs(self.claim(), task)
        policy = scheduler.config(self.state)
        policy["products"].clear()
        self.assertEqual(len(scheduler.config({})["products"]), 1)
        self.assertNotIn("scheduler", self.state)

    def test_validate_config(self):
        first, *others = self.policy["products"]
        valid = self.policy | {"products": [first | {"name": "  通用  "}, *others]}
        clean = scheduler.validate_config(valid)
        self.assertEqual(clean["products"][0]["name"], "通用")
        self.assertEqual(valid["products"][0]["name"], "  通用  ")
        self.assertEqual(scheduler.product(self.state, "image"), "image")
        with self.assertRaises(ValueError):
            scheduler.product(self.state, "unknown")
        invalid = [
            {"extra": 0},
            {"weights": {}},
            {"aging_seconds": True},
            {"aging_seconds": 0},
            {"aging_seconds": 86401},
            {"protection_seconds": 299},
            {"protection_seconds": 604801},
            {"products": []},
            {"products": others},
            {"products": [first] * 65},
        ]
        for value in (0, False, 1.1, 3, 101):
            invalid.append({"weights": self.policy["weights"] | {"P3": value}})
        for change in (
            {"tier": []},
            {"tier": "P4"},
            {"name": " "},
            {"name": "x" * 49},
            {"name": "a\nb"},
            {"name": " FICTIONWICK "},
            {"id": "-bad"},
            {"id": "Bad"},
            {"id": "a" * 33},
            {"id": "x y"},
            {"id": "default"},
            {"unknown": "value"},
        ):
            new = {"id": "new", "name": "新产品", "tier": "P1"} | change
            invalid.append({"products": [first, *others, new]})
        for change in invalid:
            with self.subTest(change=change), self.assertRaises(ValueError):
                scheduler.validate_config(self.policy | change)
