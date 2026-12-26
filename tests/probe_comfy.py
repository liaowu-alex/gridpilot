"""Opt-in end-to-end check with an isolated local ComfyUI and two workers.

Use only the dedicated loopback server and temporary folders in docs/verification.md.
This is a test workspace. No tokens, settings or database come from a user instance.
"""

import argparse
import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Thread
from time import perf_counter

from werkzeug.serving import make_server

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from test_api import account  # noqa: E402

from app import create_app  # noqa: E402


def verify(base):
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    source = ROOT / "demo-media/original.png"
    assert base.is_dir() and (base / "output").is_dir()
    src = base / "input" / "source.png"
    if not src.exists():
        shutil.copyfile(source, src)
    assert src.read_bytes() == source.read_bytes()
    with tempfile.TemporaryDirectory() as folder:
        tmp = Path(folder)
        cfg = dict(
            TESTING=True,
            DEMO=False,
            ENVIRONMENT="test",
            DATABASE=str(tmp / "probe.sqlite3"),
        )
        app = create_app(cfg)
        c = app.test_client()

        def state():
            return c.get("/api/state").get_json()

        def post(op, **data):
            res = c.post(
                "/api/" + op, headers={"X-CSRF-Token": state()["csrf"]}, json=data
            )
            assert res.status_code == 200, (op, res.status_code, res.json.get("error"))
            return res.json.get("result")

        post("auth/setup", **account("admin"))
        node = post(
            "action/server.create", name="TestGPU", host="127.0.0.1:18188", slots=2
        )["id"]
        token = post("action/token.issue", id=node)["token"]
        post(
            "action/quality.publish",
            key="image-test",
            name="输出宽度",
            enabled=True,
            base=0,
            rules=[
                dict(source="output", path="artifacts.0.width", op="gte", value=512)
            ],
            example_input={"width": 512},
            example_output={"artifacts": [{"width": 512}]},
            example_seconds=3,
            manual="校验绑定原图与输出尺寸。测试账号模拟复核。",
        )
        g = post(
            "action/task.create",
            name="回传校验",
            key="image-test",
            children=[
                dict(name="横版", input={"width": 768}),
                dict(name="小图", input={"width": 512}),
            ],
        )
        graph = {
            "1": dict(class_type="LoadImage", inputs={"image": "source.png"}),
            "2": dict(
                class_type="ImageScale",
                inputs={
                    "image": ["1", 0],
                    "width": 768,
                    "height": 432,
                    "upscale_method": "bilinear",
                    "crop": "center",
                },
            ),
            "3": dict(
                class_type="ImageSharpen",
                inputs={
                    "image": ["2", 0],
                    "sharpen_radius": 2,
                    "sigma": 1.0,
                    "alpha": 0.3,
                },
            ),
            "4": dict(
                class_type="SaveImage",
                inputs={"images": ["3", 0], "filename_prefix": "gp_check"},
            ),
        }
        (tmp / "graph.json").write_text(json.dumps(graph))
        config = tmp / "config.json"
        config.write_text(
            json.dumps(
                {
                    "comfy_url": "http://127.0.0.1:18188",
                    "workflows": {
                        "image-test": {
                            "file": "graph.json",
                            "bindings": {"width": ["2", "width"]},
                            "required": ["width"],
                        }
                    },
                }
            )
        )
        http = make_server("127.0.0.1", 0, app, threaded=True)
        thread = Thread(target=http.serve_forever, daemon=True)
        thread.start()

        def start(i):
            env = dict(
                os.environ,
                GCBD_URL=f"http://127.0.0.1:{http.server_port}",
                GCBD_NODE_ID=node,
                GCBD_WORKER_TOKEN=token,
                GCBD_MEDIA_INPUT_NODE="1",
                GCBD_MEDIA_OUTPUT_NODE="4",
                GCBD_INPUT_DIR=str(base / "input"),
                GCBD_OUTPUT_DIR=str(base / "output"),
            )
            subprocess.run(
                [
                    sys.executable,
                    "-B",
                    str(ROOT / "worker.py"),
                    "--once",
                    "--timeout",
                    "75",
                    "--config",
                    str(config),
                ],
                env=env,
                timeout=95,
                check=True,
            )

        before = perf_counter()
        try:
            with ThreadPoolExecutor(max_workers=2) as pool:
                list(pool.map(start, range(2)))
        finally:
            http.shutdown()
            http.server_close()
            thread.join(5)
        data = state()
        print(
            "Workers done",
            round(perf_counter() - before, 2),
            "s",
            [(t["status"], t.get("error", "")) for t in data["tasks"]],
        )
        group = data["groups"][0]
        assert (
            group["id"] == g["id"]
            and group["progress"] == 100
            and group["status"] == "success"
        ), group
        assert len(data["evaluations"]) == 2
        widths = set()
        for row in data["evaluations"]:
            assert (
                row["decision"] == "review"
                and row["version"] == 1
                and row["passed"] == 1
            ), row
            url = "/api/evaluations/" + row["id"]
            pair = c.get(url + "/media").json["result"]
            assert c.get(pair["input"]["url"]).data == source.read_bytes()
            dest = c.get(pair["output"]["url"]).data
            assert dest.startswith(b"\x89PNG\r\n\x1a\n") and dest != source.read_bytes()
            w = int.from_bytes(dest[16:20], "big")
            assert int.from_bytes(dest[20:24], "big") == 432
            assert w == c.get(url).json["result"]["input"]["width"]
            widths.add(w)
            post(
                "action/quality.review",
                id=row["id"],
                passed=True,
                note="自动化测试模拟复核。原图逐字节一致，输出尺寸符合提交。",
            )
        assert widths == {512, 768}
        c = create_app(cfg).test_client()
        post("auth/login", **account("admin"))
        assert [r["decision"] for r in state()["evaluations"]] == ["pass", "pass"]
        print(
            "PASS | 2 distinct children | 2 inputs + 2 PNGs | widths",
            sorted(widths),
            "| v1 checks 2/2 | review persisted 2/2",
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("base", type=Path)
    verify(parser.parse_args().base.resolve())
