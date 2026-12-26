"""Quality lifecycle through Flask and temporary SQLite, without a live worker."""

import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from app import store
from legacy import convert

if __package__:
    from . import test_api as api
else:
    import test_api as api


def image(width=1024):
    return {"files": ["out.png"], "artifacts": [{"file": "out.png", "width": width}]}


def spec(base=0, width=1024, *, key="txt2img", manual="", enabled=True):
    return {
        "key": key,
        "name": "检查成图宽度",
        "base": base,
        "enabled": enabled,
        "rules": [
            dict(source="output", path="artifacts.0.width", op="gte", value=width)
        ],
        "manual": manual,
        "example_input": {"prompt": "海报"},
        "example_output": image(width),
        "example_seconds": 5,
    }


class QualityFlowTest(unittest.TestCase):
    # Share the existing HTTP fixture without inheriting or rediscovering API tests.
    setUp = api.WorkspaceTest.setUp
    start = api.WorkspaceTest.start
    state = api.WorkspaceTest.state
    post = api.WorkspaceTest.post
    act = api.WorkspaceTest.act
    live = api.WorkspaceTest.live
    worker = api.WorkspaceTest.worker
    node = api.WorkspaceTest.node

    def ready(self):
        self.live()
        self.device = self.node()
        self.worker(*self.device, "heartbeat")

    def member(self, role):
        data = api.account(role, role)
        self.act("member.create", data)
        client = self.app.test_client()
        self.post("auth/login", data, client=client)
        return client

    def submit(self, key="txt2img"):
        data = dict(name="海报", key=key, input={"prompt": "白桦林", "width": 1024})
        return self.act("task.create", data)["id"]

    def claim(self, task, attempt=1):
        job = self.worker(*self.device, "claim")
        self.assertEqual((job["id"], job["attempt"]), (task, attempt))
        return job.get("quality_version")

    def report(self, task, attempt=1, *, status="success", output=None, expected=200):
        return self.worker(
            *self.device,
            "report",
            expected,
            task=task,
            attempt=attempt,
            status=status,
            progress=100 if status == "success" else 20,
            output=image() if output is None else output,
        )

    def detail(self, row, client=None):
        res = (client or self.client).get("/api/evaluations/" + row["id"])
        self.assertEqual(res.status_code, 200)
        return res.json["result"]

    def test_claim_pins_version_and_revisions_leave_history_unchanged(self):
        self.ready()
        first = self.submit()
        self.act("quality.publish", spec())
        self.assertEqual(self.claim(first), 1)
        self.act("quality.publish", spec(1, 2048))
        self.now += 7
        self.report(first)
        row = self.state()["evaluations"][0]
        self.assertFalse({"input", "output", "checks"} & row.keys())
        original = self.detail(row)
        self.assertEqual(
            (row["version"], row["decision"], row["seconds"]), (1, "pass", 7)
        )
        self.assertEqual(original["checks"][0]["value"], 1024)
        self.assertEqual(original["input"]["prompt"], "白桦林")
        self.assertEqual(original["output"], image())
        second = self.submit()
        self.assertEqual(self.claim(second), 2)
        self.assertEqual(self.report(second)["status"], "success")
        newer = self.state()["evaluations"][0]
        self.assertEqual((newer["decision"], newer["version"]), ("fail", 2))
        self.act("quality.publish", spec(2, enabled=False))
        self.start()
        self.post("auth/login", api.account("admin"))
        self.assertEqual(self.detail(row), original)
        self.assertEqual(self.state()["evaluations"], [newer, row])

    def test_preview_never_persists_and_invalid_publications_roll_back(self):
        self.live()
        before = self.state()
        bad = spec() | {"example_output": image(320)}
        trial = self.act("quality.preview", bad)
        self.assertEqual((trial["decision"], trial["passed"]), ("fail", 0))
        self.assertEqual(self.act("quality.preview", spec())["decision"], "pass")
        self.act("quality.publish", bad, 400)
        self.assertEqual(self.state(), before)
        published = self.act("quality.publish", spec())
        self.act("quality.publish", spec(0, 2048), 400)
        self.assertEqual(self.state()["standards"], [published])

    def test_failed_task_retry_retains_failed_attempt_and_repins_current_rules(self):
        self.ready()
        self.act("quality.publish", spec())
        task = self.submit()
        self.claim(task)
        self.report(task, status="failed", output={"partial": True})
        previous = self.state()["evaluations"][0]
        self.assertEqual((previous["decision"], previous["total"]), ("error", 0))
        self.act("quality.backfill", {"id": previous["id"], "version": 1}, 400)
        self.act("task.retry", {"id": task})
        self.act("quality.publish", spec(1, 2048))
        self.assertEqual(self.claim(task, 2), 2)
        self.report(task, 1, expected=400)
        self.report(task, 2, output=image(2048))
        self.report(task, 2, expected=400)
        current, old = self.state()["evaluations"]
        self.assertEqual((current["task"], current["attempt"]), (task, 2))
        self.assertEqual((current["decision"], current["version"]), ("pass", 2))
        self.assertEqual(old, previous)
        self.assertEqual(self.detail(old)["output"], {"partial": True})

    def test_batch_cancellation_records_only_started_attempts(self):
        self.ready()
        self.act("quality.publish", spec())
        running = self.submit()
        self.claim(running)
        waiting = self.submit()
        self.report(running, status="running", output={"prompt_id": "early"})
        self.assertEqual(self.state()["evaluations"], [])
        self.now += 3
        self.act("task.batch", dict(action="cancel", ids=[running, waiting]))
        self.report(running, expected=400)
        (row,) = self.state()["evaluations"]
        self.assertEqual((row["decision"], row["seconds"]), ("cancelled", 3))
        self.assertEqual((row["task"], row["attempt"]), (running, 1))
        self.assertEqual(self.detail(row)["output"], {"prompt_id": "early"})
        self.act("task.retry", {"id": running})
        self.claim(running, 2)
        self.report(running, 2)
        retry, cancelled = self.state()["evaluations"]
        self.assertEqual((retry["attempt"], retry["decision"]), (2, "pass"))
        self.assertEqual(cancelled, row)

    def test_timeout_records_once_and_ignores_stale_completion(self):
        self.ready()
        self.act("quality.publish", spec())
        task = self.submit()
        self.claim(task)
        self.now += 91
        (expired,) = self.state()["evaluations"]
        self.assertIn("超时", expired["reason"])
        self.assertEqual((expired["decision"], expired["seconds"]), ("error", 91))
        self.act("task.retry", {"id": task})
        self.worker(*self.device, "heartbeat")
        self.claim(task, 2)
        self.report(task, expected=400)
        self.report(task, 2)
        retried, first = self.state()["evaluations"]
        self.assertEqual((retried["decision"], retried["attempt"]), ("pass", 2))
        self.assertEqual(first, expired)

    def test_review_permissions_and_single_decision(self):
        self.ready()
        viewer = self.member("viewer")
        operator = self.member("operator")
        draft = spec(manual="检查主体是否清晰")
        for client in (viewer, operator):
            self.act("quality.publish", draft, 403, client=client)
        self.act("quality.preview", draft, 403, client=viewer)
        trial = self.act("quality.preview", draft, client=operator)
        self.assertEqual(trial["decision"], "review")
        self.act("quality.publish", draft)
        task = self.submit()
        self.claim(task)
        self.report(task)
        (row,) = self.state()["evaluations"]
        self.assertEqual(self.detail(row, viewer)["decision"], "review")
        url = "/api/evaluations/" + row["id"]
        self.assertEqual(self.app.test_client().get(url).status_code, 401)
        review = dict(id=row["id"], passed=False, note="主体模糊")
        self.act("quality.review", review, 403, client=viewer)
        self.act("quality.review", review | {"note": " "}, 400, client=operator)
        self.act("quality.review", review, client=operator)
        self.act("quality.review", review | {"passed": True}, 400)
        result = self.detail(row)
        self.assertEqual((result["decision"], result["reason"]), ("fail", "主体模糊"))
        self.assertEqual(result["review"]["actor"], "operator")
        self.assertFalse(result["review"]["passed"])
        self.assertEqual(self.state()["tasks"][0]["status"], "success")

    def test_competing_reviews_commit_one_outcome_and_one_event(self):
        self.ready()
        other = self.member("operator")
        self.act("quality.publish", spec(manual="辨认输出内容"))
        task = self.submit()
        self.claim(task)
        self.report(task)
        (row,) = self.state()["evaluations"]

        def send(client, passed):
            return client.post(
                "/api/action/quality.review",
                headers={"X-CSRF-Token": self.state(client)["csrf"]},
                json=dict(id=row["id"], passed=passed, note="人工检查"),
            ).status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            codes = list(pool.map(send, (self.client, other), (True, False)))
        self.assertCountEqual(codes, [200, 400])
        review = self.detail(row)["review"]
        self.assertEqual(review["passed"], codes[0] == 200)
        events = [e for e in self.state()["events"] if e["action"] == "人工复核"]
        self.assertEqual([e["actor"] for e in events], [review["actor"]])

    def test_unconfigured_tool_requires_explicit_backfill_at_current_version(self):
        self.ready()
        viewer = self.member("viewer")
        operator = self.member("operator")
        key = "custom-render"
        task = self.submit(key)
        self.assertIsNone(self.claim(task))
        # Even the first publication must not change an already running job.
        self.act("quality.publish", spec(key=key))
        self.report(task)
        (row,) = self.state()["evaluations"]
        self.assertEqual((row["decision"], row["version"]), ("unrated", None))
        request = {"id": row["id"], "version": 1}
        self.act("quality.backfill", request, 403, client=viewer)
        self.act("quality.publish", spec(1, key=key, enabled=False))
        self.act("quality.backfill", request | {"version": 2}, 400)
        another = self.submit(key)
        self.assertIsNone(self.claim(another))
        self.report(another)
        self.act("quality.publish", spec(2, 2048, key=key))
        self.act("quality.backfill", request, 400)
        latest = request | {"version": 3}
        self.act("quality.backfill", latest, client=operator)
        self.act("quality.backfill", latest, 400)
        untouched, rated = self.state()["evaluations"]
        self.assertEqual(untouched["decision"], "unrated")
        self.assertEqual((rated["decision"], rated["version"]), ("fail", 3))
        self.assertEqual(rated["backfill"]["actor"], "operator")
        self.assertEqual(self.detail(rated)["output"], image())

    def test_completion_and_scoring_share_one_transaction(self):
        self.ready()
        self.act("quality.publish", spec())
        task = self.submit()
        self.claim(task)
        before = self.state()
        with patch("app.quality._log_result", side_effect=ValueError("测试回滚")):
            self.report(task, expected=400)
        self.assertEqual(self.state(), before)
        self.report(task)
        self.assertEqual(self.state()["evaluations"][0]["decision"], "pass")

    def test_imported_success_has_no_invented_image_metadata_or_duplicate_rows(self):
        self.start()
        legacy = {
            "task": "txt2img",
            "status": "success",
            "input": {"width": 1024},
            "output": {"files": ["original.png"]},
            "retry": 2,
        }
        with self.app.app_context(), store.transaction() as (_, snapshot):
            snapshot.update(convert({"tasks": [legacy]}, self.now))
        self.post("auth/setup", api.account("admin"))
        (row,) = self.state()["evaluations"]
        self.assertEqual((row["attempt"], row["decision"]), (3, "unrated"))
        self.assertFalse(row["simulated"])
        self.assertIsNone(row["seconds"])
        self.act("quality.publish", spec())
        self.act("quality.backfill", dict(id=row["id"], version=1))
        self.start()
        self.post("auth/login", api.account("admin"))
        (after,) = self.state()["evaluations"]
        self.assertEqual(after["id"], row["id"])
        self.assertEqual(after["decision"], "fail")
        self.assertEqual(self.detail(after)["output"], legacy["output"])

    def test_demo_scores_virtual_runs_and_reset_restores_seed_only(self):
        self.start(demo=True)
        initial = self.state()
        self.assertEqual(
            {s["key"] for s in initial["standards"]},
            {t["key"] for t in initial["templates"]},
        )
        self.assertTrue(initial["evaluations"])
        self.assertTrue(all(r["simulated"] for r in initial["evaluations"]))
        template = next(t for t in initial["templates"] if t["key"] == "txt2img")
        job = self.act("task.create", dict(name="测试海报", template=template["id"]))
        self.now += 5
        self.assertEqual(self.state()["tasks"][0]["status"], "running")
        self.now += 30
        self.state()
        self.now += 30
        row = self.state()["evaluations"][0]
        self.assertEqual((row["task"], row["decision"]), (job["id"], "review"))
        result = self.detail(row)
        self.assertTrue(result["output"]["simulated"])
        self.assertEqual(
            result["output"]["artifacts"][0]["width"], result["input"]["width"]
        )
        self.act("demo.reset")
        rows = self.state()["evaluations"]
        self.assertEqual(len(rows), len(initial["evaluations"]))
        self.assertNotIn(job["id"], [r["task"] for r in rows])
