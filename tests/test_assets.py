"""Asset previews and per-attempt attribution in disposable SQLite workspaces."""

import io
import unittest
from urllib.parse import quote

from app import store

if __package__:
    from . import test_access as users
    from . import test_api as api
    from . import test_audit as audit
    from . import test_media as files
else:
    import test_access as users
    import test_api as api
    import test_audit as audit
    import test_media as files


class AssetTest(unittest.TestCase):
    setUp = api.WorkspaceTest.setUp
    start = api.WorkspaceTest.start
    state = api.WorkspaceTest.state
    live = api.WorkspaceTest.live
    post = api.WorkspaceTest.post
    act = api.WorkspaceTest.act
    node = api.WorkspaceTest.node
    worker = api.WorkspaceTest.worker
    member = users.AccessTest.member
    history = audit.AuditTest.history
    change = audit.AuditTest.change
    ranges = files.MediaTest.ranges

    def video_node(self, *keys):
        node = self.node()
        self.act("server.update", {
            "id": node[0], "capabilities": [{"name": k} for k in keys],
        })
        advertised = {"keys": list(keys), "asset_inputs": {k: ["video"] for k in keys}}
        self.worker(*node, "heartbeat", **advertised)
        return node, advertised

    def add(
        self,
        kind="video",
        *,
        client=None,
        file=None,
        name="测试素材",
        status=200,
        csrf=None,
    ):
        client = client or self.client
        # The portrait fixture exercises image handling without any personal photos.
        data, filename, mime = file or (
            (files.MP4, "clip.mp4", "video/mp4")
            if kind == "video"
            else (files.PNG, "fixture.png", "image/png")
        )
        reply = client.post(
            "/api/assets",
            headers={
                "X-CSRF-Token": self.state(client)["csrf"] if csrf is None else csrf,
                "X-Change-Reason": quote("验证素材归属"),
            },
            data={
                "file": (io.BytesIO(data), filename, mime),
                "kind": kind,
                "name": name,
                "description": "仅用于本次验证",
            },
        )
        reply.request.input_stream.close()
        self.assertEqual(reply.status_code, status, reply.get_data(as_text=True)[:300])
        self.assertEqual(reply.json["ok"], status == 200)
        return reply.json.get("result")

    def test_upload_playback_rename_and_workspace_isolation(self):
        self.live()
        self.assertEqual(self.client.get("/admin/assets").status_code, 200)
        video = self.add()
        still = self.add("portrait", name="图片素材")
        created = self.history(action="asset.create")["items"][0]
        self.assertEqual(created["target"], still["id"])
        self.assertEqual(created["reason"], "验证素材归属")
        self.assertNotIn("fixture.png", str(created))
        self.assertEqual(video["size"], len(files.MP4))
        self.assertEqual(still["mime"], "image/png")
        self.ranges(self.client, video["url"])
        self.assertEqual(self.client.get(still["url"]).data, files.PNG)
        self.assertEqual(self.app.test_client().get(video["url"]).status_code, 401)
        foreign = self.client.get(
            video["url"], headers={"Origin": "https://other.example"}
        )
        self.assertEqual(foreign.status_code, 403)
        edit = {"id": video["id"], "name": "新名称", "description": "变更标题"}
        self.act("asset.update", edit | {"kind": "portrait"}, 400)
        self.act("asset.update", edit | {"url": still["url"]}, 400)
        row = self.change("asset.update", edit, "标题修订")
        self.assertEqual(row["reason"], "标题修订")
        self.start()
        self.post("auth/login", api.account("admin"))
        saved = {a["id"]: a for a in self.state()["assets"]}
        self.assertEqual(saved[video["id"]]["name"], edit["name"])
        self.assertEqual(saved[video["id"]]["url"], video["url"])
        self.assertEqual(self.client.get(video["url"]).data, files.MP4)
        self.database += ".other"
        self.live()
        self.assertEqual(self.state()["assets"], [])
        self.assertEqual(self.client.get(video["url"]).status_code, 404)

    def test_reject_bad_content_and_cross_kind_uploads(self):
        self.live()
        self.add(csrf="invalid", status=403)
        for kind, content in [
            ("video", (files.PNG, "first.png", "image/png")),
            ("portrait", (files.MP4, "clip.mp4", "video/mp4")),
            ("portrait", (files.MP4, "picture.png", "image/png")),
            ("video", (files.MP4[:32], "clip.mp4", "video/mp4")),
            ("video", (files.MP4, "clip.mp4", "image/png")),
            ("other", (files.PNG, "picture.png", "image/png")),
        ]:
            with self.subTest(kind=kind, filename=content[1]):
                self.add(kind, file=content, status=400)
        self.add(name=" ", status=400)
        self.assertEqual(self.state()["assets"], [])

    def test_read_grants_do_not_follow_task_rights(self):
        self.live()
        _, designer = self.member("designer", "designer")
        _, tester = self.member("tester", "tester")
        _, operator = self.member("operator", "operator")
        _, limited = self.member(
            "limited", "viewer", permissions=["tasks.write", "quality.read"]
        )
        video = self.add(client=designer)
        disable = {"id": video["id"], "enabled": False}
        for account in (tester, operator):
            self.assertEqual(account.get(video["url"]).status_code, 200)
            self.act("asset.update", disable, 403, client=account)
        self.add(client=operator, status=403)
        self.assertEqual(self.state(limited)["assets"], [])
        self.assertEqual(limited.get(video["url"]).status_code, 403)
        args = dict(name="剪辑", key="img2vid", asset_ids=[video["id"]])
        self.act("task.create", args, 403, client=limited)
        self.act(
            "task.create",
            dict(name="任务组", key="img2vid", children=[args]),
            403,
            client=limited,
        )
        job = self.act("task.create", args, client=operator)
        self.act("task.cancel", {"id": job["id"]})
        self.assertNotIn(video["id"], str(self.state(limited)))
        detail = limited.get("/api/tasks/" + job["id"]).json["result"]
        self.assertNotIn(video["id"], str(detail))
        self.act("task.retry", {"id": job["id"]}, 403, client=limited)
        plain = self.act("task.create", dict(name="无素材", key="img2vid"), client=limited)
        self.act("task.cancel", {"id": plain["id"]}, client=limited)
        self.act(
            "task.batch",
            {"action": "retry", "ids": [plain["id"], job["id"]]},
            403,
            client=limited,
        )
        self.assertEqual({t["status"] for t in self.state()["tasks"]}, {"cancelled"})
        self.act("task.retry", {"id": plain["id"]}, client=limited)

    def test_children_inherit_assets_and_invalid_assignments_roll_back(self):
        self.live()
        video, still = self.add(), self.add("portrait", name="测试图片")
        another = self.add(name="另一段视频")
        ids = [video["id"], still["id"]]
        args = dict(name="组", key="img2vid", asset_ids=ids)
        for invalid in [
            ["unknown"],
            [ids[0], ids[0]],
            [ids[0], another["id"]],
            ids[0],
            [{}],
        ]:
            with self.subTest(invalid=invalid):
                first, second = {"name": "一"}, {"name": "二", "asset_ids": invalid}
                self.act("task.create", args | {"children": [first, second]}, 400)
        self.assertEqual(self.state()["tasks"], [])
        self.assertEqual(self.state()["groups"], [])
        items = [{"name": "一"}, {"name": "二", "asset_ids": [ids[1]]}]
        self.act("task.create", args | {"children": items})
        children = {t["name"]: t for t in self.state()["tasks"]}
        self.assertCountEqual(children["一"]["asset_ids"], ids)
        self.assertEqual(children["二"]["asset_ids"], [ids[1]])
        self.act("asset.update", {"id": ids[0], "enabled": False})
        self.act("task.create", args, 400)
        self.assertEqual(len(self.state()["tasks"]), 2)
        self.assertEqual(self.client.get(video["url"]).data, files.MP4)

    def test_attempts_are_counted_once_and_unstarted_jobs_do_not_count(self):
        self.live()
        asset = self.add()
        args = dict(name="测试", key="img2vid", asset_ids=[asset["id"]])
        node, advertised = self.video_node("img2vid")
        never_started = self.act("task.create", args)
        self.act("task.cancel", {"id": never_started["id"]})
        task = self.act("task.create", args)
        self.assertEqual(self.state()["assets"][0]["stats"]["all"]["calls"], 0)
        for attempt, status in [(1, "failed"), (2, "success")]:
            if attempt == 2:
                self.act("asset.update", {"id": asset["id"], "enabled": False})
                self.act("task.retry", {"id": task["id"]}, 400)
                self.act("asset.update", {"id": asset["id"], "enabled": True})
                self.act("task.retry", {"id": task["id"]})
            claim = self.worker(*node, "claim", **advertised)
            self.assertEqual(claim["attempt"], attempt)
            self.assertEqual(claim["assets"]["video"]["id"], asset["id"])
            self.assertNotIn("asset_ids", claim)
            stats = self.state()["assets"][0]["stats"]["all"]
            self.assertEqual((stats["calls"], stats["running"]), (attempt, 1))
            report = dict(task=task["id"], attempt=attempt, status=status, progress=5)
            reply = self.worker(*node, "report", **report)
            self.assertNotIn(asset["id"], str(reply))
        state = self.state()
        rows = state["evaluations"]
        self.assertEqual({r["attempt"] for r in rows}, {1, 2})
        for row in rows:
            self.assertEqual(row["asset_ids"], args["asset_ids"])
            full = self.client.get("/api/evaluations/" + row["id"]).json["result"]
            self.assertEqual(full["asset_ids"], args["asset_ids"])
        _, limited = self.member("limited", "viewer", permissions=["quality.read"])
        for row in rows:
            detail = limited.get("/api/evaluations/" + row["id"]).json["result"]
            self.assertNotIn(asset["id"], str(detail))
        self.assertNotIn(asset["id"], str(self.state(limited)))
        running = self.act("task.create", args)
        self.worker(*node, "claim", **advertised)
        self.act("task.cancel", {"id": running["id"]})
        totals = self.state()["assets"][0]["stats"]
        counts = dict(calls=3, failed=1, success=1, cancelled=1, running=0)
        for window in ("all", "week"):
            for key, count in counts.items():
                self.assertEqual(totals[window][key], count)
        self.now += 8 * 86400
        older = self.state()["assets"][0]["stats"]
        self.assertEqual(older["all"], totals["all"])
        self.assertEqual(older["week"]["calls"], 0)

    def test_results_follow_the_selected_asset_not_key_or_verdict(self):
        self.live()
        node, advertised = self.video_node("img2vid", "custom.video")
        plain_node = self.node("gpu2")
        self.worker(*plain_node, "heartbeat", keys=["img2vid"])
        first, second = self.add(name="片段一"), self.add(name="片段二")
        self.act("quality.publish", {"key": "img2vid", "name": "复核", "manual": "核对首帧"})

        def finish(key, asset):
            args = dict(name="同名", key=key, input={"prompt": "山谷"})
            if asset:
                args["asset_ids"] = [asset["id"]]
            task = self.act("task.create", args)
            if asset:
                claim = self.worker(*node, "claim", **advertised)
                self.assertEqual(claim["assets"]["video"]["id"], asset["id"])
            else:
                self.assertEqual(self.worker(*node, "claim", **advertised), {})
                claim = self.worker(*plain_node, "claim", keys=["img2vid"])
                self.assertNotIn("assets", claim)
            self.assertEqual(claim["input"], args["input"])
            self.assertNotIn("asset_ids", claim)
            self.worker(*(node if asset else plain_node), "report", task=task["id"], attempt=1, status="success",
                        progress=100, output={"files": ["clip.mp4"]})
            return next(r for r in self.state()["evaluations"] if r["task"] == task["id"])

        for asset, passed in [(first, False), (second, True)]:
            row = finish("img2vid", asset)
            self.assertIsNone(files.MediaTest.infos(self, row)["output"])
            self.assertEqual(files.MediaTest.upload(self, row).status_code, 200)
            self.assertEqual(files.MediaTest.upload(
                self, row, "output", files.MP4, "out.mp4", "video/mp4"
            ).status_code, 200)
            output = files.MediaTest.infos(self, row)["output"]
            self.assertEqual(output["url"], files.url(row) + "/output")
            self.assertNotEqual(output["url"], asset["url"])
            self.act("quality.review", dict(id=row["id"], passed=passed, note="核对画面"))

        unrated = finish("custom.video", first)
        self.assertIsNone(files.MediaTest.infos(self, unrated)["output"])
        self.assertEqual(unrated["decision"], "unrated")
        self.assertFalse(finish("img2vid", None).get("asset_ids"))
        state = self.state()
        for asset, decisions in [(first, ["fail", "unrated"]), (second, ["pass"])]:
            linked = [r for r in state["evaluations"] if asset["id"] in r.get("asset_ids", [])]
            self.assertCountEqual([r["decision"] for r in linked], decisions)
            stats = next(a["stats"]["all"] for a in state["assets"] if a["id"] == asset["id"])
            self.assertEqual(stats["calls"], len(decisions))
            self.assertEqual(stats["success"], len(decisions))

    def migrate_demo(self, *, collision=False, old_title=False):
        self.start(demo=True)
        self.state()  # Materialize the lazily initialized historical evaluations.
        with self.app.app_context(), store.transaction() as (_, state):
            state.pop("assets", None)
            for field, task in [("tasks", "id"), ("evaluations", "task")]:
                for item in state[field]:
                    item.pop("asset_ids", None)
                    if old_title and item[task] == "T-10446":
                        item["name"] = "深海来信运镜短片"
                    if collision and item[task] == "T-10446":
                        item["simulated"] = False
        self.start(demo=True)
        return self.state()

    def test_migration_does_not_attribute_real_jobs_by_id(self):
        migrated = self.migrate_demo(collision=True)
        self.assertEqual(migrated["assets"], [])
        stale = self.client.get("/api/assets/asset-demo-valley/file")
        self.assertEqual(stale.status_code, 404)
        for key in ("tasks", "evaluations"):
            self.assertFalse(any(item.get("asset_ids") for item in migrated[key]))

    def test_older_fixture_keeps_its_title_and_explicit_sample_clip(self):
        before = self.migrate_demo(old_title=True)
        self.assertEqual(before["assets"][0]["stats"]["all"]["calls"], 1)
        row = next(r for r in before["evaluations"] if r["task"] == "T-10446")
        self.assertEqual(row["name"], "深海来信运镜短片")
        self.assertEqual(row["asset_ids"], [before["assets"][0]["id"]])
        self.assertEqual(files.MediaTest.infos(self, row)["output"]["source"], "demo")

    def test_demo_seed_migration_and_reset(self):
        before = self.migrate_demo()
        self.assertEqual([a["kind"] for a in before["assets"]], ["video"])
        demo = before["assets"][0]
        self.assertEqual(demo["stats"]["all"]["calls"], 1)
        self.assertEqual(self.client.get(demo["url"]).data, files.MP4)
        for field, task in [("tasks", "id"), ("evaluations", "task")]:
            linked = [
                r[task] for r in before[field] if demo["id"] in r.get("asset_ids", [])
            ]
            self.assertEqual(linked, ["T-10446"])
        own = self.add("portrait", name="临时图片")
        self.act("demo.reset")
        self.assertEqual([a["id"] for a in self.state()["assets"]], [demo["id"]])
        self.assertEqual(self.client.get(own["url"]).status_code, 404)
