"""Measure simultaneous claims on temporary SQLite via the actual Flask endpoints."""

import json
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from math import ceil
from pathlib import Path
from threading import Barrier
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from test_api import account  # noqa: E402

from app import create_app  # noqa: E402


def run(slots):
    with tempfile.TemporaryDirectory() as folder:
        cfg = dict(
            TESTING=True,
            DEMO=False,
            ENVIRONMENT="test",
            DATABASE=str(Path(folder) / "bench.sqlite3"),
        )
        app = create_app(cfg)
        c = app.test_client()

        def call(path, payload):
            res = c.post(
                "/api/" + path,
                headers={"X-CSRF-Token": c.get("/api/state").json["csrf"]},
                json=payload,
            )
            assert res.status_code == 200, (
                path,
                res.status_code,
                res.json.get("error"),
            )
            return res.json.get("result")

        call("auth/setup", account("reviewer"))
        node = call(
            "action/server.create",
            dict(name="test-node", host="node.example.test:8188", slots=slots),
        )["id"]
        token = call("action/token.issue", {"id": node})["token"]
        groups = []
        for i in range(2):
            groups.append(
                call(
                    "action/task.create",
                    dict(
                        name=f"批次{i}",
                        key="latency",
                        children=[dict(name=f"测试项{j}") for j in range(100)],
                    ),
                )
            )

        def worker(action, **payload):
            res = app.test_client().post(
                "/api/worker/" + action,
                headers={"Authorization": "Bearer " + token},
                json={"id": node, **payload},
            )
            assert res.status_code == 200, (
                action,
                res.status_code,
                res.json.get("error"),
            )
            return res.json["result"]

        worker("heartbeat")
        barrier = Barrier(slots)

        def claim(_):
            barrier.wait(timeout=30)
            start = perf_counter()
            t = worker("claim")
            return t["id"], (perf_counter() - start) * 1000

        def finish(t):
            worker(
                "report",
                task=t,
                attempt=1,
                status="success",
                progress=100,
                output={"fixture": True},
            )

        start = perf_counter()
        claimed = []
        waits = []
        with ThreadPoolExecutor(max_workers=slots) as pool:
            for _ in range(200 // slots):
                worker("heartbeat")
                jobs, ms = zip(*pool.map(claim, range(slots)))
                assert not worker("claim")
                claimed.extend(jobs)
                waits.extend(ms)
                list(pool.map(finish, jobs))
        elapsed = perf_counter() - start
        assert not worker("claim")
        assert sorted(claimed) == sorted(t for g in groups for t in g["child_ids"])
        assert len(set(claimed)) == 200
        state = c.get("/api/state").json
        assert all(
            g["progress"] == 100
            and g["status"] == "success"
            and g["counts"]["success"] == 100
            for g in state["groups"]
        )
        return dict(
            slots=slots,
            unique=len(set(claimed)),
            seconds=round(elapsed, 2),
            denied_when_full=200 // slots,
            claim_ms={
                str(q): round(sorted(waits)[ceil(q / 100 * len(waits)) - 1], 2)
                for q in (50, 95, 100)
            },
        )


if __name__ == "__main__":
    print(json.dumps([run(n) for n in (4, 8)], indent=2))
