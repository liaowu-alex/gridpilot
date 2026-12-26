"""Compute metrics and model a bounded demo timeline, never in the live workspace."""

import math


def average(nodes, key):
    values = [x[key] for x in nodes if x.get(key) is not None]
    return round(sum(values) / len(values)) if values else None


def sample(state, now):
    metrics = state["metrics"]
    if metrics and now - metrics[-1]["at"] < 60:
        return
    nodes = [n for n in state["servers"] if n["online"] and n["enabled"]]
    row = {
        key: average(nodes, field)
        for key, field in [("gpu", "usage"), ("cpu", "cpu"), ("memory", "memory")]
    }
    row["running"] = sum(t["status"] == "running" for t in state["tasks"])
    row["queued"] = sum(
        t["status"] == "queued" and not t.get("held") for t in state["tasks"]
    )
    row["at"] = now
    metrics.append(row)
    state["metrics"] = [m for m in metrics if m["at"] >= now - 48 * 3600][-2881:]


def simulate(state, now):
    # The canned workload is a snapshot. New requests follow the real queue protocol
    # using a virtual worker with a modest clock and a clear simulation label.
    from .ops import apply
    from .quality_demo import output

    last = state.get("_demo_tick", now)
    elapsed = min(30, now - last)
    if elapsed < 2:
        return
    state["_demo_tick"] = now
    for idx, n in enumerate(state["servers"]):
        if not n.get("simulated") or not n["online"]:
            continue
        n["heartbeat"] = now
        for field in ["cpu", "memory", "usage"]:
            delta = round(
                (math.sin(now / 19 + idx) - math.sin(last / 19 + idx))
                * (3 if field == "memory" else 8)
            )
            n[field] = max(1, min(99, (n.get(field) or 0) + delta))
    for t in list(state["tasks"]):
        if t["status"] != "running" or not t.get("_virtual"):
            continue
        pct = min(100, t["progress"] + max(1, round(elapsed * 2.5)))
        done = pct == 100
        apply(
            state,
            "worker.report",
            {
                "id": t["server"],
                "task": t["id"],
                "attempt": t["attempt"],
                "progress": pct,
                "status": "success" if done else "running",
                "message": "测试流程完成，未调用推理服务" if done else "测试流程执行中",
                "output": output(t, max(0, now - t["started"])) if done else {},
            },
            "测试调度器",
            now,
        )
    # Limit the virtual worker to user-created / retried demo requests.
    visible = {
        **state,
        "tasks": [
            t for t in state["tasks"] if t["status"] != "queued" or t.get("_virtual")
        ],
    }
    # Task and event rows are shared. Carry over the dispatcher's top-level
    # accounting as well, so subsequent ticks continue the same weighted round.
    for n in state["servers"]:
        if n["enabled"] and n["online"] and n.get("simulated"):
            if not any(
                t["status"] == "queued" and not t.get("held") for t in visible["tasks"]
            ):
                break
            apply(visible, "worker.claim", {"id": n["id"]}, "测试调度器", now)
    if "_schedule_credit" in visible:
        state["_schedule_credit"] = visible["_schedule_credit"]
