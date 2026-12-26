"""Minimal CPU worker. Run with --once to process at most one text.count task."""

import argparse
import os
import sys
import time

from worker import HEARTBEAT, POLL, Endpoint, RemoteError


def count_text(params):
    if (
        not isinstance(params, dict)
        or params.keys() != {"text"}
        or not isinstance(params["text"], str)
    ):
        raise ValueError("text.count 仅接受字符串参数 text")
    text = params["text"]
    return {
        "nonempty_lines": sum(bool(line.strip()) for line in text.splitlines()),
        "characters": len(text),
    }


# The operator owns this mapping. A task can never specify a command or a path.
TOOLS = {"text.count": count_text}


def step(control, node, heartbeat=True):
    def call(verb, **data):
        reply = control("/api/worker/" + verb, {"id": node, **data})
        if reply.get("ok") is not True or not isinstance(reply.get("result"), dict):
            raise RemoteError("GridPilot")
        return reply["result"]

    if heartbeat:
        call("heartbeat", keys=list(TOOLS))
    task = call("claim", keys=list(TOOLS))
    if not task:
        return {}
    if not isinstance(task.get("id"), str) or type(task.get("attempt")) is not int:
        raise RemoteError("GridPilot")
    lease = {"task": task["id"], "attempt": task["attempt"]}
    key = task.get("key")
    try:
        if not isinstance(key, str) or key not in TOOLS:
            raise ValueError("执行端没有配置该工具")
        output = TOOLS[key](task.get("input"))
    except ValueError as exc:
        return call("report", **lease, status="failed", progress=0, message=str(exc))
    return call("report", **lease, status="success", progress=100, output=output)


def main():
    parser = argparse.ArgumentParser(description="GridPilot · 文本统计执行端")
    parser.add_argument("--once", action="store_true", help="只尝试领取一次")
    args = parser.parse_args()
    node = os.getenv("GCBD_NODE_ID", "").strip()
    token = os.getenv("GCBD_WORKER_TOKEN", "").strip()
    if not node or not token:
        parser.error("请指定 GCBD_NODE_ID 和 GCBD_WORKER_TOKEN")
    try:
        control = Endpoint(os.getenv("GCBD_URL", "http://127.0.0.1:7312"), token)
        next_beat = 0
        while True:
            now = time.monotonic()
            result = step(control, node, heartbeat=now >= next_beat)
            if now >= next_beat:
                next_beat = now + HEARTBEAT
            if args.once:
                print(result.get("status", "没有可领取的任务"))
                return int(result.get("status") == "failed")
            time.sleep(POLL)
    except (RemoteError, ValueError) as exc:
        print(exc, file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
