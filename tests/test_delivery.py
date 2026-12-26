"""Check lease-bound media access and the real CPU compositor on a disposable workspace."""

import os
import subprocess
import sys
import threading
import unittest
from pathlib import Path

import video_worker

if __package__:
    from . import test_assets as library
    from . import test_media as files
else:
    import test_assets as library
    import test_media as files


class DeliveryTest(unittest.TestCase):
    for _helper in ("setUp", "start", "state", "post", "act", "live", "worker", "node", "add", "member"):
        locals()[_helper] = getattr(library.AssetTest, _helper)

    def prepare(self, key="img2vid", name="video-node"):
        self.live()
        self.key = key
        self.act("tool.create", dict(name="创意短片", key=key, kind="worker", input={}, output={}))
        server = self.act("server.create", dict(
            name=name, host="localhost:8000", capabilities=[dict(name=key)]
        ))
        self.sid = server["id"]
        self.token = self.act("token.issue", dict(id=self.sid))["token"]
        self.support = dict(keys=[key], asset_inputs={key: ["portrait", "video"]})
        self.worker(self.sid, self.token, "heartbeat", **self.support)
        self.node_client = self.app.test_client()
        self.hdr = {"Authorization": "Bearer " + self.token}

    def claim(self):
        return self.worker(self.sid, self.token, "claim", **self.support)

    def submit(self):
        self.video, self.portrait = self.add(), self.add("portrait")
        self.job = self.act("task.create", dict(
            name="片段", key=self.key, asset_ids=[self.portrait["id"], self.video["id"]],
            input={"seed": 503},
        ))
        return self.claim()

    def get(self, url, **headers):
        return self.node_client.get(url, headers=self.hdr | headers)

    def test_files_are_scoped_to_running_attempt_and_assigned_token(self):
        self.prepare()
        claim = self.submit()
        self.assertEqual(claim["input"], self.job["input"])
        self.assertNotIn("asset_ids", claim)
        self.assertNotIn("/api/worker/assets/", str(self.state()))
        self.assertEqual(self.state()["asset_modes"][self.key], [["portrait", "video"]])
        other = self.node("other")[1]
        for kind, original, content in [("video", self.video, files.MP4), ("portrait", self.portrait, files.PNG)]:
            item = claim["assets"][kind]
            url = item["url"]
            self.assertEqual(item["id"], original["id"])
            self.assertEqual(self.get(url).data, content)
            partial = self.get(url, Range="bytes=0-31")
            self.assertEqual(partial.status_code, 206)
            self.assertEqual(partial.data, content[:32])
            self.assertEqual(partial.headers["Cache-Control"], "no-store")
            self.assertEqual(self.get(url, Authorization="Bearer " + other).status_code, 403)
            self.assertEqual(self.client.get(url).status_code, 403)
            self.assertEqual(self.get(url.replace("/1/", "/2/")).status_code, 403)
            self.assertEqual(self.get(url.replace(claim["id"], "T-99999")).status_code, 403)
            self.assertEqual(self.get(url, Origin="https://other.example").status_code, 403)
            self.assertEqual(self.get(original["url"]).status_code, 401)
        self.assertEqual(self.get(url.replace("/portrait", "/unknown")).status_code, 403)
        self.act("task.cancel", {"id": self.job["id"]})
        self.assertEqual(self.get(url).status_code, 403)
        self.act("task.retry", {"id": self.job["id"]})
        retry = self.claim()
        self.assertEqual(retry["attempt"], 2)
        self.assertEqual(self.get(url).status_code, 403)
        fresh = retry["assets"]["portrait"]["url"]
        self.assertEqual(self.get(fresh).data, files.PNG)
        self.worker(self.sid, self.token, "report", task=retry["id"], attempt=2,
                    status="success", progress=100)
        self.assertEqual(self.get(fresh).status_code, 403)

    def test_expired_lease_and_revoked_access(self):
        self.prepare()
        url = self.submit()["assets"]["portrait"]["url"]
        self.now += 90
        self.assertEqual(self.get(url).status_code, 403)
        self.now -= 90
        self.act("asset.update", {"id": self.portrait["id"], "enabled": False})
        self.assertEqual(self.get(url).status_code, 403)
        self.act("asset.update", {"id": self.portrait["id"], "enabled": True})
        self.assertEqual(self.get(url).status_code, 200)
        self.act("token.revoke", {"id": self.sid})
        self.assertEqual(self.get(url).status_code, 403)

    def test_assessment_uses_original_without_copying_or_exposing_it(self):
        self.prepare()
        self.act("quality.publish", {"key": self.key, "name": "画面", "manual": "核对人像"})
        task = self.submit()
        self.worker(self.sid, self.token, "report", task=task["id"], attempt=1, status="success",
                    progress=100, output={"files": ["clip.mp4"]})
        row = self.state()["evaluations"][0]
        media = files.MediaTest.infos(self, row)
        self.assertEqual(media["input"]["url"], self.portrait["url"])
        self.assertEqual(media["template_video"]["url"], self.video["url"])
        self.assertEqual(self.client.get(files.url(row) + "/input").status_code, 404)
        self.assertEqual(files.MediaTest.upload(self, row).status_code, 400)
        self.assertEqual(files.MediaTest.upload(self, row, "output", files.MP4,
                                                "clip.mp4", "video/mp4").status_code, 200)
        _, reviewer = self.member("reader", "tester", permissions=["quality.review"])
        read = reviewer.get(files.url(row)).json["result"]
        self.assertIsNone(read["input"])
        self.assertNotIn("template_video", read)
        self.assertEqual(reviewer.get(self.portrait["url"]).status_code, 403)
        decision = {"id": row["id"], "passed": True, "note": "输入与成片一致"}
        self.act("quality.review", decision, 403, client=reviewer)
        self.act("quality.review", decision)
        self.assertEqual(self.state()["evaluations"][0]["decision"], "pass")

    def test_single_asset_cannot_open_another_role_or_environment(self):
        self.prepare()
        self.support["asset_inputs"][self.key] = ["video"]
        self.worker(self.sid, self.token, "heartbeat", **self.support)
        self.act("task.create", dict(name="短片", key=self.key, asset_ids=[self.add()["id"]]))
        url = self.claim()["assets"]["video"]["url"]
        self.assertEqual(self.get(url).data, files.MP4)
        self.assertEqual(self.get(url.replace("/video", "/portrait")).status_code, 403)
        self.database = str(Path(self.database).with_name("different.sqlite3"))
        self.live()
        self.assertEqual(self.client.get(url, headers=self.hdr).status_code, 403)

    @unittest.skipUnless(os.getenv("GCBD_VIDEO_INTEGRATION") == "1",
                         "Opt in to localhost, OpenCV and H.264 with GCBD_VIDEO_INTEGRATION=1")
    def test_real_video_worker_over_http(self):
        import cv2
        import numpy as np
        from werkzeug.serving import make_server

        self.prepare(key=video_worker.KEY)
        server = make_server("127.0.0.1", 0, self.app)
        self.addCleanup(server.server_close)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(server.shutdown)
        env = dict(os.environ, GCBD_URL=f"http://127.0.0.1:{server.server_port}",
                   GCBD_NODE_ID=self.sid, GCBD_WORKER_TOKEN=self.token)
        work = Path(self.database).parent
        expected = {}
        for i, (bg, fg, corner) in enumerate([
            ((180, 40, 20), (30, 220, 245), "top-left"),
            ((20, 40, 195), (195, 205, 40), "bottom-right"),
        ]):
            source = str(work / "sample.mp4")
            writer = cv2.VideoWriter(source, cv2.VideoWriter_fourcc(*"avc1"), 12, (320, 180))
            self.assertTrue(writer.isOpened())
            for frame in range(24):
                pixels = np.full((180, 320, 3), bg, np.uint8)
                pixels[80:100, 60 + frame*5:75 + frame*5] = 255
                writer.write(pixels)
            writer.release()
            image = np.full((80, 80, 3), fg, np.uint8)
            ok, buf = cv2.imencode(".png", image)
            self.assertTrue(ok)
            template = self.add(file=(Path(source).read_bytes(), "a.mp4", "video/mp4"))
            still = self.add("portrait", file=(buf.tobytes(), "b.png", "image/png"))
            ids = [template["id"], still["id"]]
            task = self.act("task.create", dict(name="相同片名", key=self.key,
                            input=dict(corner=corner), asset_ids=ids[::-1] if i else ids))
            expected[task["id"]] = bg, fg, corner

        for _ in expected:
            proc = subprocess.run([sys.executable, "-B", str(Path(video_worker.__file__)), "--once"],
                                  timeout=45, env=env, capture_output=True)
            self.assertEqual(proc.returncode, 0, proc.stderr.decode()[-400:])
            self.assertIn(b"success", proc.stdout)
        rows = self.state()["evaluations"]
        self.assertEqual({r["task"] for r in rows}, set(expected))
        for row in rows:
            bg, fg, corner = expected[row["task"]]
            info = files.MediaTest.infos(self, row)
            self.assertEqual(info["output"]["source"], "worker")
            self.assertEqual(info["input"]["source"], "asset")
            clip = self.client.get(info["output"]["url"])
            self.assertEqual(clip.content_type, "video/mp4")
            target = work / (row["task"] + ".mp4")
            target.write_bytes(clip.data)
            reader = cv2.VideoCapture(str(target))
            try:
                self.assertEqual(int(reader.get(cv2.CAP_PROP_FRAME_COUNT)), 24)
                for _ in range(24):
                    ok, frame = reader.read()
                    self.assertTrue(ok)
                    top = tuple(frame[34, 34])
                    bottom = tuple(frame[-34, -34])
                    for got, wanted in zip((top, bottom), (fg, bg) if corner == "top-left" else (bg, fg)):
                        np.testing.assert_allclose(got, wanted, atol=12)
            finally:
                reader.release()
            self.assertEqual(self.get(f"/api/worker/assets/{row['task']}/1/video").status_code, 403)
