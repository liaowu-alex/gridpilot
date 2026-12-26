"""Offline contract tests. No HTTP service, GPU, token or install is needed."""

import copy
import io
import json
import os
import struct
import subprocess
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest.mock import mock_open, patch

from worker import (
    Endpoint,
    RemoteError,
    Worker,
    artifacts,
    build_prompt,
    cpu_percent,
    cpu_ticks,
    gpu_percent,
    load_workflows,
    main,
    memory_percent,
)


def fixture_png(width=3, height=2):
    def chunk(kind, data):
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    pixels = zlib.compress(b"\0" * ((width * 3 + 1) * height))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", pixels)
        + chunk(b"IEND", b"")
    )


GRAPH = {
    "6": {"class_type": "CLIPTextEncode", "inputs": {"text": "old", "clip": ["4", 1]}},
    "3": {"class_type": "KSampler", "inputs": {"seed": 16, "cfg": 1.0, "steps": 9}},
    "9": {"class_type": "SaveImage", "inputs": {"filename_prefix": "local"}},
}
SPEC = {
    "file": "api.json",
    "bindings": {"prompt": ["6", "text"], "seed": ["3", "seed"], "cfg": ["3", "cfg"]},
    "required": ["prompt"],
}
TASK = {"id": "T-101", "attempt": 2, "key": "txt2img", "input": {"prompt": "公园"}}
SUCCESS = {
    "demo-1": {
        "status": {"completed": True, "status_str": "success"},
        "outputs": {
            "9": {
                "images": [
                    {"type": "output", "filename": "image.png", "subfolder": "new"},
                    {"type": "temp", "filename": "temporary.png"},
                    {"type": "output", "filename": "/invalid"},
                    {"type": "output", "filename": "image.png", "subfolder": ".."},
                ]
            }
        },
    }
}


class WorkerTest(unittest.TestCase):
    def setUp(self):
        self.ticks = self.enterContext(patch("worker.cpu_ticks", return_value=None))
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.config = Path(tmp.name) / "nodes.json"
        (self.config.parent / SPEC["file"]).write_text(json.dumps(GRAPH))
        self.workflows = self.load(SPEC)
        self.task, self.history = copy.deepcopy(TASK), [{}, SUCCESS]
        self.requests, self.reports = [], []
        self.worker = Worker(self.control, "s1", self.comfy, self.workflows)

    def load(self, spec):
        self.config.write_text(json.dumps({"workflows": {"txt2img": spec}}))
        return load_workflows(self.config)[1]

    def control(self, path, data):
        self.assertEqual(data["id"], "s1")
        self.requests.append((path, data))
        if path == "/api/worker/claim":
            return {"ok": True, "result": self.task}
        if path == "/api/worker/report":
            self.reports.append(copy.deepcopy(data))
        else:
            self.assertEqual(path, "/api/worker/heartbeat")
            self.assertEqual(data["memory"], 75)
            self.assertIsNone(data["usage"])
        return {"ok": True, "result": {}}

    def comfy(self, path, data=None):
        self.requests.append((path, data))
        if path == "/system_stats":
            return {"system": {"ram_total": 4000, "ram_free": 1000}}
        if path == "/prompt":
            self.assertEqual(data["prompt"]["6"]["inputs"]["text"], "公园")
            return {"prompt_id": "demo-1"}
        if path == "/queue":
            return {"queue_running": [[0, "demo-1"]]}
        self.assertEqual(path, "/history/demo-1")
        return self.history.pop(0)

    def test_mapping_is_isolated_and_has_defaults(self):
        rendered = build_prompt(
            self.workflows, "txt2img", {"prompt": "山", "seed": 18, "cfg": 2.5}
        )
        self.assertEqual(rendered["3"]["inputs"]["seed"], 18)
        self.assertEqual(rendered["3"]["inputs"]["cfg"], 2.5)
        self.assertEqual(rendered["6"]["inputs"]["clip"], ["4", 1])
        self.assertEqual(self.workflows["txt2img"][0], GRAPH)

    def test_invalid_workflow_inputs_are_not_dispatched(self):
        for args in (
            {},
            {"prompt": "p", "seed": True},
            {"prompt": []},
            {"prompt": "p", "seed": -1},
            {"prompt": "p", "cfg": 100},
            {"prompt": "p", "file": "other"},
            {"prompt": "p" * 8200},
        ):
            with self.subTest(keys=args.keys()), self.assertRaises(ValueError):
                build_prompt(self.workflows, "txt2img", args)
        with self.assertRaises(ValueError):
            build_prompt(self.workflows, "unused", {})

    def test_bad_local_bindings_and_invalid_api_format(self):
        for target in (
            ["6", "clip"],
            ["9", "filename_prefix"],
            ["6", "unconfigured"],
            ["6"],
        ):
            with self.subTest(target=target), self.assertRaises(ValueError):
                self.load({**SPEC, "bindings": {"prompt": target}})
        with self.assertRaises(ValueError):
            self.load({**SPEC, "file": "../unconfigured.json"})
        (self.config.parent / SPEC["file"]).write_text('{"nodes":[]}')
        with self.assertRaises(ValueError):
            self.load(SPEC)

    def test_no_claimed_task_no_prompt(self):
        self.task = {}
        self.worker.step()
        self.assertEqual(
            [req[0] for req in self.requests],
            ["/system_stats", "/api/worker/heartbeat", "/api/worker/claim"],
        )

    @patch("worker.subprocess.run")
    def test_heartbeat_uses_two_cpu_samples_and_selected_device(self, run):
        self.worker.gpu_index = "3"
        run.return_value.stdout = b"3, 62\n"
        self.ticks.side_effect = [(10, 0, 5, 5), (13, 0, 6, 11), None]
        beats = []

        def receive(path, data):
            self.assertEqual(path, "/api/worker/heartbeat")
            beats.append((data["cpu"], data["usage"], data["memory"]))
            return {"ok": True, "result": {}}

        self.worker.control = receive
        for _ in range(3):
            self.worker.next_beat = 0
            self.worker.heartbeat()
        self.assertEqual(beats, [(None, 62, 75), (40, 62, 75), (None, 62, 75)])

    def test_cli_check_is_offline(self):
        with (
            patch("sys.argv", ["worker.py", "--config", str(self.config), "--check"]),
            patch("sys.stdout", new_callable=io.StringIO) as stdout,
            patch.object(Endpoint, "__call__") as request,
        ):
            self.assertEqual(main(), 0)
            self.assertIn("已检查 1 个工作流", stdout.getvalue())
            request.assert_not_called()

    def test_cli_passes_explicit_local_settings(self):
        environment = {
            "GCBD_NODE_ID": "s1",
            "GCBD_WORKER_TOKEN": "placeholder",
            "GCBD_GPU_INDEX": "2",
            "GCBD_OUTPUT_DIR": str(self.config.parent),
            "CUDA_VISIBLE_DEVICES": "0",
        }
        with (
            patch("sys.argv", ["worker.py", "--config", str(self.config), "--once"]),
            patch.dict("worker.os.environ", environment, clear=True),
            patch("worker.Worker") as factory,
            patch("worker.subprocess.run") as run,
        ):
            self.assertEqual(main(), 0)
            self.assertEqual(factory.call_args.kwargs["gpu_index"], "2")
            self.assertEqual(
                factory.call_args.kwargs["output_dir"], str(self.config.parent)
            )
            factory.return_value.step.assert_called_once()
            run.assert_not_called()

    def test_revoked_node_does_not_take_a_task(self):
        def forbidden(path, data):
            self.assertEqual(path, "/api/worker/heartbeat")
            raise RemoteError("GridPilot", 403)

        self.worker.control = forbidden
        with self.assertRaises(RemoteError):
            self.worker.step()
        self.assertEqual([path for path, data in self.requests], ["/system_stats"])

    @patch("worker.time.sleep")
    def test_claim_running_output_success(self, _sleep):
        with patch("worker.artifacts") as inspect:
            self.worker.step()
            inspect.assert_not_called()
        self.assertEqual([r["progress"] for r in self.reports], [5, 20, 50, 100])
        self.assertTrue(
            all(r["attempt"] == 2 and r["task"] == "T-101" for r in self.reports)
        )
        self.assertEqual(self.reports[-1]["status"], "success")
        self.assertEqual(
            self.reports[-1]["output"],
            {"prompt_id": "demo-1", "files": ["new/image.png"]},
        )

    @unittest.skipUnless(os.name == "posix", "Requires POSIX directory descriptors")
    def test_success_reports_metadata_without_contents(self):
        root = self.config.parent.resolve() / "output"
        (root / "new").mkdir(parents=True)
        png = fixture_png()
        (root / "new/image.png").write_bytes(png)
        self.worker.output_dir = str(root)
        self.history = [SUCCESS]
        self.worker.step()
        self.assertEqual(
            self.reports[-1]["output"],
            {
                "prompt_id": "demo-1",
                "files": ["new/image.png"],
                "artifacts": [
                    {
                        "file": "new/image.png",
                        "bytes": len(png),
                        "width": 3,
                        "height": 2,
                    }
                ],
            },
        )

    def test_missing_output_dir_does_not_fail_successful_task(self):
        self.worker.output_dir = str(self.config.parent.resolve() / "missing")
        self.history = [SUCCESS]
        self.worker.step()
        self.assertEqual(self.reports[-1]["status"], "success")
        self.assertEqual(
            self.reports[-1]["output"]["artifacts"], [{"file": "new/image.png"}]
        )

    def test_missing_mapping_fails_before_prompt(self):
        self.task["key"] = "unconfigured"
        self.worker.step()
        self.assertEqual(self.reports[0]["status"], "failed")
        self.assertNotIn("/prompt", [path for path, data in self.requests])

    def test_history_failure_excludes_private_details(self):
        self.history = [
            {"demo-1": {"status": {"status_str": "error", "messages": ["private"]}}}
        ]
        self.worker.step()
        self.assertEqual(self.reports[-1]["status"], "failed")
        self.assertNotIn("private", str(self.reports))

    def test_report_rejection_prevents_submission(self):
        def stale(path, data):
            if path.endswith("/report"):
                raise RemoteError("GridPilot", 400)
            return self.control(path, data)

        self.worker.control = stale
        with self.assertRaises(RemoteError):
            self.worker.step()
        self.assertNotIn("/prompt", [path for path, data in self.requests])

    def test_uncertain_submission_is_never_retried(self):
        calls = []

        def unavailable(path, data=None):
            if path == "/prompt":
                calls.append(path)
                raise RemoteError("ComfyUI")
            return self.comfy(path, data)

        self.worker.comfy = unavailable
        with self.assertRaises(RemoteError):
            self.worker.step()
        self.assertEqual(calls, ["/prompt"])
        self.assertEqual(self.reports[-1]["status"], "failed")

    @patch("worker.time.sleep")
    @patch("worker.time.monotonic", side_effect=[100, 101, 102, 103, 118, 119, 2000])
    def test_heartbeat_during_wait_then_timeout(self, _clock, _sleep):
        with self.assertRaises(TimeoutError):
            self.worker.step()
        self.assertEqual(
            sum(path.endswith("/heartbeat") for path, _ in self.requests), 2
        )
        self.assertEqual(self.reports[-1]["status"], "failed")
        self.assertEqual(self.reports[-1]["output"], {"prompt_id": "demo-1"})

    def test_origins_and_unreported_metrics(self):
        for url in (
            "https://remote.invalid",
            "ftp://localhost",
            "http://127.0.0.1:8188/path",
        ):
            with self.assertRaises(ValueError):
                Endpoint(url)
        with self.assertRaises(ValueError):
            Endpoint("http://remote.invalid", "placeholder")
        self.assertEqual(Endpoint("http://localhost:8188").host, "127.0.0.1")
        self.assertIsNone(memory_percent({"system": {}}))

    @patch("worker.http.client.HTTPConnection")
    def test_separate_headers_and_no_redirect(self, factory):
        conn = factory.return_value
        conn.getresponse.return_value.status = 302
        client = Endpoint("http://127.0.0.1:8188")
        with self.assertRaises(RemoteError):
            client("/system_stats")
        self.assertEqual(conn.request.call_count, 1)
        self.assertNotIn("Authorization", conn.request.call_args.args[-1])
        control = Endpoint("http://127.0.0.1:7310", "placeholder")
        conn.getresponse.return_value.status = 200
        conn.getresponse.return_value.read.return_value = b'{"ok":true}'
        self.assertTrue(control("/api/worker/claim", {"id": "s1"})["ok"])
        self.assertEqual(
            conn.request.call_args.args[-1]["Authorization"], "Bearer placeholder"
        )


@unittest.skipUnless(os.name == "posix", "Requires POSIX directory descriptors")
class ArtifactTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.root = self.base / "output"
        self.root.mkdir()

    def test_preserves_order_and_reads_only_one_png_header(self):
        png = fixture_png(20, 5)
        (self.root / "工作图.PNG").write_bytes(png)
        (self.root / "sample.mp4").write_bytes(b"demo")
        with patch("worker.os.read", wraps=os.read) as read:
            result = artifacts(self.root, ["sample.mp4", "gone.png", "工作图.PNG"])
        self.assertEqual(read.call_count, 1)
        self.assertEqual(read.call_args.args[1], 33)
        self.assertEqual(
            result,
            [
                {"file": "sample.mp4", "bytes": 4},
                {"file": "gone.png"},
                {"file": "工作图.PNG", "bytes": len(png), "width": 20, "height": 5},
            ],
        )

    def test_malformed_headers_have_no_dimensions(self):
        png = fixture_png()
        bad_crc = png[:29] + b"\0\0\0\0" + png[33:]
        for raw in (b"X" * 33, png[:30], bad_crc, fixture_png(0, 2)):
            with self.subTest(data=raw[:33]):
                (self.root / "bad.png").write_bytes(raw)
                self.assertEqual(
                    artifacts(self.root, ["bad.png"]),
                    [{"file": "bad.png", "bytes": len(raw)}],
                )

    def test_outside_paths_links_directories_and_fifos_are_never_read(self):
        outside = self.base / "outside.png"
        outside.write_bytes(fixture_png())
        (self.root / "shortcut.png").symlink_to(outside)
        (self.root / "shortcut").symlink_to(self.base, target_is_directory=True)
        (self.root / "folder.png").mkdir()
        os.link(outside, self.root / "linked.png")
        os.mkfifo(self.root / "pipe.png")
        names = [
            "shortcut.png",
            "shortcut/outside.png",
            "../outside.png",
            str(outside),
            "linked.png",
            "folder.png",
            "pipe.png",
        ]
        with patch("worker.os.read") as read:
            self.assertEqual(
                artifacts(self.root, names), [{"file": name} for name in names]
            )
            read.assert_not_called()

    def test_directory_links_or_bad_configuration_do_not_leak_metadata(self):
        (self.root / "a.png").write_bytes(fixture_png())
        link = self.base / "alias"
        link.symlink_to(self.root, target_is_directory=True)
        for directory in (link, "relative", self.root / ".." / "output"):
            self.assertEqual(artifacts(directory, ["a.png"]), [{"file": "a.png"}])

    def test_read_failures_and_budget_limit_keep_references(self):
        (self.root / "a.png").write_bytes(fixture_png())
        with patch("worker.os.read", side_effect=OSError):
            self.assertEqual(artifacts(self.root, ["a.png"]), [{"file": "a.png"}])
        with patch("worker.time.monotonic", side_effect=[0, 2]):
            self.assertEqual(artifacts(self.root, ["a.png"]), [{"file": "a.png"}])


class MetricTest(unittest.TestCase):
    @patch("worker.sys.platform", "linux")
    def test_linux_aggregate_excludes_guest_time_and_iowait_from_busy(self):
        raw = b"cpu  120 0 80 520 60 20 30 10 100 20\ncpu0 1 2 3 4\n"
        with patch("builtins.open", mock_open(read_data=raw)) as read:
            current = cpu_ticks()
        read.assert_called_once_with("/proc/stat", "rb")
        previous = (100, 0, 70, 480, 40, 20, 20, 10)
        self.assertEqual(cpu_percent(previous, current), 40)
        self.assertIsNone(cpu_percent(None, current))
        self.assertIsNone(cpu_percent(current, current))
        self.assertIsNone(cpu_percent(current, previous))
        self.assertIsNone(cpu_percent(previous[:4], current))

    def test_cpu_unavailable_or_malformed(self):
        with patch("worker.sys.platform", "darwin"), patch("builtins.open") as read:
            self.assertIsNone(cpu_ticks())
            read.assert_not_called()
        with patch("worker.sys.platform", "linux"):
            with patch("builtins.open", side_effect=OSError):
                self.assertIsNone(cpu_ticks())
            for raw in (b"", b"cpu0 1 2 3 4", b"cpu 1 nope 0 4", b"cpu 1 2"):
                with patch("builtins.open", mock_open(read_data=raw)):
                    self.assertIsNone(cpu_ticks())

    @patch("worker.subprocess.run")
    def test_no_device_default_or_extra_arguments(self, run):
        for index in (None, "", "01", "0,1", "-1", "1 --help", "all"):
            self.assertIsNone(gpu_percent(index))
        run.assert_not_called()

    @patch("worker.subprocess.run")
    def test_single_gpu_fixed_command_timeout_and_no_credentials(self, run):
        run.return_value.stdout = b"0, 0\r\n"
        self.assertEqual(gpu_percent("0"), 0)
        self.assertEqual(
            run.call_args.args[0],
            [
                "nvidia-smi",
                "--id=0",
                "--query-gpu=index,utilization.gpu",
                "--format=csv,noheader,nounits",
            ],
        )
        options = run.call_args.kwargs
        self.assertFalse(options["shell"])
        self.assertTrue(options["check"])
        self.assertEqual(options["timeout"], 2)
        self.assertNotIn("GCBD_WORKER_TOKEN", options["env"])

    @patch("worker.subprocess.run")
    def test_unavailable_or_ambiguous_gpu_returns_none(self, run):
        for raw in (b"0, 61", b"1, N/A", b"1, 101", b"1, 20\n2, 44\n", b""):
            run.return_value.stdout = raw
            self.assertIsNone(gpu_percent("1"))
        for error in (
            FileNotFoundError(),
            subprocess.TimeoutExpired("nvidia-smi", 2),
            subprocess.CalledProcessError(1, "nvidia-smi"),
        ):
            run.side_effect = error
            self.assertIsNone(gpu_percent("1"))


if __name__ == "__main__":
    unittest.main()
