"""Workspace permissions. Resolve every request from the current account row."""

import json

from . import assets, quality, tools


class AccessDenied(Exception):
    pass


REQUIRES = {
    "assets.write": ["assets.read"],
    "tasks.write": ["tasks.read", "templates.read"],
    "templates.write": ["templates.read"],
    "templates.read": ["tools.read"],
    "tools.write": ["tools.read"],
    "quality.review": ["quality.read"],
    "quality.publish": ["quality.read", "tools.read"],
    "lab.run": ["lab.read"],
    "lab.import": ["lab.run", "lab.read"],
    "servers.write": ["servers.read", "tools.read"],
    "alerts.ack": ["alerts.read"],
}
PLATFORM = {"members.manage", "tokens.manage"}
SCOPES = (
    set(REQUIRES) | {"events.read"} | {p for group in REQUIRES.values() for p in group}
)


def expand(*scopes):
    result = set(scopes)
    pending = list(scopes)
    while pending:
        for need in REQUIRES.get(pending.pop(), ()):
            if need not in result:
                result.add(need)
                pending.append(need)
    return sorted(result)


ROLES = {
    "admin": sorted(SCOPES | PLATFORM),
    "operator": expand("assets.read", "tasks.write", "quality.review", "lab.run", "alerts.ack"),
    "designer": expand("assets.write", "templates.write"),
    "tester": expand("assets.read", "quality.review", "quality.publish", "lab.import"),
    "ops": expand("servers.write", "tools.write", "tasks.read", "alerts.ack"),
    "viewer": expand("tasks.read", "templates.read", "quality.read", "lab.read"),
}
POLICY = {"roles": ROLES, "requires": REQUIRES}
PUBLIC = "id,username,email,role,active,created,last_login,permissions"


def assignment(role, data):
    """NULL tracks the preset. An empty JSON array deliberately grants nothing."""
    if not isinstance(role, str) or role not in ROLES:
        raise ValueError("成员角色无效")
    if "permissions" not in data:
        return None
    items = data["permissions"]
    if not isinstance(items, list) or not all(isinstance(p, str) for p in items):
        raise ValueError("权限应为字符串列表")
    if role == "admin":
        if set(items) != set(ROLES[role]):
            raise ValueError("管理员拥有全部权限，不可单独调整")
        return None
    if not set(items) <= SCOPES:
        raise ValueError("权限不存在或仅限管理员")
    effective = expand(*items)
    return None if effective == ROLES[role] else json.dumps(effective)


def identity(row, demo_role=None):
    user = dict(row)
    role = user["role"] = demo_role or user["role"]
    grants = user["permissions"]
    user["custom"] = not demo_role and role != "admin" and grants is not None
    if user["custom"]:
        user["permissions"] = expand(*(set(json.loads(grants)) & SCOPES))
    else:
        user["permissions"] = ROLES[role]
    return user


def public(user):
    return {k: user[k] for k in PUBLIC.split(",")} | {"custom": user["custom"]}


def require(user, *scopes):
    if not any(scope in user["permissions"] for scope in scopes):
        raise AccessDenied("当前账号没有此操作权限")


_ACTIONS = {
    **dict.fromkeys(
        ("task.create", "task.update", "task.cancel", "task.retry", "task.batch"),
        "tasks.write",
    ),
    **dict.fromkeys(
        ("template.create", "template.update", "template.delete"), "templates.write"
    ),
    **dict.fromkeys(
        ("server.create", "server.update", "server.delete"), "servers.write"
    ),
    **dict.fromkeys(
        ("member.create", "member.update", "member.password", "demo.reset"),
        "members.manage",
    ),
    "asset.update": "assets.write",
    "scheduler.update": "members.manage",
    "tool.create": "tools.write",
    "tool.update": "tools.write",
    "token.issue": "tokens.manage",
    "token.revoke": "tokens.manage",
    "quality.publish": "quality.publish",
    "quality.review": "quality.review",
    "quality.backfill": "quality.review",
    "alert.ack": "alerts.ack",
}
_ALERT_SOURCES = {
    "offline": "servers.read",
    "load": "servers.read",
    "fail": "tasks.read",
    "quality": "quality.read",
}

# Existing audit rows have no module column. Only known actions can reveal
# free text. A worker's name or binding may occur in both actor and detail.
_EVENT_SCOPES = {
    **{key: {"tasks.read"} for key in ("创建任务", "取消任务", "创建主任务")},
    **{
        key: {"tasks.read", "servers.read"}
        for key in (
            "领取任务",
            "任务完成",
            "任务失败",
            "任务中断",
            "调整任务",
            "重试任务",
        )
    },
    **{key: {"servers.read"} for key in ("节点上线", "节点离线", "进入维护")},
    **{
        key: {"quality.read"}
        for key in ("发布评测标准", "停用评测标准", "人工复核", "产出评测")
    },
    **{
        key: {"tools.read"}
        for key in ("注册工具", "编辑工具", "启用工具", "停用工具")
    },
    "新增资产": {"assets.read"},
    "编辑资产": {"assets.read"},
    "绑定素材": {"quality.read", "servers.read"},
    "运行回归测试": {"lab.read"},
    "离线导入": {"servers.read", "templates.read", "tasks.read"},
    **{
        verb + label: {scope}
        for label, scope in (
            ("节点", "servers.read"), ("模板", "templates.read"), ("任务工具", "templates.read")
        )
        for verb in ("创建", "编辑", "启用", "停用", "删除")
    },
}


def _events(state, rights):
    if "events.read" not in rights:
        return []
    if "members.manage" in rights:
        return state["events"]
    result = []
    for row in state["events"]:
        action = row["action"]
        if action == "确认告警":
            source = _ALERT_SOURCES.get(row["target"].partition(":")[0])
            allowed = "alerts.read" in rights and source in rights
        else:
            required = _EVENT_SCOPES.get(action)
            allowed = required and required <= rights
        if allowed:
            result.append(row)
        else:
            result.append(
                {
                    **{k: row[k] for k in ("id", "at", "level", "action")},
                    "actor": "—",
                    "target": "—",
                    "detail": "该操作的详细信息受限",
                }
            )
    return result


def authorize(user, action, data, state=None):
    if action == "quality.preview":
        return require(user, "quality.review", "quality.publish")
    if action not in _ACTIONS:
        raise ValueError("不支持的操作")
    require(user, _ACTIONS[action])
    if action == "task.retry" or (action == "task.batch" and data.get("action") == "retry"):
        # A retry reuses its immutable links even though the request only names tasks.
        if "assets.read" not in user["permissions"]:
            ids = data.get("ids") if action == "task.batch" else [data.get("id")]
            if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
                raise ValueError("请指定任务编号")
            selected = set(ids)
            if state is None or any(t.get("asset_ids") and t["id"] in selected for t in state["tasks"]):
                require(user, "assets.read")
    if action in ("task.create", "task.update", "task.batch"):
        children = data.get("children")
        parts = [data] + (
            [c for c in children if isinstance(c, dict)]
            if isinstance(children, list)
            else []
        )
        if any("asset_ids" in item for item in parts):
            require(user, "assets.read")
        # Priority passes stand for an upstream entitlement, not an operator preference.
        if user["role"] != "admin" and any("priority_card" in item for item in parts):
            raise AccessDenied("只有管理员可以设置优先卡")
        if any(part.get("server") is not None for part in parts[1:]):
            require(user, "servers.read")
    # Omitting the field keeps the binding. Null on update would remove it.
    if (
        action.startswith("task.")
        and "server" in data
        and (action != "task.create" or data["server"] is not None)
    ):
        require(user, "servers.read")
    if action == "alert.ack":
        ident = data.get("id")
        if not isinstance(ident, str) or not 1 <= len(ident) <= 160:
            raise ValueError("告警编号无效")
        source = _ALERT_SOURCES.get(ident.partition(":")[0])
        if not source:
            raise ValueError("告警编号无效")
        require(user, source)


def project(row, kind, rights):
    """Apply the same projection to state, detail reads and mutation results."""
    if kind == "tool":
        return tools.public(row)
    if "members.manage" in rights:
        return row
    visible = row.copy()
    # Imported reference metadata can carry raw hosts and cross-module IDs.
    visible.pop("legacy", None)
    if "assets.read" not in rights:
        visible.pop("asset_ids", None)
        visible.pop("asset_delivery", None)
    if kind in ("task", "quality") and "servers.read" not in rights:
        visible["server"] = None
    if kind == "task":
        if "templates.read" not in rights:
            visible.pop("input", None)
            visible.pop("template", None)
        if "quality.read" not in rights:
            visible.pop("output", None)
            visible.pop("quality_version", None)
    return visible


def snapshot(state, rights, now=None):
    from . import dispatch

    rights = set(rights)

    def rows(key, kind):
        if key + ".read" not in rights:
            return []
        return [project(row, kind, rights) for row in state[key]]

    fields = {"at"}
    if "servers.read" in rights:
        fields.update(("cpu", "gpu", "memory"))
    if "tasks.read" in rights:
        fields.update(("running", "queued"))
    metrics = []
    if len(fields) > 1:
        metrics = [
            {k: v for k, v in row.items() if k in fields} for row in state["metrics"]
        ]
    acks = {}
    if "alerts.read" in rights:
        acks = {
            key: ack
            for key, ack in state.get("acks", {}).items()
            if _ALERT_SOURCES.get(key.partition(":")[0]) in rights
        }
    visible_tools = tools.visible(state, rights)
    contracts = {}
    if "tasks.write" in rights and "assets.read" in rights:
        visible_keys = {t["key"] for t in visible_tools}
        for node in state["servers"]:
            if not node["online"] or not node["enabled"]:
                continue
            for cap in node["capabilities"]:
                key = cap["name"]
                if key not in visible_keys or key not in (node.get("reported_keys") or []):
                    continue
                modes = contracts.setdefault(key, [])
                roles = sorted(node.get("asset_inputs", {}).get(key, ()))
                if roles not in modes:
                    modes.append(roles)
    return {
        **dispatch.projected(state, rights, now),
        "asset_modes": contracts,
        "assets": assets.snapshot(state, now) if "assets.read" in rights else [],
        "servers": rows("servers", "server"),
        "tasks": rows("tasks", "task"),
        "templates": rows("templates", "template"),
        "tools": visible_tools,
        "tools_managed": "tools.read" in rights and tools.managed(state),
        "metrics": metrics,
        "acks": acks,
        "events": _events(state, rights),
        "standards": state["standards"] if "quality.read" in rights else [],
        "evaluations": [
            project(quality.summary(r), "quality", rights) for r in state["evaluations"]
        ]
        if "quality.read" in rights
        else [],
    }
