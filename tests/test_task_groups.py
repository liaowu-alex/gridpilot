"""Task groups, executable queue entries and the simulated worker path."""

import tempfile
import time
import unittest
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from app import access, create_app, monitor, ops, scheduler, seed, task_groups

if __package__:
    from .test_api import demo_login
else:
    from test_api import demo_login


class GroupTests(unittest.TestCase):
    def setUp(self):
        self.now = 1_700_000_000
        self.state = seed.empty()
        self.state["scheduler"] = scheduler.demo_config()
        self.node = self.apply("server.create", name="GPU", host="gpu:8188", slots=2)
        self.apply("worker.heartbeat", id=self.node["id"])

    def apply(self, operation, **body):
        return ops.apply(self.state, operation, body, "ops_admin", self.now)

    def invalid(self, operation, **body):
        before = deepcopy(self.state)
        with self.assertRaises(ValueError):
            self.apply(operation, **body)
        self.assertEqual(self.state, before)

    def summary(self):
        return task_groups.summaries(self.state)[0]

    def claim(self):
        return self.apply("worker.claim", id=self.node["id"])

    def report(self, task, status, progress=100, attempt=1):
        return self.apply(
            "worker.report",
            id=self.node["id"],
            task=task,
            status=status,
            progress=progress,
            attempt=attempt,
        )

    def test_T012_AC1301_all_held_and_status_precedence(self):
        # T-012-01 and T-012-02. A held leaf remains queued in storage only.
        group = self.apply(
            "task.create",
            name="图册",
            key="txt2img",
            held=True,
            children=[{"name": "封面"}, {"name": "插图"}],
        )
        self.assertEqual(group["status"], "held")
        self.assertEqual(group["counts"]["held"], 2)
        self.assertEqual(group["counts"]["queued"], 0)
        self.assertEqual(sum(group["counts"].values()), group["total"])
        states = ("running", "queued", "held", "failed", "cancelled", "success")
        for i, expected in enumerate(states):
            with self.subTest(top=expected):
                children = [
                    dict(
                        self.state["tasks"][0],
                        id=f"T-{j}",
                        status="queued" if stage == "held" else stage,
                        held=stage in ("held", "cancelled"),
                    )
                    for j, stage in enumerate(reversed(states[i:]))
                ]
                view = task_groups.summary(group, children)
                self.assertEqual(view["status"], expected)
                self.assertEqual(
                    view["counts"],
                    {stage: int(stage in states[i:]) for stage in states},
                )

    def test_T012_AC1301_trend_excludes_held_without_rewriting_history(self):
        # BUG-013 / T-012-08. Existing samples are immutable, unlike the next sample.
        old = {"at": self.now - 60, "queued": 3, "running": 0}
        self.state["metrics"] = [old.copy()]
        group = self.apply(
            "task.create",
            name="海边画册",
            key="txt2img",
            held=True,
            children=[{"name": "封面"}, {"name": "插图"}, {"name": "封底"}],
        )
        cover = group["child_ids"][0]

        def sample():
            before = deepcopy(self.state["tasks"])
            monitor.sample(self.state, self.now)
            self.assertEqual(self.state["tasks"], before)

        sample()
        self.now += 60
        self.apply("task.update", id=cover, held=False)
        sample()
        self.now += 60
        self.apply("worker.heartbeat", id=self.node["id"])
        self.assertEqual(self.claim()["id"], cover)
        sample()
        history = self.state["metrics"]
        self.assertEqual(history[0], old)
        self.assertEqual(
            [(row["queued"], row["running"]) for row in history[1:]],
            [(0, 0), (1, 0), (0, 1)],
        )

    def test_T012_AC1303_resume_and_retry_never_dispatch_held_siblings(self):
        # T-012-04. The same available node asks for more work after each transition.
        group = self.apply(
            "task.create",
            name="图册",
            key="txt2img",
            held=True,
            children=[{"name": "封面"}, {"name": "插图"}],
        )
        cover, art = group["child_ids"]
        self.assertEqual(self.claim(), {})
        self.apply("task.update", id=cover, held=False)
        self.assertEqual(self.summary()["status"], "queued")
        self.assertEqual(self.summary()["counts"]["queued"], 1)
        self.assertEqual(self.claim()["id"], cover)
        self.assertEqual(self.summary()["status"], "running")
        self.assertEqual(self.claim(), {})
        self.report(cover, "failed", 0)
        self.assertEqual(self.summary()["status"], "held")
        self.assertEqual(self.claim(), {})
        retry = self.apply("task.retry", id=cover)
        self.assertEqual(
            (retry["id"], retry["parent_id"], retry["attempt"]), (cover, group["id"], 2)
        )
        self.assertEqual(self.summary()["status"], "queued")
        self.assertEqual(self.claim()["id"], cover)
        self.report(cover, "success", attempt=2)
        self.assertEqual(self.summary()["status"], "held")
        self.assertEqual(self.claim(), {})
        self.apply("task.update", id=art, held=False)
        self.assertEqual(self.claim()["id"], art)
        self.report(art, "success")
        self.assertEqual(self.summary()["status"], "success")
        self.assertEqual(self.summary()["progress"], 100)
        self.assertEqual(self.claim(), {})

    def test_independent_claim_progress_failure_and_retry(self):
        group = self.apply(
            "task.create",
            name="旅行套图",
            key="txt2img",
            children=[
                {"name": "雪山"},
                {"name": "河谷"},
                {"name": "森林", "held": True},
            ],
        )
        a, b, c = group["child_ids"]
        self.assertEqual(self.summary(), group)
        self.assertEqual([self.claim()["id"], self.claim()["id"]], [a, b])
        self.assertEqual(self.claim(), {})
        self.now += 10
        self.report(a, "running", 29)
        self.report(b, "success")
        self.assertEqual(self.summary()["progress"], 43)
        self.assertEqual(self.summary()["status"], "running")
        self.report(a, "failed", 29)
        # T-012-02 / AC-1301: failed + success + held has no runnable queued item.
        self.assertEqual(self.summary()["status"], "held")
        self.assertEqual(self.claim(), {})
        self.apply("task.update", id=c, held=False)
        self.assertEqual(self.claim()["id"], c)
        self.report(c, "success")
        self.assertEqual(self.summary()["status"], "failed")
        others = [deepcopy(t) for t in self.state["tasks"] if t["id"] != a]
        self.now += 20
        retry = self.apply("task.retry", id=a)
        self.assertEqual(retry["queued_at"], self.now)
        self.assertEqual(retry["parent_id"], group["id"])
        self.assertEqual(self.summary()["progress"], 66)
        self.assertEqual(self.claim()["attempt"], 2)
        with self.assertRaises(ValueError):
            self.report(a, "success", attempt=1)
        self.report(a, "success", attempt=2)
        self.assertEqual([t for t in self.state["tasks"] if t["id"] != a], others)
        self.assertEqual(self.summary()["progress"], 100)
        self.assertEqual(self.summary()["status"], "success")
        self.assertEqual(self.summary()["updated"], self.now)
        self.assertEqual(self.summary()["counts"]["success"], 3)
        self.assertEqual(len(self.state["evaluations"]), 4)
        self.assertEqual(self.claim(), {})

    def test_attach_by_group_id_and_inherit_inputs(self):
        self.state.pop("groups")
        normal = self.apply("task.create", name="独立任务", key="txt2img")
        self.assertIsNone(normal["parent_id"])
        self.assertEqual(task_groups.summaries(self.state), [])
        for bad in (normal["id"], "G-404", "", 1):
            self.invalid("task.create", name="无效关联", key="txt2img", parent_id=bad)
        template = self.apply(
            "template.create", name="海报", key="txt2img", input={"layers": [1]}
        )
        group = self.apply(
            "task.create",
            name="海报组",
            template=template["id"],
            product="image",
            priority_card=True,
            children=[
                {"name": "第一张"},
                {"name": "第二张", "product": "pausewick"},
            ],
        )
        second, first, _ = self.state["tasks"]
        self.assertEqual(first["product"], "image")
        self.assertTrue(first["priority_card"])
        self.assertEqual(second["product"], "pausewick")
        self.assertFalse(second["priority_card"])
        first["input"]["layers"].append(2)
        self.assertEqual(second["input"], {"layers": [1]})
        self.assertEqual(template["input"], {"layers": [1]})
        extra = self.apply(
            "task.create", name="放大", key="upscale", parent_id=group["id"]
        )
        self.assertEqual(
            self.summary()["child_ids"], [first["id"], second["id"], extra["id"]]
        )
        self.invalid("task.cancel", id=group["id"])
        self.invalid("task.update", id=normal["id"], parent_id=group["id"])
        self.apply("task.batch", action="cancel", ids=self.summary()["child_ids"])
        self.assertEqual(self.summary()["status"], "cancelled")
        self.assertEqual(normal["status"], "queued")

    def test_validation_is_atomic_including_expanded_template_size(self):
        template = self.apply(
            "template.create", name="大图", key="txt2img", input={"value": "x" * 190000}
        )
        ok = {"name": "有效子项"}
        for children in (
            None,
            [],
            "无效",
            [ok] * 101,
            [ok, None],
            [ok, {}],
            [ok, {"name": "嵌套", "children": [ok]}],
            [ok, {"name": "跨组", "parent_id": "G-10001"}],
            [ok, {"name": "伪造状态", "status": "running"}],
            [ok, {"name": "伪造时间", "queued_at": 0}],
            [ok, {"name": "未知产品", "product": "missing"}],
            [ok, {"name": "错误类型", "priority_card": 1}],
            [ok, {"name": "错误节点", "server": "unknown"}],
        ):
            self.invalid("task.create", name="主任务", key="txt2img", children=children)
        self.invalid(
            "task.create", name="主任务", template=template["id"], children=[ok] * 3
        )
        self.invalid(
            "task.create", name="主任务", key="txt2img", parent_id=None, children=[ok]
        )
        self.assertFalse(self.state["groups"] or self.state["tasks"])

    def test_group_id_does_not_shadow_an_existing_task(self):
        old = self.apply("task.create", name="历史任务", key="txt2img")
        old["id"] = "G-10001"
        group = self.apply(
            "task.create", name="新组", key="txt2img", children=[{"name": "甲"}]
        )
        self.assertNotEqual(old["id"], group["id"])
        self.assertNotIn(old["id"], group["child_ids"])

    def test_queued_edits_and_releases_reset_only_the_expected_clocks(self):
        group = self.apply(
            "task.create",
            name="宣传片",
            key="img2vid",
            children=[{"name": "普通", "priority": 4}, {"name": "优先", "priority": 1}],
        )
        a, b = group["child_ids"]
        self.now += 60
        self.apply("task.batch", ids=[a, b], action="update", product="pausewick")
        self.apply("task.update", id=b, priority_card=True)
        self.invalid("task.update", id=b, product="missing")
        self.invalid("task.batch", ids=[a, b], action="update", priority_card="true")
        self.assertEqual(self.claim()["id"], b)
        self.invalid("task.update", id=b, product="image")
        first = self.apply("task.update", id=a, held=False)
        self.assertEqual(first["product"], "pausewick")
        self.assertEqual(first["queued_at"], group["created"])
        self.apply("task.update", id=a, held=True)
        self.now += 1000
        self.apply("task.update", id=a, held=False, server=None)
        self.assertEqual(first["queued_at"], self.now)
        self.assertEqual(scheduler.preview(self.state, self.now)[0]["wait_seconds"], 0)

    def test_virtual_claims_retain_weighted_turns_between_ticks(self):
        self.state["_demo_tick"] = self.now
        self.node.update(simulated=True, cpu=0, usage=0, memory=0)
        self.apply(
            "task.create",
            name="多产品",
            key="txt2img",
            product="fictionwick",
            children=[
                {"name": "甲"},
                {"name": "乙"},
                {"name": "丙", "product": "pausewick"},
            ],
        )
        for task in self.state["tasks"]:
            task["_virtual"] = True
        monitor.simulate(self.state, self.now + 5)
        self.assertEqual(self.summary()["counts"]["running"], 1)
        monitor.simulate(self.state, self.now + 10)
        active = [t["product"] for t in self.state["tasks"] if t["status"] == "running"]
        self.assertCountEqual(active, ["fictionwick", "pausewick"])

    def test_product_change_revokes_only_the_old_products_card(self):
        task = self.apply(
            "task.create",
            name="封面",
            key="txt2img",
            product="image",
            priority_card=True,
        )
        ident = task["id"]
        self.apply("task.update", id=ident, product="image", priority=1)
        self.assertTrue(task["priority_card"])
        self.apply("task.update", id=ident, product="pausewick")
        self.assertFalse(task["priority_card"])
        self.assertFalse(scheduler.preview(self.state, self.now)[0]["priority_card"])
        self.assertIn("移除优先卡", self.state["events"][0]["detail"])
        self.apply("task.update", id=ident, product="image", priority_card=True)
        self.assertTrue(task["priority_card"])
        self.apply("task.update", id=ident, product="default", priority_card=False)
        self.assertFalse(task["priority_card"])

    def test_batch_product_change_checks_each_original_product(self):
        group = self.apply(
            "task.create",
            name="封面组",
            key="txt2img",
            product="image",
            priority_card=True,
            children=[
                {"name": "甲", "product": "image"},
                {"name": "乙", "product": "pausewick", "priority_card": True},
            ],
        )
        moved, same = group["child_ids"]
        self.assertTrue(all(t["priority_card"] for t in self.state["tasks"]))
        data = {"ids": [moved, same], "action": "update", "product": "pausewick"}
        operator = {"role": "operator", "permissions": access.ROLES["operator"]}
        access.authorize(operator, "task.batch", data)
        with self.assertRaises(access.AccessDenied):
            access.authorize(operator, "task.batch", {**data, "priority_card": True})
        self.invalid("task.batch", **{**data, "ids": [moved, "missing"]})
        self.apply("task.batch", **data)
        tasks = {t["id"]: t for t in self.state["tasks"]}
        self.assertFalse(tasks[moved]["priority_card"])
        self.assertTrue(tasks[same]["priority_card"])
        self.assertEqual(scheduler.preview(self.state, self.now)[0]["id"], same)
        self.apply(
            "task.batch",
            ids=[moved, same],
            action="update",
            product="image",
            priority_card=True,
        )
        self.assertTrue(all(t["priority_card"] for t in tasks.values()))


class DemoGroupTests(unittest.TestCase):
    def test_T012_AC1303_batch_summary_survives_api_reread(self):
        # T-012-05. Freeze the demo clock so no virtual worker runs between requests.
        root = self.enterContext(tempfile.TemporaryDirectory())
        db = str(Path(root) / "demo.sqlite3")
        client = create_app(
            {"TESTING": True, "DEMO": True, "DATABASE": db}
        ).test_client()
        now = int(time.time())
        self.enterContext(patch("app.time", SimpleNamespace(time=lambda: now)))
        demo_login(client, db)
        csrf = client.get("/api/state").json["csrf"]

        def post(verb, **data):
            res = client.post(
                "/api/action/task." + verb,
                headers={"X-CSRF-Token": csrf},
                json=data,
            )
            self.assertEqual(res.status_code, 200)
            return res.json["result"]

        group = post(
            "create",
            name="批量图册",
            key="txt2img",
            children=[{"name": "封面"}, {"name": "插图"}],
        )
        ids = group["child_ids"]
        self.assertEqual(len(ids), 2)
        for operation, changes, stage, attempt in (
            ("update", {"held": True}, "held", 1),
            ("update", {"held": False}, "queued", 1),
            ("cancel", {}, "cancelled", 1),
            ("retry", {}, "queued", 2),
        ):
            with self.subTest(operation=operation, stage=stage):
                post("batch", ids=ids, action=operation, **changes)
                state = client.get("/api/state").json
                current = next(g for g in state["groups"] if g["id"] == group["id"])
                detail = client.get("/api/tasks/" + group["id"]).json["result"]
                self.assertEqual(detail, current)
                self.assertEqual(current["child_ids"], ids)
                self.assertEqual(current["status"], stage)
                self.assertEqual(current["counts"][stage], 2)
                self.assertEqual(sum(current["counts"].values()), 2)
                self.assertEqual(current["progress"], 0)
                tasks = {t["id"]: t for t in state["tasks"]}
                for task_id in ids:
                    task = tasks[task_id]
                    self.assertEqual(task["parent_id"], group["id"])
                    self.assertEqual(task["attempt"], attempt)
                    self.assertEqual(task["held"], stage == "held")
                    self.assertEqual(
                        task["status"], "queued" if stage == "held" else stage
                    )

    def test_demo_upgrade_preserves_user_work_and_fixed_snapshot_waits(self):
        now = 1_700_000_000
        state = seed.demo(now)
        groups = task_groups.summaries(state)
        main = next(g for g in groups if g["id"] == "G-10001")
        self.assertEqual(main["progress"], 58)
        self.assertEqual(main["counts"]["running"], 2)
        self.assertEqual(main["counts"]["queued"], 1)
        self.assertEqual(main["counts"]["success"], 1)
        child_ids = [tid for group in groups for tid in group["child_ids"]]
        self.assertEqual(len(set(child_ids)), len(child_ids))
        state.pop("scheduler")
        state.pop("groups")
        for task in state["tasks"]:
            for key in (
                "product",
                "priority_card",
                "queued_at",
                "parent_id",
                "_demo_wait",
            ):
                task.pop(key, None)
        edited = next(t for t in state["tasks"] if t["id"] == "T-10479")
        edited.update(_virtual=True, held=True)
        cancelled = next(t for t in state["tasks"] if t["id"] == "T-10481")
        cancelled.update(status="cancelled", message="已取消", finished=now)
        user_task = dict(edited, id="T-10483", name="旧库真实提交")
        state["tasks"].insert(0, user_task)
        before = deepcopy([edited, cancelled, user_task])
        self.assertTrue(seed.upgrade_demo(state))
        self.assertEqual([edited, cancelled, user_task], before)
        self.assertFalse(seed.upgrade_demo(state))
        self.assertFalse(seed.upgrade_demo({"keep": 1}))
        later = now + 48 * 3600
        preview = {t["id"]: t for t in scheduler.preview(state, later)}
        card, old = preview["T-10482"], preview["T-10477"]
        self.assertTrue(card["priority_card"])
        self.assertLess(old["rank"], card["rank"])
        self.assertTrue(old["protected"])
        self.assertFalse(card["protected"])
        self.assertGreater(card["next_boost_at"], later)
        data = {"id": old["id"], "priority": 3}
        task = ops.apply(state, "task.update", data, "ops_admin", later)
        self.assertNotIn("_demo_wait", task)
        self.assertEqual(task["queued_at"], later)

    def test_nested_authorization_and_restricted_snapshot(self):
        user = {"role": "operator", "permissions": access.ROLES["operator"]}
        for field in ({"priority_card": True}, {"server": "s1"}):
            with self.assertRaises(access.AccessDenied):
                access.authorize(
                    user, "task.create", {"children": [{"name": "子项", **field}]}
                )
        state = seed.demo(1_700_000_000)
        self.assertFalse(access.snapshot(state, []).get("groups"))
        state["groups"][0]["legacy"] = {"host": "example"}
        group = access.snapshot(state, ["tasks.read"])["groups"][0]
        self.assertFalse(
            {"legacy", "server", "output", "input", "template"} & group.keys()
        )

    def test_demo_group_api_runs_only_children_and_exposes_current_summary(self):
        root = self.enterContext(tempfile.TemporaryDirectory())
        db = str(Path(root) / "demo.sqlite3")
        client = create_app(
            {"TESTING": True, "DEMO": True, "DATABASE": db}
        ).test_client()
        now = int(time.time())
        self.enterContext(patch("app.time", SimpleNamespace(time=lambda: now)))
        demo_login(client, db)
        csrf = client.get("/api/state").json["csrf"]
        res = client.post(
            "/api/action/task.create",
            headers={"X-CSRF-Token": csrf},
            json={
                "name": "分镜图",
                "key": "txt2img",
                "server": "s1",
                "children": [{"name": "甲"}, {"name": "乙", "priority_card": True}],
            },
        )
        self.assertEqual(res.status_code, 200)
        group = res.json["result"]
        a, b = group["child_ids"]
        path = "/api/tasks/" + group["id"]
        self.assertEqual(client.get(path).json["result"], group)
        now += 10
        state = client.get("/api/state").json
        tasks = {t["id"]: t for t in state["tasks"]}
        self.assertNotIn(group["id"], tasks)
        self.assertEqual(tasks[b]["status"], "running")
        self.assertEqual(tasks[a]["status"], "queued")
        self.assertEqual(tasks["T-10482"]["status"], "queued")
        for expected in (37, 50, 87, 100):
            now += 30
            state = client.get("/api/state").json
            current = next(g for g in state["groups"] if g["id"] == group["id"])
            self.assertEqual(current["progress"], expected)
            self.assertEqual(client.get(path).json["result"], current)
        self.assertEqual(current["status"], "success")
