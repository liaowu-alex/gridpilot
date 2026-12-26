"""Versioned, per-attempt tool quality. Stored in the same transaction as completion."""

from copy import deepcopy
from uuid import uuid4

from . import checks


def standard(state, key, version=None):
    """Versions are append-only, including a disabled version."""
    return next(
        (
            v
            for v in reversed(state.get("standards", []))
            if v["key"] == key and (version is None or v["version"] == version)
        ),
        None,
    )


def pin(state, task):
    current = standard(state, task["key"])
    task["quality_version"] = (
        current["version"] if current and current["enabled"] else None
    )


def _judge(row, spec):
    row.update(
        version=spec["version"],
        checks=checks.evaluate(
            spec["rules"], row["input"], row["output"], row["seconds"]
        ),
    )
    failures = [c for c in row["checks"] if not c["passed"]]
    row["total"] = len(row["checks"])
    row["passed"] = row["total"] - len(failures)
    if failures:
        c = failures[0]
        row.update(decision="fail", reason=c["path"] + " · " + c["reason"])
    elif spec["manual"]:
        row.update(decision="review", reason=spec["manual"])
    else:
        row.update(decision="pass", reason="自动检查全部通过")


def record(state, task, *, historical=False):
    status = task["status"]
    if status not in ("success", "failed", "cancelled") or (
        status == "cancelled" and not task.get("started")
    ):
        return
    records = state.setdefault("evaluations", [])
    # The task id + attempt is unique even if a failed task is requeued.
    if not historical and any(
        r["task"] == task["id"] and r["attempt"] == task["attempt"] for r in records
    ):
        return
    finished = task.get("finished") or task["updated"]
    seconds = max(0, finished - task["started"]) if task.get("started") else None
    row = dict(
        id=uuid4().hex,
        task=task["id"],
        name=task["name"],
        attempt=task["attempt"],
        key=task["key"],
        version=task.get("quality_version"),
        server=task.get("server"),
        input=deepcopy(task.get("input", {})),
        output=deepcopy(task.get("output", {})),
        seconds=seconds,
        finished=finished,
        execution=status,
        checks=[],
        total=0,
        passed=0,
        decision="unrated",
        reason="执行时没有启用评测标准",
        review=None,
        backfill=None,
        simulated=bool(task.get("simulated")),
    )
    if task.get("asset_ids"):
        row["asset_ids"] = task["asset_ids"].copy()
        if task.get("asset_delivery") and not task.get("simulated"):
            row["asset_delivery"] = True
    if status != "success":
        row.update(
            decision="error" if status == "failed" else "cancelled",
            reason=task.get("message") or "没有可评测的产出",
        )
    elif row["version"] is not None:
        spec = standard(state, row["key"], row["version"])
        if spec:
            _judge(row, spec)
    elif historical:
        row["reason"] = "升级或导入前的产出，未按新标准评测"
    if not historical and row["decision"] in ("review", "fail", "pass"):
        _log_result(state, row, "自动评测", finished)
    if historical:
        records.append(row)
    else:
        records.insert(0, row)
    return row


def _log_result(state, row, actor, at):
    from . import ops

    labels = {"pass": "合格", "fail": "未达标", "review": "待复核"}
    ops.log(
        state,
        actor,
        "产出评测",
        row["task"],
        f"第 {row['attempt']} 次 · {row['key']} v{row['version']} · {labels[row['decision']]} · 自动检查 {row['passed']}/{row['total']}",
        at,
        "warning" if row["decision"] == "fail" else "info",
    )


def initialize(state, demo, now):
    """One-time, non-destructive upgrade for old workspace snapshots."""
    if "evaluations" in state:
        return
    state["evaluations"] = []
    state["standards"] = []
    if demo:
        from . import quality_demo

        state["standards"] = quality_demo.standards(now)
    # Build in time order. Never synthesize file metadata for imported or real runs.
    samples = 0
    for task in sorted(
        state["tasks"], key=lambda t: t.get("finished") or t["updated"], reverse=True
    ):
        seeded = (
            demo
            and task.get("simulated")
            and not task.get("_virtual")
            and task.get("attempt") == 1
        )
        if seeded:
            pin(state, task)
            if (
                task["status"] == "success"
                and task["output"].get("file")
                and task.get("started")
            ):
                task["output"].update(
                    quality_demo.output(
                        task, task["finished"] - task["started"], seeded=True
                    )
                )
        r = record(state, task, historical=True)
        if seeded and r and r["decision"] == "review":
            # Retain the newest items as an actionable review queue.
            samples += 1
            if samples > 5:
                ok = samples % 11 != 0
                note = (
                    "测试记录 · 符合验收标准"
                    if ok
                    else "测试记录 · 主体细节有偏差，需重新生成"
                )
                r.update(
                    decision="pass" if ok else "fail",
                    reason=note,
                    review=dict(
                        actor="测试审核员",
                        at=min(now, r["finished"] + 90),
                        note=note,
                        passed=ok,
                    ),
                )
    state["evaluations"].sort(key=lambda r: r["finished"], reverse=True)


def summary(row):
    out = {k: v for k, v in row.items() if k not in ("input", "output", "checks")}
    out["reason"] = out["reason"][:160]
    return out


def _prepare(data):
    from . import ops

    ops._fields(
        data,
        {
            "key",
            "name",
            "base",
            "enabled",
            "rules",
            "manual",
            "example_input",
            "example_output",
            "example_seconds",
        },
    )
    rules = checks.validate(data.get("rules", []))
    text = ops._text(data.get("manual", ""), "复核标准", 1500, optional=True)
    if not rules and not text:
        raise ValueError("请至少添加一条自动规则，或填写人工复核标准")
    return dict(
        key=ops._text(data.get("key"), "工具类型"),
        name=ops._text(data.get("name"), "标准名称"),
        rules=rules,
        manual=text,
        enabled=ops._flag(data.get("enabled", True), "启用状态"),
        example_input=ops._payload(data.get("example_input", {})),
        example_output=ops._payload(data.get("example_output", {})),
        example_seconds=ops._int(
            data.get("example_seconds", 0), "样例耗时", 0, 31536000
        ),
    )


def action(state, verb, data, actor, now):
    from . import ops

    if verb in ("preview", "publish"):
        spec = _prepare(data)
        old = standard(state, spec["key"])
        version = old["version"] if old else 0
        trial = {
            "input": spec["example_input"],
            "output": spec["example_output"],
            "seconds": spec["example_seconds"],
        }
        _judge(trial, dict(spec, version=version + 1))
        if verb == "preview":
            return trial
        base = ops._int(data.get("base", 0), "基础版本", 0, 2**31 - 1)
        if base != version:
            raise ValueError("该工具已有新版本，请关闭编辑器并刷新后再修改")
        if spec["enabled"] and trial["decision"] == "fail":
            raise ValueError("预期样例没有通过规则，请先试评并修正标准或样例")
        spec.update(version=version + 1, actor=actor, created=now)
        state["standards"].append(spec)
        ops.log(
            state,
            actor,
            "发布评测标准" if spec["enabled"] else "停用评测标准",
            spec["key"],
            f"{spec['name']} · v{version + 1}",
            now,
        )
        return spec

    if verb not in ("review", "backfill"):
        raise ValueError("未知评测操作")
    row = ops._get(state["evaluations"], data.get("id"), "评测记录")
    if verb == "review":
        ops._fields(data, {"id", "passed", "note"})
        if row["decision"] != "review" or row["review"]:
            raise ValueError("此记录不再等待复核，请刷新查看最新结论")
        passed = ops._flag(data.get("passed"), "复核结论")
        note = ops._text(data.get("note"), "复核意见", 1500)
        row.update(
            decision="pass" if passed else "fail",
            reason=note,
            review=dict(actor=actor, at=now, note=note, passed=passed),
        )
        ops.log(
            state,
            actor,
            "人工复核",
            row["task"],
            f"第 {row['attempt']} 次 · {'合格' if passed else '未达标'} · {note}",
            now,
            "success" if passed else "warning",
        )
    else:
        ops._fields(data, {"id", "version"})
        spec = standard(state, row["key"])
        if row["decision"] != "unrated" or row["execution"] != "success":
            raise ValueError("仅可补评尚未评测的成功产出")
        if (
            not spec
            or not spec["enabled"]
            or spec["version"] != ops._int(data.get("version"), "版本", 1, 2**31 - 1)
        ):
            raise ValueError("请先确认当前启用的标准版本")
        _judge(row, spec)
        row["backfill"] = {"at": now, "actor": actor}
        _log_result(state, row, actor, now)
    return summary(row)
