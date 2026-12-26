"""Isolated Flask control plane, trusted local workflow and a recording ComfyUI stub."""

import io
import json
import os
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from worker import MAX_MEDIA, Endpoint, RemoteError, Worker, load_workflows

if __package__:
    from . import test_assets as fixtures
else:
    import test_assets as fixtures

VIDEO, STILL = fixtures.files.MP4, fixtures.files.PNG
GRAPH = {
    "1": {"class_type": "LoadImage", "inputs": {"image": "default.png"}},
    "2": {"class_type": "LoadVideo", "inputs": {"file": "default.mp4"}},
    "3": {"class_type": "SaveVideo", "inputs": {}},
    "4": {"class_type": "CLIPTextEncode", "inputs": {"text": ""}},
}
BINDINGS = {"video": ["2", "file"], "portrait": ["1", "image"]}


class DownloadTest(unittest.TestCase):
    def setUp(self):
        self.endpoint = Endpoint("http://localhost:7312", "test")
        self.endpoint.client = Mock()
        self.conn = self.endpoint.client.return_value
        self.path = "/api/worker/assets/T-11111/2/video"
        self.item = {
            "id": "asset-1",
            "url": self.path,
            "mime": "video/mp4",
            "size": len(VIDEO),
        }
        self.task = {"id": "T-11111", "attempt": 2, "assets": {"video": self.item}}

    def test_never_request_another_host_attempt_or_role(self):
        for change in [
            {"url": "https://example.test" + self.path},
            {"url": self.path.replace("/2/", "/1/")},
            {"url": self.path + "#time"},
            {"url": self.path.replace("/video", "/portrait")},
            {"size": MAX_MEDIA + 1},
            {"size": True},
            {"mime": "image/png"},
        ]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                task = self.task | {"assets": {"video": self.item | change}}
                self.endpoint.download_asset(task, "video")
        with self.assertRaises(ValueError):
            self.endpoint.download_asset(self.task | {"id": "../T-11111"}, "video")
        with self.assertRaises(ValueError):
            Endpoint("http://localhost:8188").download_asset(self.task, "video")
        self.endpoint.client.assert_not_called()

    def test_reject_redirects_partial_files_and_mime_mismatch(self):
        for status, content, mime in [
            (302, VIDEO, "video/mp4"),
            (403, b"", "text/plain"),
            (206, VIDEO, "video/mp4"),
            (200, VIDEO[:-1], "video/mp4"),
            (200, VIDEO + b"!", "video/mp4"),
            (200, b"x" * len(VIDEO), "video/mp4"),
            (200, VIDEO, "image/png"),
        ]:
            self.conn.reset_mock()
            self.conn.getresponse.return_value = SimpleNamespace(
                status=status,
                getheader={"Content-Type": mime}.get,
                read=io.BytesIO(content).read,
            )
            with (
                self.subTest(status=status, length=len(content)),
                self.assertRaises(RemoteError),
            ):
                self.endpoint.download_asset(self.task, "video")
            self.conn.request.assert_called_once_with(
                "GET",
                self.path,
                None,
                {"Authorization": "Bearer test", "Accept": "video/mp4"},
            )
            self.conn.close.assert_called_once()


@unittest.skipUnless(os.name == "posix", "Needs POSIX file descriptors")
class ComfyAssetTest(unittest.TestCase):
    start = fixtures.AssetTest.start
    state = fixtures.AssetTest.state
    post = fixtures.AssetTest.post
    act = fixtures.AssetTest.act
    node = fixtures.AssetTest.node
    live = fixtures.AssetTest.live
    add = fixtures.AssetTest.add

    def setUp(self):
        fixtures.AssetTest.setUp(self)
        self.root = Path(self.database).resolve().parent
        self.shared = self.root / "input"
        self.shared.mkdir()
        self.saved = self.root / "output"
        self.saved.mkdir()
        self.prompts = []

    def workflow(self, assets=BINDINGS):
        config = self.root / "config.json"
        (self.root / "api.json").write_text(json.dumps(GRAPH))
        spec = {
            "file": "api.json",
            "bindings": {"prompt": ["4", "text"]},
            "asset_bindings": assets,
        }
        config.write_text(json.dumps({"workflows": {"img2vid": spec}}))
        return load_workflows(config)[1]

    def test_only_trusted_input_slots_and_real_shared_directory(self):
        for bad in [
            None,
            {"file": ["2", "file"]},
            {"video": ["3", "file"]},
            {"portrait": ["2", "file"]},
            {"video": ["2", "file", "extra"]},
        ]:
            with self.subTest(bindings=bad), self.assertRaises(ValueError):
                self.workflow(bad)
        link = self.root / "link"
        link.symlink_to(self.shared, target_is_directory=True)
        for directory in [None, link, "relative", self.root / ".." / "input"]:
            with (
                self.subTest(directory=directory),
                self.assertRaises((ValueError, OSError)),
            ):
                Worker(Mock(), "n", Mock(), self.workflow(), input_dir=directory)

    def control(self):
        self.live()
        node, token = self.node()
        self.act("server.update", {"id": node, "capabilities": [{"name": "img2vid"}]})
        video = self.add()
        portrait = self.add("portrait")
        self.job = self.act(
            "task.create",
            {
                "name": "合成",
                "key": "img2vid",
                "input": {"prompt": "样例"},
                "asset_ids": [portrait["id"], video["id"]],
            },
        )
        endpoint = Endpoint("http://127.0.0.1:7312", token)

        # Exercise real requests, media bytes, and authorization without binding a socket.
        def connect(host, port, timeout):
            conn = Mock()

            def request(method, path, body, headers):
                reply = self.app.test_client().open(
                    path, method=method, data=body, headers=headers
                )
                conn.getresponse.return_value = SimpleNamespace(
                    status=reply.status_code,
                    getheader=reply.headers.get,
                    read=io.BytesIO(reply.data).read,
                )
                reply.request.input_stream.close()

            conn.request = request
            return conn

        endpoint.client = connect
        return Worker(
            endpoint,
            node,
            self.comfy,
            self.workflow(),
            input_dir=self.shared,
            output_dir=self.saved,
            media_input_node="1",
            media_output_node="3",
        )

    def comfy(self, path, data=None):
        if path == "/system_stats":
            return {"system": {}}
        if path == "/prompt":
            graph = data["prompt"]
            self.prompts.append(graph)
            self.assertEqual(graph["4"]["inputs"]["text"], "样例")
            for filename, expected in [
                (graph["1"]["inputs"]["image"], STILL),
                (graph["2"]["inputs"]["file"], VIDEO),
            ]:
                self.assertEqual(filename, Path(filename).name)
                self.assertEqual((self.shared / filename).read_bytes(), expected)
                self.assertEqual((self.shared / filename).stat().st_mode & 0o077, 0)
            return {"prompt_id": "record"}
        self.assertEqual(path, "/history/record")
        self.assertEqual(len(list(self.shared.iterdir())), 2)
        (self.saved / "out.mp4").write_bytes(VIDEO)
        return {
            "record": {
                "status": {"completed": True, "status_str": "success"},
                "outputs": {
                    "3": {"video": [{"filename": "out.mp4", "type": "output"}]}
                },
            }
        }

    def test_stage_roles_in_any_order_and_return_only_output(self):
        runner = self.control()
        runner.step()
        self.assertEqual(len(self.prompts), 1)
        self.assertEqual(runner.workflows["img2vid"][0], GRAPH)
        self.assertEqual(list(self.shared.iterdir()), [])
        record = self.state()["evaluations"][0]
        self.assertEqual(record["execution"], "success")
        pair = fixtures.files.MediaTest.infos(self, record)
        self.assertEqual(pair["input"]["source"], "asset")
        self.assertEqual(pair["output"]["source"], "worker")
        self.assertEqual(self.client.get(pair["output"]["url"]).data, VIDEO)

    def test_partial_download_never_submits_and_retry_cleans_both_files(self):
        runner = self.control()
        original = runner.control.download_asset

        def fetch(task, kind):
            if kind == "portrait":
                self.assertEqual(len(list(self.shared.iterdir())), 1)
                raise RemoteError("GridPilot", 403)
            return original(task, kind)

        runner.control.download_asset = fetch
        runner.step()
        self.assertEqual(self.prompts, [])
        self.assertEqual(list(self.shared.iterdir()), [])
        self.assertEqual(self.state()["tasks"][0]["status"], "failed")
        self.act("task.retry", {"id": self.job["id"]})
        runner.control.download_asset = original
        runner.step()
        self.assertEqual(len(self.prompts), 1)
        self.assertEqual(self.state()["tasks"][0]["attempt"], 2)
        self.assertEqual(list(self.shared.iterdir()), [])

    def test_missing_role_never_uses_graph_default(self):
        control = Mock()
        task = {"id": "T-10001", "key": "img2vid", "attempt": 1, "input": {}}
        control.side_effect = lambda url, data: {
            "ok": True,
            "result": task if url.endswith("/claim") else {},
        }
        runner = Worker(
            control, "n", self.comfy, self.workflow(), input_dir=self.shared
        )
        runner.step()
        self.assertEqual(self.prompts, [])
        self.assertEqual(control.call_args.args[1]["status"], "failed")
