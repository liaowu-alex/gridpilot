"""Workspace-wide product policy, separate from priority on a single job."""

from . import ops, scheduler, task_groups


def projected(state, rights, now):
    if "tasks.read" not in rights:
        return {}
    if now is None:
        import time

        now = state.get("now", int(time.time()))
    preview = scheduler.preview(state, now)
    if "servers.read" not in rights:
        # Don't expose node identifiers or addresses to users who only manage jobs.
        for item in preview:
            if item.get("blocked"):
                item["reason"] = "暂停派发或等待可用资源"
    return {
        "scheduler": scheduler.config(state),
        "schedule_revision": state.get("schedule_revision", 0),
        "queue_preview": preview,
        "groups": task_groups.summaries(state),
    }


def update(state, data, actor, now):
    ops._fields(data, {"config", "revision"})
    version = state.get("schedule_revision", 0)
    if type(data.get("revision")) is not int or data["revision"] != version:
        raise ValueError("策略已被其他人调整，请关闭面板并刷新后重试")
    policy = scheduler.validate_config(data.get("config"))
    known = {item["id"] for item in policy["products"]}
    if any((t.get("product") or "default") not in known for t in state["tasks"]):
        raise ValueError("仍有任务引用这个产品，请保留原产品编号")
    prior = scheduler.config(state)
    if policy == prior:
        raise ValueError("策略未变化，无需保存")
    state["scheduler"] = policy
    state["schedule_revision"] = version + 1

    def scheduling_fields(cfg):
        return cfg["weights"], {p["id"]: p["tier"] for p in cfg["products"]}

    if scheduling_fields(policy) != scheduling_fields(prior):
        state.pop("_schedule_credit", None)
    ops.log(
        state,
        actor,
        "更新调度策略",
        f"v{version + 1}",
        "下次领取生效，运行中的任务不变",
        now,
    )
    return {"revision": version + 1, "config": policy}
