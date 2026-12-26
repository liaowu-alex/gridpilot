"""Workspace tool contracts. Keys route jobs, never executable commands or URLs."""

import re
from uuid import uuid4


def find(state, key):
    return next((t for t in state.get("tools", ()) if t["key"] == key), None)


def managed(state):
    # Old callers keep their free-form keys until an operator adopts the catalog.
    return any(not t["legacy"] for t in state.get("tools", ()))


def explicit(state, key):
    tool = find(state, key)
    return tool is not None and not tool["legacy"]


def require_enabled(state, key):
    tool = find(state, key)
    if tool is None:
        if managed(state):
            raise ValueError("请先在工具管理中注册此任务 Key")
        return {}
    if not tool["enabled"]:
        raise ValueError("该工具已停用，请选择已启用的工具")
    return tool


def _entry(key):
    return dict(
        id="tool-" + uuid4().hex,
        key=key,
        name=key,
        description="",
        kind="worker",
        input={},
        output={},
        enabled=True,
        legacy=True,
    )


def initialize(state, *, demo=False):
    """Migrate only identifiers. Never mine live job inputs or node metadata."""
    rows = state.setdefault("tools", [])
    known = {t["key"] for t in rows}
    if demo:
        # Read immutable public fixtures, never a member's modified template or spec.
        from . import quality_demo, seed

        specs = {s["key"]: s for s in quality_demo.standards(0)}
        for key, name, description, _ in seed._WORKFLOWS:
            if key in known:
                continue
            rows.append(
                dict(
                    _entry(key),
                    id="tool-demo-" + key,
                    name=name,
                    description=description,
                    kind="comfyui",
                    input=specs[key]["example_input"],
                    output=specs[key]["example_output"],
                )
            )
            known.add(key)

    for t in state.get("templates", ()):
        if t["key"] not in known:
            rows.append(_entry(t["key"]))
            known.add(t["key"])
    for server in state.get("servers", ()):
        for cap in server["capabilities"]:
            if cap["name"] not in known:
                rows.append(dict(_entry(cap["name"]), _server_only=True))
                known.add(cap["name"])


def public(tool):
    return {k: v for k, v in tool.items() if not k.startswith("_")}


def visible(state, rights):
    if "tools.read" not in rights:
        return []
    return [
        public(t)
        for t in state.get("tools", ())
        if not t.get("_server_only") or "servers.read" in rights
    ]


def check_visibility(state, rights, action, data):
    """A template editor must not be able to adopt a server-only key by guessing it."""
    if "servers.read" in rights:
        return
    if action == "tool.update":
        if not any(t["id"] == data.get("id") for t in visible(state, rights)):
            raise ValueError("工具不存在或不可用")
    if action in ("task.create", "template.create", "template.update"):
        parts = data.get("children")
        for item in [data] + (parts if isinstance(parts, list) else []):
            key = item.get("key") if isinstance(item, dict) else None
            tool = find(state, key.strip()) if isinstance(key, str) else None
            if tool and tool.get("_server_only"):
                raise ValueError("请先在工具管理中注册此任务 Key")


def change(state, verb, data, actor, now):
    from . import ops

    fields = {"key", "name", "kind", "description", "enabled", "input", "output"}
    old = None
    if verb == "update":
        old = ops._get(state.get("tools", []), data.get("id"), "工具")
        fields.add("id")
        if data.keys() <= {"id"}:
            raise ValueError("请填写工具信息")
    ops._fields(data, fields)
    key = ops._text(data.get("key", old and old["key"]), "任务 Key")
    if old:
        if key != old["key"]:
            raise ValueError("任务 Key 创建后不可更改")
    else:
        if not re.fullmatch(r"[A-Za-z0-9._-]+", key):
            raise ValueError("任务 Key 仅支持英文字母、数字、点、下划线和短横线")
        if find(state, key):
            raise ValueError("该任务 Key 已被使用")
    proposed = (old or _entry(key)) | data
    proposed.update(
        key=key,
        name=ops._text(data.get("name", old and old["name"]), "工具名称"),
        description=ops._text(proposed["description"], "工具说明", 2048, optional=True),
        input=ops._payload(proposed["input"]),
        output=ops._payload(proposed["output"]),
        enabled=ops._flag(proposed["enabled"], "启用状态"),
        legacy=False,
    )
    if proposed["kind"] not in ("worker", "comfyui"):
        raise ValueError("不支持该调用方式")
    if not old or old["legacy"]:
        # Adoption changes scheduling. Never strand a task pinned to a wildcard.
        wildcard = {
            n["id"] for n in state.get("servers", ()) if not n["capabilities"]
        }
        if any(
            job["key"] == key
            and job["status"] == "queued"
            and job["server"] in wildcard
            for job in state.get("tasks", ())
        ):
            raise ValueError("仍有排队任务指定了通用节点，请先绑定该 Key 或改为自动分配")
    proposed.pop("_server_only", None)
    was_managed = managed(state)
    action = "注册工具"
    if old:
        action = "编辑工具"
        if old["enabled"] != proposed["enabled"]:
            action = "启用工具" if proposed["enabled"] else "停用工具"
        old.clear()
        old.update(proposed)
    else:
        state.setdefault("tools", []).insert(0, proposed)
    if not was_managed:
        # Preserve pre-catalog API keys added since migration. The explicit row wins.
        initialize(state)
    ops.log(state, actor, action, proposed["id"], proposed["name"], now)
    return proposed
