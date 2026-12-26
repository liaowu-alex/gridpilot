"""T-001. Real Flask sessions and per-test SQLite files. No external services."""

import io
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import worker
from app import media, store

if __package__:
    from . import test_api as api
    from . import test_quality_flow as flow
else:
    import test_api as api
    import test_quality_flow as flow


PNG = (media.SAMPLE_DIR / "original.png").read_bytes()
MP4 = (media.SAMPLE_DIR / "result.mp4").read_bytes()


def url(row):
    return "/api/evaluations/" + row["id"] + "/media"


class MediaTest(unittest.TestCase):
    setUp = api.WorkspaceTest.setUp
    start = api.WorkspaceTest.start
    state = api.WorkspaceTest.state
    post = api.WorkspaceTest.post
    act = api.WorkspaceTest.act
    live = api.WorkspaceTest.live
    worker = api.WorkspaceTest.worker
    node = api.WorkspaceTest.node
    ready = flow.QualityFlowTest.ready
    member = flow.QualityFlowTest.member
    claim = flow.QualityFlowTest.claim
    report = flow.QualityFlowTest.report
    submit = flow.QualityFlowTest.submit

    def completed(self, retry=False):
        self.ready()
        self.act(
            "quality.publish", {"key": "img2vid", "name": "复核", "manual": "核对首帧"}
        )
        task = self.submit("img2vid")
        self.claim(task)
        if retry:
            self.report(task, status="failed")
            self.act("task.retry", {"id": task})
            self.claim(task, 2)
        self.report(task, 2 if retry else 1, output={"files": ["saved/out.mp4"]})
        return self.state()["evaluations"][0]

    def upload(
        self,
        row,
        side="input",
        data=PNG,
        name="原图.png",
        mime="image/png",
        client=None,
    ):
        client = client or self.client
        response = client.post(
            url(row) + "/" + side,
            headers={"X-CSRF-Token": self.state(client)["csrf"]},
            data={"file": (io.BytesIO(data), name, mime)},
        )
        # Werkzeug spools large multipart inputs to disk outside the response.
        response.request.input_stream.close()
        return response

    def infos(self, row):
        return self.client.get(url(row)).json["result"]

    def ranges(self, client, path):
        for value, expected in [
            ("0-9", MP4[:10]),
            ("-15", MP4[-15:]),
            (str(len(MP4) - 3) + "-", MP4[-3:]),
        ]:
            res = client.get(path, headers={"Range": "bytes=" + value})
            self.assertEqual(res.status_code, 206)
            self.assertEqual(res.data, expected)
            self.assertEqual(res.content_type, "video/mp4")
            self.assertEqual(res.headers["Cache-Control"], "no-store")
            if value == "0-9":
                self.assertEqual(
                    res.headers["Content-Range"], "bytes 0-9/" + str(len(MP4))
                )
        for value in ("0-1,4-5", f"{len(MP4)}-", "bad"):
            res = client.get(path, headers={"Range": "bytes=" + value})
            self.assertEqual(res.status_code, 416)
            self.assertEqual(res.headers["Content-Range"], "bytes */" + str(len(MP4)))
        self.assertEqual(client.head(path).content_length, len(MP4))
        self.assertEqual(client.get(path).data, MP4)

    def test_demo_only_preset_and_reset(self):
        self.start(demo=True)
        rows = self.state()["evaluations"]
        sample = next(row for row in rows if row["task"] == "T-10446")
        other = next(
            row
            for row in rows
            if row["task"] != sample["task"] and row["decision"] == "review"
        )
        pair = self.infos(sample)
        for side in ("input", "output"):
            self.assertEqual(pair[side]["source"], "demo")
        self.assertEqual(self.client.get(pair["input"]["url"]).data, PNG)
        self.ranges(self.client, pair["output"]["url"])
        self.assertEqual(self.upload(sample).status_code, 400)
        self.assertEqual(self.infos(other), {"input": None, "output": None})
        self.assertEqual(self.upload(other).status_code, 200)
        self.act("demo.reset")
        with self.app.app_context(), store.transaction() as (con, _):
            self.assertEqual(con.execute("SELECT count(*) FROM media").fetchone()[0], 0)

    def test_real_round_permissions_ranges_review_and_restart(self):
        row = self.completed(retry=True)
        prior = self.state()["evaluations"][1]
        self.assertEqual(self.infos(row), {"input": None, "output": None})
        viewer, operator = self.member("viewer"), self.member("operator")
        self.assertEqual(self.upload(row, client=viewer).status_code, 403)
        self.assertEqual(self.client.post(url(row) + "/input").status_code, 403)
        review = {"id": row["id"], "passed": True, "note": "核对一致"}
        self.act("quality.review", review, 400)
        res = self.upload(row, client=operator)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(
            res.json["result"],
            {
                "url": url(row) + "/input",
                "name": "原图.png",
                "source": "upload",
                "mime": "image/png",
                "size": len(PNG),
            },
        )
        self.assertIsNone(self.infos(row)["output"])
        self.act("quality.review", review, 400)
        self.assertEqual(
            self.upload(row, "output", MP4, "out.mp4", "video/mp4").status_code, 200
        )
        self.assertEqual(self.infos(prior), {"input": None, "output": None})
        self.assertEqual(self.upload(prior).status_code, 400)
        self.assertEqual(self.upload(row).status_code, 400)
        pair = self.infos(row)
        self.assertEqual(viewer.get(url(row)).json["result"], pair)
        self.ranges(viewer, pair["output"]["url"])
        guest = self.app.test_client()
        for path in (url(row), pair["output"]["url"]):
            self.assertEqual(
                guest.get(path, headers={"Range": "bytes=0-9"}).status_code, 401
            )
        self.act("quality.review", review, client=operator)
        self.act("quality.review", review, 400)
        self.start()
        self.post("auth/login", api.account("admin"))
        self.assertEqual(self.infos(row), pair)
        self.assertEqual(self.client.get(pair["input"]["url"]).data, PNG)
        self.assertEqual(self.state()["evaluations"][0]["review"]["actor"], "operator")

    def test_review_freezes_empty_slot(self):
        row = self.completed()
        self.act(
            "quality.review",
            {"id": row["id"], "passed": False, "note": "缺少可核验的产出"},
        )
        self.assertEqual(self.upload(row).status_code, 400)
        self.assertEqual(self.client.get(url(row) + "/output").status_code, 404)

    def test_format_size_and_path_fail_closed(self):
        row = self.completed()
        for data, name, mime in (
            (b"<html>", "bad.png", "image/png"),
            (PNG, "wrong.jpg", "image/jpeg"),
            (PNG, "bad.svg", "image/svg+xml"),
            (PNG, "../x.png", "image/png"),
            (PNG, "bad.png", "text/html"),
            (PNG[:80], "broken.png", "image/png"),
            (MP4, "v.mp4", "video/mp4"),
        ):
            with self.subTest(name=name):
                self.assertEqual(
                    self.upload(row, "input", data, name, mime).status_code, 400
                )
        self.assertEqual(self.upload(row, "output").status_code, 400)
        self.assertEqual(
            self.upload(row, "output", MP4[:100], "v.mp4", "video/mp4").status_code, 400
        )
        self.assertEqual(
            self.upload(row, data=b"x" * (media.MAX_BYTES + 1)).status_code, 413
        )
        self.act("task.create", {"key": "img2vid", "input": "x" * (600 * 1024)}, 413)
        self.assertEqual(self.infos(row), {"input": None, "output": None})

    def test_concurrent_upload_writes_once(self):
        row = self.completed()
        operator = self.member("operator")

        def send(client):
            return self.upload(row, client=client).status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(pool.map(send, (self.client, operator)), [200, 400])
        self.assertEqual(
            len([e for e in self.state()["events"] if e["action"] == "绑定素材"]), 1
        )

    def test_worker_credentials_attempt_output_and_revocation(self):
        row = self.completed(retry=True)
        other = self.node("gpu2")

        def push(device, attempt="2", name="out.mp4"):
            sid, token = device
            with self.app.test_client().post(
                "/api/worker/media/output",
                headers={"Authorization": "Bearer " + token},
                data={
                    "id": sid,
                    "task": row["task"],
                    "attempt": attempt,
                    "file": (io.BytesIO(MP4), name, "video/mp4"),
                },
            ) as response:
                response.request.input_stream.close()
                return response.status_code

        self.assertEqual(push(other), 403)
        self.assertEqual(push((self.device[0], other[1])), 403)
        self.assertEqual(push(self.device, "1"), 400)
        self.assertEqual(push(self.device, "02"), 400)
        self.assertEqual(push(self.device, name="other.mp4"), 400)
        self.assertIsNone(self.infos(row)["output"])
        self.assertEqual(push(self.device), 200)
        self.assertEqual(push(self.device), 400)
        self.assertEqual(self.infos(row)["output"]["source"], "worker")
        self.act("token.revoke", {"id": self.device[0]})
        self.assertEqual(push(self.device), 403)

    @patch("worker.http.client.HTTPConnection")
    def test_encoded_upload_reaches_flask(self, factory):
        row = self.completed()
        sid, token = self.device
        connection = factory.return_value
        connection.getresponse.return_value.status = 200
        connection.getresponse.return_value.read.return_value = b'{"ok":true}'
        control = worker.Endpoint("http://127.0.0.1", token)
        control.upload(
            sid,
            {"id": row["task"], "attempt": 1},
            "input",
            ("测试.png", "image/png", PNG),
        )
        verb, path, data, headers = connection.request.call_args.args
        res = self.app.test_client().open(path, method=verb, data=data, headers=headers)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(self.infos(row)["input"]["name"], "测试.png")


@unittest.skipUnless(os.name == "posix", "Uses POSIX directory descriptors")
class WorkerMediaTest(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(tmp).resolve() / "media"
        self.root.mkdir()
        (self.root / "source.png").write_bytes(PNG)
        (self.root / "out.mp4").write_bytes(MP4)

    def test_no_links_outside_paths_special_files_or_large_files(self):
        outside = self.root.parent / "other.png"
        outside.write_bytes(PNG)
        (self.root / "link.png").symlink_to(outside)
        (self.root / "dir").symlink_to(self.root.parent, target_is_directory=True)
        os.link(outside, self.root / "hard.png")
        os.mkfifo(self.root / "pipe.png")
        (self.root / "text.png").write_bytes(b"Unrelated file")
        with (self.root / "large.png").open("wb") as stream:
            stream.truncate(worker.MAX_MEDIA + 1)
        for path in (
            "../other.png",
            str(outside),
            "link.png",
            "dir/other.png",
            "hard.png",
            "pipe.png",
            "text.png",
            "large.png",
            "missing.png",
        ):
            with self.subTest(path=path):
                self.assertIsNone(worker.read_media(self.root, path))
        self.assertIsNone(worker.read_media(self.root / "..", "other.png"))
        self.assertIsNone(worker.read_media(self.root, "out.mp4", image_only=True))
        self.assertEqual(
            worker.read_media(self.root, "source.png"), ("source.png", "image/png", PNG)
        )

    def test_opt_in_uses_local_nodes_after_success_and_ignores_upload_failure(self):
        requests = []

        class Control:
            def __call__(self, path, data):
                requests.append(data.get("status", path))
                if path.endswith("claim"):
                    return {
                        "ok": True,
                        "result": {
                            "id": "T1",
                            "key": "img2vid",
                            "attempt": 1,
                            "input": {},
                        },
                    }
                return {"ok": True, "result": {}}

            def upload(self, node, task, side, media):
                requests.append((side, media[0]))
                raise worker.RemoteError("GridPilot", 400)

        graph = {
            "10": {"class_type": "LoadImage", "inputs": {"image": "source.png"}},
            "11": {"class_type": "SaveVideo", "inputs": {}},
        }
        history = {
            "status": {"completed": True, "status_str": "success"},
            "outputs": {"11": {"video": [{"type": "output", "filename": "out.mp4"}]}},
        }

        def comfy(path, data=None):
            return {
                "/system_stats": {"system": {}},
                "/prompt": {"prompt_id": "pid"},
                "/history/pid": {"pid": history},
            }[path]

        runner = worker.Worker(
            Control(),
            "node",
            comfy,
            {"img2vid": (graph, {}, set())},
            output_dir=self.root,
            input_dir=self.root,
        )
        with patch("worker.read_media") as read:
            runner.step()
            read.assert_not_called()
        self.assertEqual(requests[-1], "success")
        runner.media_input_node, runner.media_output_node = "10", "11"
        with patch("sys.stderr", new_callable=io.StringIO):
            runner.step()
        self.assertEqual(
            requests[-3:], ["success", ("input", "source.png"), ("output", "out.mp4")]
        )
