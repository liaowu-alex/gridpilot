"""Node, template and queue operations on one transaction's state.

The caller owns authentication and serializes the read/modify/write transaction.
Workers pull tasks. No operation in this module connects to a host or evaluates
a template, task, or worker output as code.
"""

from __future__ import annotations

import json
import re
from copy import deepcopy
from ipaddress import ip_address
from itertools import chain
from uuid import uuid4

from . import quality, scheduler, task_groups, tools


def log(state, actor, action, target, detail, now, level="info"):
    events = state.setdefault("events", [])
    events.insert(
        0,
        {
            "id": uuid4().hex,
            "at": int(now),
            "actor": actor,
            "action": action,
            "target": str(target),
            "detail": detail,
            "level": level,
        },
    )
    del events[2000:]


def _fields(data, allowed):
    if not isinstance(data, dict) or not data.keys() <= allowed:
        raise ValueError("请求包含无法识别的字段")


def _text(value, label, limit=128, *, optional=False):
    if not isinstance(value, str):
        raise ValueError(f"{label}必须是文本")
    value = value.strip()
    if not optional and not value:
        raise ValueError(f"请填写{label}")
    if len(value) > limit or any(
        0xD800 <= ord(c) <= 0xDFFF
        or (ord(c) < 32 and (not optional or c not in "\n\r\t"))
        for c in value
    ):
        raise ValueError(f"{label}包含无效字符或超过 {limit} 个字符")
    return value


def _int(value, label, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{label}应为 {low} 至 {high} 的整数")
    return value


def _number(value, label, low, high):
    if type(value) not in (float, int) or not low <= value <= high:
        raise ValueError(f"{label}应为 {low} 至 {high} 的数值")
    return value


def _flag(value, label):
    if type(value) is not bool:
        raise ValueError(f"{label}应为布尔值")
    return value


def _payload(value):
    if not isinstance(value, dict):
        raise ValueError("参数必须是 JSON 对象")
    try:
        size = len(json.dumps(value, allow_nan=False, ensure_ascii=False).encode())
        if size <= 256 * 1024:
            return deepcopy(value)
    except (ValueError, TypeError, RecursionError):
        raise ValueError("参数必须是有效的 JSON") from None
    raise ValueError("单次参数不能超过 256 KiB")


def _get(rows, ident, label):
    if not isinstance(ident, str) or not ident:
        raise ValueError(f"请指定{label}")
    for row in rows:
        if row["id"] == ident:
            return row
    raise ValueError(f"{label}不存在或已删除")


def _endpoint(value):
    """Normalize display addresses without doing a DNS lookup."""
    msg = "请填写主机名或 IP 和端口，例如 10.0.0.12:8188"
    host, _, port = _text(value, "节点地址", 264).rpartition(":")
    if not re.fullmatch(r"[0-9]{1,5}", port) or not 1 <= int(port) <= 65535:
        raise ValueError(msg)
    if host.startswith("[") and host.endswith("]"):
        try:
            addr = ip_address(host[1:-1])
        except ValueError:
            raise ValueError(msg) from None
        if addr.version != 6 or "%" in host:
            raise ValueError(msg)
        host = f"[{addr}]"
    elif re.fullmatch(r"[0-9.]+", host):
        try:
            host = str(ip_address(host))
        except ValueError:
            raise ValueError(msg) from None
    else:
        host = host.lower()
        if len(host) > 253 or any(
            not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", part)
            for part in host.split(".")
        ):
            raise ValueError(msg)
    return f"{host}:{int(port)}"


def _capabilities(items):
    if not isinstance(items, list) or len(items) > 256:
        raise ValueError("节点能力应为列表，最多 256 项")
    weights = {}
    for item in items:
        _fields(item, {"name", "priority"})
        name = _text(item.get("name"), "任务类型")
        if name in weights:
            raise ValueError("同一节点不能重复绑定相同任务类型")
        weights[name] = _number(item.get("priority", 1), "类型权重", 0, 1_000_000)
    return [{"name": k, "priority": v} for k, v in weights.items()]


def _weights(node):
    return {cap["name"]: cap["priority"] for cap in node["capabilities"]}


def _unique(rows, item, field, label):
    if any(
        other["id"] != item["id"] and other[field].casefold() == item[field].casefold()
        for other in rows
    ):
        raise ValueError(f"{label}已存在")


def _resource(state, kind, verb, data, actor, now):
    """Edit whitelisted fields and check the complete proposed record before commit."""
    is_node = kind == "server"
    label = "节点" if is_node else "任务工具"
    rows = state[kind + "s"]
    old = None if verb == "create" else _get(rows, data.get("id"), label)
    if verb == "delete":
        _fields(data, {"id"})
        if is_node and any(
            t["server"] == old["id"] and t["status"] in {"queued", "running"}
            for t in state["tasks"]
        ):
            raise ValueError("该节点仍有排队或执行中的任务，请先完成或转移任务")
        # Submitted tasks already own snapshots of their template inputs.
        rows.remove(old)
        log(state, actor, "删除" + label, old["id"], old["name"], now, "warning")
        return old

    editable = {"name", "enabled"}
    editable |= (
        {"host", "region", "gpu", "vram", "slots", "capabilities"}
        if is_node
        else {"key", "description", "input"}
    )
    _fields(data, editable | ({"id"} if old else set()))
    if not data.keys() & editable:
        raise ValueError(f"请填写{label}信息")
    proposed = (
        dict(old)
        if old
        else {
            "id": ("s-" if is_node else "p-") + uuid4().hex[:12],
            "created": now,
            "enabled": True,
        }
    )
    proposed.update(data)
    proposed["name"] = _text(proposed.get("name"), label + "名称")
    _flag(proposed["enabled"], "启用状态")
    _unique(rows, proposed, "name", label + "名称")
    if is_node:
        if not old:
            proposed.update(
                online=False, heartbeat=None, usage=None, cpu=None, memory=None
            )
        proposed["host"] = _endpoint(proposed.get("host"))
        _unique(rows, proposed, "host", "节点地址")
        proposed["region"] = _text(proposed.get("region", "未分组"), "地区", 64)
        proposed["gpu"] = _text(proposed.get("gpu", "未知"), "显卡型号")
        proposed["vram"] = _number(proposed.get("vram", 0), "显存", 0, 65536)
        proposed["slots"] = _int(proposed.get("slots", 1), "并发数", 1, 1024)
        proposed["capabilities"] = _capabilities(proposed.get("capabilities", []))
        if tools.managed(state):
            previous = _weights(old) if old else {}
            for cap in proposed["capabilities"]:
                if cap["name"] not in previous:
                    tools.require_enabled(state, cap["name"])
        if old:
            linked = [
                t
                for t in state["tasks"]
                if t["server"] == old["id"] and t["status"] in {"queued", "running"}
            ]
            running = sum(t["status"] == "running" for t in linked)
            if proposed["slots"] < running:
                raise ValueError("并发数不能小于执行中的任务数")
            if proposed["host"] != old["host"]:
                if running:
                    raise ValueError("节点执行中，暂时无法更换地址")
                proposed.pop("reported_keys", None)
                proposed.pop("asset_inputs", None)
                proposed.update(
                    online=False, heartbeat=None, usage=None, cpu=None, memory=None
                )
            if "capabilities" in data:
                weights = _weights(proposed)
                if any(
                    t["key"] not in weights
                    and (weights or tools.explicit(state, t["key"]))
                    for t in linked
                ):
                    raise ValueError("仍有任务绑定在要移除的类型上，请先处理这些任务")
    else:
        proposed["key"] = _text(proposed.get("key"), "任务类型")
        if not old or proposed["enabled"] or proposed["key"] != old["key"]:
            tool = tools.require_enabled(state, proposed["key"])
            if "input" not in data and (not old or proposed["key"] != old["key"]):
                proposed["input"] = tool.get("input", {})
        proposed["description"] = _text(
            proposed.get("description", ""), "任务工具描述", 2048, optional=True
        )
        proposed["input"] = _payload(proposed.get("input", {}))
        proposed["updated"] = now
        # An explicitly shared template makes its previously server-only key public.
        tool = tools.find(state, proposed["key"])
        if tool:
            tool.pop("_server_only", None)
    action = ("创建" if not old else "编辑") + label
    if old and proposed["enabled"] != old["enabled"]:
        action = ("启用" if proposed["enabled"] else "停用") + label
    if old:
        old.update(proposed)
    else:
        rows.insert(0, proposed)
    log(state, actor, action, proposed["id"], proposed["name"], now)
    return proposed


def _target(state, ident, key):
    if ident is None:
        return None
    node = _get(state["servers"], ident, "节点")
    if not node["enabled"]:
        raise ValueError("指定节点处于维护状态，请选择其他节点或自动分配")
    if (node["capabilities"] or tools.explicit(state, key)) and key not in _weights(
        node
    ):
        raise ValueError("指定节点不支持该任务类型")
    return node["id"]


_EDITABLE = {"priority", "held", "server", "product", "priority_card"}
_TASK_FIELDS = _EDITABLE | {"name", "key", "template", "input", "asset_ids"}


def _new_ids(rows, prefix):
    # Imported IDs need not be numeric. Scan once even for a large group.
    ids = {row["id"] for row in rows}
    numeric = re.compile(rf"{prefix}-[0-9]{{1,18}}")
    serial = max((int(i[2:]) for i in ids if numeric.fullmatch(i)), default=10000)
    while True:
        serial += 1
        ident = f"{prefix}-{serial}"
        if ident not in ids:
            yield ident


def _build_task(state, data, actor, now, ident, parent_id):
    from . import assets

    template = {}
    if data.get("template") is not None:
        template = _get(state["templates"], data["template"], "任务工具")
        if not template["enabled"]:
            raise ValueError("该任务工具已停用")
    key = _text(data.get("key", template.get("key")), "任务类型")
    if template and key != template["key"]:
        raise ValueError("任务类型与所选任务工具不一致")
    tool = tools.require_enabled(state, key)
    task = {
        "id": ident,
        "parent_id": parent_id,
        "name": _text(data.get("name"), "任务名称"),
        "key": key,
        "template": template.get("id"),
        "owner": actor,
        "input": _payload(
            data.get("input", template.get("input", tool.get("input", {})))
        ),
        "server": _target(state, data.get("server"), key),
        "priority": _int(data.get("priority", 2), "优先级", 1, 4),
        "product": scheduler.product(
            state, data.get("product", scheduler.DEFAULT_PRODUCT)
        ),
        "priority_card": _flag(data.get("priority_card", False), "优先卡"),
        "queued_at": now,
        "held": _flag(data.get("held", False), "暂缓派发"),
        "status": "queued",
        "attempt": 1,
        "progress": 0,
        "message": "",
        "output": {},
        "created": now,
        "updated": now,
        "started": None,
        "finished": None,
    }
    if "asset_ids" in data:
        task["asset_ids"] = assets.references(state, data["asset_ids"])
        if task["asset_ids"]:
            # Old links were for reporting only. Never upgrade those in place.
            task["asset_delivery"] = True
    return task


def _create_task(state, data, actor, now):
    ids = _new_ids(state["tasks"], "T")
    groups = state.get("groups", [])
    group = None
    if "children" in data:
        _fields(data, _TASK_FIELDS | {"children"})
        if "asset_ids" in data:
            from . import assets

            assets.references(state, data["asset_ids"])
        children = data["children"]
        if not isinstance(children, list) or not 1 <= len(children) <= 100:
            raise ValueError("请一次提交 1 至 100 个子任务")
        group = {
            "id": next(_new_ids(chain(groups, state["tasks"]), "G")),
            "name": _text(data.get("name"), "主任务名称"),
            "owner": actor,
            "created": now,
        }
        defaults = {k: v for k, v in data.items() if k not in ("name", "children")}
        tasks = []
        size = 0
        for index, child in enumerate(children, 1):
            try:
                _fields(child, _TASK_FIELDS)
                fields = defaults | child
                if (
                    fields.get("product", scheduler.DEFAULT_PRODUCT)
                    != defaults.get("product", scheduler.DEFAULT_PRODUCT)
                    and "priority_card" not in child
                ):
                    # A group-wide pass only covers the group's original product.
                    fields["priority_card"] = False
                task = _build_task(state, fields, actor, now, next(ids), group["id"])
            except ValueError as exc:
                raise ValueError(f"第 {index} 个子任务 · {exc}") from None
            # A short reference to a template may expand into a large snapshot.
            size += len(json.dumps(task["input"], ensure_ascii=False).encode())
            if size > 512 * 1024:
                raise ValueError("子任务输入参数合计不能超过 512 KiB")
            tasks.append(task)
    else:
        _fields(data, _TASK_FIELDS | {"parent_id"})
        parent = data.get("parent_id")
        if parent is not None:
            _get(groups, parent, "主任务")
        tasks = [_build_task(state, data, actor, now, next(ids), parent)]

    # Validate every snapshot before inserting any rows or events.
    state["tasks"][:0] = reversed(tasks)
    for task in tasks:
        detail = task["name"] + (" · 暂缓派发" if task["held"] else " · 已入队")
        if task["parent_id"]:
            detail += " · 主任务 " + task["parent_id"]
        log(state, actor, "创建任务", task["id"], detail, now)
    if group:
        state.setdefault("groups", []).insert(0, group)
        detail = f"{group['name']} · {len(tasks)} 个子任务"
        log(state, actor, "创建主任务", group["id"], detail, now)
        return task_groups.summary(group, tasks)
    return tasks[0]


def _task_change(state, verb, task, data, now):
    """Return a patch and audit metadata. No writes until the whole batch validates."""
    status = task["status"]
    changes = {"updated": now}
    if verb == "cancel":
        if status not in {"queued", "running"}:
            raise ValueError(f"{task['id']} 已结束，无法取消")
        changes.update(status="cancelled", finished=now, message="已取消")
        return changes, "取消任务", task["name"], "warning"
    if verb == "retry":
        if status not in {"failed", "cancelled"}:
            raise ValueError(f"{task['id']} 仅失败或已取消的任务可重试")
        if task.get("asset_ids"):
            from . import assets

            if task.get("asset_delivery") is not True and not task.get("simulated"):
                raise ValueError(scheduler.LEGACY_ASSETS)
            assets.references(state, task["asset_ids"])
        tool = tools.find(state, task["key"])
        if tool and not tool["enabled"]:
            raise ValueError("该工具已停用，暂时无法重试")
        scheduler.product(state, task.get("product", scheduler.DEFAULT_PRODUCT))
        try:
            server = _target(state, task["server"], task["key"])
        except ValueError:
            server = None
        changes.update(
            status="queued",
            queued_at=now,
            progress=0,
            started=None,
            finished=None,
            attempt=task["attempt"] + 1,
            server=server,
            output={},
            message="",
        )
        detail = f"{task['name']} · 第 {changes['attempt']} 次尝试"
        if task["server"] and not server:
            detail += " · 原节点不可用，改为自动分配"
        return changes, "重试任务", detail, "info"
    if status != "queued":
        raise ValueError(f"{task['id']} 仅排队中的任务可以调整")
    if not data:
        raise ValueError("请选择待修改的任务属性")
    detail = []
    if "_demo_wait" in task:
        # Editing a static demo example makes it eligible for virtual workers.
        changes["queued_at"] = now
    if "priority" in data:
        changes["priority"] = _int(data["priority"], "优先级", 1, 4)
        detail.append(f"优先级 {changes['priority']}")
    if "product" in data:
        changes["product"] = scheduler.product(state, data["product"])
        detail.append("产品 " + changes["product"])
    if "priority_card" in data:
        changes["priority_card"] = _flag(data["priority_card"], "优先卡")
        detail.append("启用优先卡" if changes["priority_card"] else "移除优先卡")
    elif (
        task.get("priority_card")
        and "product" in changes
        and changes["product"] != task.get("product", scheduler.DEFAULT_PRODUCT)
    ):
        # A card is scoped to one product. A new grant must be explicit.
        changes["priority_card"] = False
        detail.append("更换产品，移除优先卡")
    if "server" in data:
        changes["server"] = _target(state, data["server"], task["key"])
        detail.append("节点 " + (changes["server"] or "自动分配"))
    if "held" in data:
        changes["held"] = _flag(data["held"], "暂缓派发")
        # Imported work can retain a historical binding no longer served by the node.
        # Check it on release even if the operator only changed the hold flag.
        if task.get("held") and not changes["held"]:
            changes["queued_at"] = now
            if "server" not in data:
                _target(state, task["server"], task["key"])
        detail.append("暂缓派发" if changes["held"] else "恢复派发")
    return changes, "调整任务", " · ".join(detail), "info"


def _change_tasks(state, verb, data, actor, now):
    batch = verb == "batch"
    ids = data.get("ids") if batch else [data.get("id")]
    if (
        not isinstance(ids, list)
        or not 1 <= len(ids) <= 500
        or not all(isinstance(i, str) and i for i in ids)
        or len(ids) != len(set(ids))
    ):
        raise ValueError("请指定 1 至 500 个不重复的任务编号")
    verb = data.get("action") if batch else verb
    if verb not in ("cancel", "retry", "update"):
        raise ValueError("不支持的任务操作")
    attrs = _EDITABLE if verb == "update" else set()
    _fields(data, ({"ids", "action"} if batch else {"id"}) | attrs)
    params = {k: data[k] for k in attrs if k in data}
    by_id = {t["id"]: t for t in state["tasks"]}
    plans = []
    for ident in ids:
        task = by_id.get(ident)
        if not task:
            raise ValueError("任务不存在")
        plans.append((task, *_task_change(state, verb, task, params, now)))
    for task, changes, action, detail, level in plans:
        task.update(changes)
        task.pop("_demo_wait", None)
        if verb == "cancel":
            quality.record(state, task)
        if verb == "retry":
            task.pop("quality_version", None)
        log(state, actor, action, task["id"], detail, now, level)
    return {"count": len(ids), "ids": ids} if batch else by_id[ids[0]]


def _asset_inputs(data, keys):
    """Normalize required file roles per locally advertised tool."""
    declarations = data.get("asset_inputs", {})
    if not isinstance(declarations, dict) or not declarations.keys() <= set(keys or []):
        raise ValueError("asset_inputs 只能声明本次上报的任务 Key")
    result = {}
    for key, roles in declarations.items():
        if (
            not isinstance(roles, list)
            or not 1 <= len(roles) <= 2
            or any(role not in ("video", "portrait") for role in roles)
            or len(roles) != len(set(roles))
        ):
            raise ValueError("每个任务 Key 的素材类型应为不重复的 video、portrait 列表")
        result[key] = sorted(roles)
    return result


def _worker(state, verb, data, actor, now):
    node = _get(state["servers"], data.get("id"), "节点")
    keys = None
    if "keys" in data and verb in ("heartbeat", "claim"):
        keys = data["keys"]
        if (
            not isinstance(keys, list)
            or len(keys) > 256
            or any(_text(key, "任务 Key") != key for key in keys)
            or len(set(keys)) != len(keys)
        ):
            raise ValueError("执行端的任务 Key 应为不重复的列表，最多 256 项")
    if verb == "heartbeat":
        metrics = {"cpu", "memory", "usage"}
        _fields(data, metrics | {"id", "keys", "asset_inputs"})
        inputs = _asset_inputs(data, keys)
        update = {
            k: _number(data[k], "使用率", 0, 100) if data[k] is not None else None
            for k in metrics
            if k in data
        }
        if not node["online"]:
            log(state, actor, "节点上线", node["id"], node["name"], now, "success")
        if keys is None:
            node.pop("reported_keys", None)  # Older workers only report metrics.
        else:
            node["reported_keys"] = sorted(keys)
        if inputs:
            node["asset_inputs"] = inputs
        else:
            node.pop("asset_inputs", None)
        node.update(update, online=True, heartbeat=now)
        return node

    if not node["online"]:
        raise ValueError("节点已离线，请先上报心跳")
    if verb == "claim":
        _fields(data, {"id", "keys", "asset_inputs"})
        inputs = _asset_inputs(data, keys)
        if not node["enabled"]:
            return {}
        running = sum(
            t["status"] == "running" and t["server"] == node["id"]
            for t in state["tasks"]
        )
        if running >= node["slots"]:
            return {}
        # A caller can further narrow its own claim, never update node grants.
        advertised = node.get("asset_inputs", {})
        if keys is not None or advertised:
            # A stale process must not grab a linked job, or accidentally run
            # an unlinked one using its workflow's preconfigured local files.
            reported = node.get("reported_keys", keys or [])
            available = set(reported)
            if keys is not None:
                available.intersection_update(keys)
            available = {key for key in available if inputs.get(key) == advertised.get(key)}
            node = node | {"reported_keys": available}
        task = scheduler.pick(state, node, now)
        if task is None:
            return {}
        quality.pin(state, task)
        task.update(
            server=node["id"],
            status="running",
            started=now,
            updated=now,
            finished=None,
            progress=0,
            message="",
        )
        log(
            state,
            actor,
            "领取任务",
            task["id"],
            f"{node['name']} · 第 {task['attempt']} 次尝试",
            now,
        )
        return task

    _fields(data, {"id", "task", "attempt", "progress", "status", "message", "output"})
    task = _get(state["tasks"], data.get("task"), "任务")
    attempt = _int(data.get("attempt"), "尝试次数", 1, 2**31 - 1)
    if (
        task["status"] != "running"
        or task["server"] != node["id"]
        or attempt != task["attempt"]
    ):
        raise ValueError("任务已结束或当前执行权已失效")
    status = data.get("status")
    if status not in ("running", "success", "failed"):
        raise ValueError("上报的任务状态无效")
    progress = _int(data.get("progress"), "进度", 0, 100)
    if status == "success":
        progress = 100
    if progress < task["progress"]:
        raise ValueError("任务进度不能倒退")
    changes = {"status": status, "progress": progress, "updated": now}
    if "message" in data:
        changes["message"] = _text(data["message"], "消息", 4096, optional=True)
    if "output" in data:
        changes["output"] = _payload(data["output"])
    if status != "running":
        changes["finished"] = now
        log(
            state,
            actor,
            "任务完成" if status == "success" else "任务失败",
            task["id"],
            f"{node['name']} · 第 {attempt} 次尝试",
            now,
            "success" if status == "success" else "error",
        )
    task.update(changes)
    if status != "running":
        quality.record(state, task)
    return task


def expire(state, now, timeout=90):
    """Mark stale nodes offline and end their leases without re-executing work."""
    _int(timeout, "心跳超时", 1, 2**31 - 1)
    expired = set()
    for node in state["servers"]:
        if node["online"] and (
            node.get("heartbeat") is None or now - node["heartbeat"] >= timeout
        ):
            node.update(online=False, usage=None, cpu=None, memory=None)
            expired.add(node["id"])
            log(
                state,
                "系统",
                "节点离线",
                node["id"],
                node["name"] + " · 心跳超时",
                now,
                "warning",
            )
    if expired:
        for task in state["tasks"]:
            if task["status"] == "running" and task["server"] in expired:
                task.update(
                    status="failed",
                    updated=now,
                    finished=now,
                    message=("节点心跳超时 · " + (task.get("message") or "")).rstrip(
                        " ·"
                    ),
                )
                quality.record(state, task)
                log(
                    state,
                    "系统",
                    "任务中断",
                    task["id"],
                    "执行节点心跳超时",
                    now,
                    "error",
                )
    return len(expired)


def apply(state, action, data, actor, now):
    """Apply one validated operation. Unsupported fields cannot overwrite system state."""
    if not isinstance(action, str) or not isinstance(data, dict):
        raise ValueError("操作或参数格式无效")
    kind, _, verb = action.partition(".")
    if kind in ("server", "template") and verb in ("create", "update", "delete"):
        return _resource(state, kind, verb, data, actor, now)
    if kind == "tool" and verb in ("create", "update"):
        return tools.change(state, verb, data, actor, now)
    if action == "task.create":
        return _create_task(state, data, actor, now)
    if kind == "task" and verb in ("update", "cancel", "retry", "batch"):
        return _change_tasks(state, verb, data, actor, now)
    if kind == "worker" and verb in ("heartbeat", "claim", "report"):
        result = _worker(state, verb, data, actor, now)
        if verb == "claim" and result.get("asset_ids") and not result.get("simulated"):
            from . import assets

            return assets.worker_result(state, result)
        if "asset_ids" in result:
            result = result.copy()
            del result["asset_ids"]
            result.pop("asset_delivery", None)
        return result
    raise ValueError("未知操作")
