"""Durable, admin-only history of manual changes, separate from workspace events."""

import json
import re
import time
from contextlib import closing
from urllib.parse import unquote

from flask import current_app, g, has_request_context, jsonify, request

from . import access, store

_SCHEMA = """
CREATE TABLE IF NOT EXISTS audit_log (
 id INTEGER PRIMARY KEY AUTOINCREMENT, at INTEGER NOT NULL,
 actor_id INTEGER, actor TEXT NOT NULL,
 action TEXT NOT NULL, label TEXT NOT NULL, target TEXT NOT NULL,
 reason TEXT NOT NULL, reason_source TEXT NOT NULL,
 status TEXT NOT NULL, code INTEGER NOT NULL, result TEXT NOT NULL,
 before TEXT NOT NULL, after TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS audit_action ON audit_log(action,id);
CREATE INDEX IF NOT EXISTS audit_status ON audit_log(status,id);
"""

_LABELS = {
    "auth.setup": "初始化工作区",
    "account.update": "更新个人资料",
    "member.create": "添加成员",
    "member.update": "调整成员权限或状态",
    "member.password": "重置成员密码",
    "server.create": "创建节点",
    "server.update": "编辑节点",
    "server.delete": "删除节点",
    "token.issue": "签发节点令牌",
    "token.revoke": "撤销节点令牌",
    "tool.create": "注册工具",
    "tool.update": "编辑工具",
    "asset.create": "新增资产",
    "asset.update": "编辑资产",
    "template.create": "创建任务工具",
    "template.update": "编辑任务工具",
    "template.delete": "删除任务工具",
    "task.create": "创建任务",
    "task.update": "调整任务",
    "task.cancel": "取消任务",
    "task.retry": "重试任务",
    "task.batch": "批量处理任务",
    "alert.ack": "确认告警",
    "quality.publish": "发布评测标准",
    "quality.review": "人工复核",
    "quality.backfill": "补评产出",
    "media.bind": "绑定评测素材",
    "lab.run": "运行回归测试",
    "demo.reset": "重置测试数据",
    "scheduler.update": "更新调度策略",
}
_FAILURES = {
    400: "参数或业务条件未通过校验",
    401: "未登录或会话已失效",
    403: "权限或请求校验未通过",
    409: "用户名或邮箱冲突",
    413: "提交内容过大",
}
_FIELDS = {
    "name": "名称",
    "enabled": "启用状态",
    "host": "地址",
    "region": "地区",
    "gpu": "显卡",
    "vram": "显存",
    "slots": "并发数",
    "capabilities": "支持类型",
    "key": "任务 Key",
    "kind": "调用方式",
    "output": "输出样例",
    "description": "描述",
    "input": "输入参数",
    "priority": "优先级",
    "priority_card": "优先卡",
    "product": "所属产品",
    "held": "派发状态",
    "server": "执行节点",
    "role": "角色",
    "active": "账号状态",
    "permissions": "权限",
    "email": "邮箱",
    "password": "密码",
}
_SAFE = {
    "server": ("enabled", "slots", "vram"),
    "asset": ("enabled", "kind"),
    "template": ("enabled",),
    "tool": ("enabled", "kind", "legacy"),
    "task": (
        "status",
        "attempt",
        "priority",
        "held",
        "server",
        "priority_card",
        "product",
        "parent_id",
    ),
    "quality": ("task", "attempt", "version", "decision", "passed", "total"),
}
_SENSITIVE = re.compile(
    r"密码|密钥|令牌|口令|授权码|凭据|bearer\s|authorization|password|secret|token"
    r"|api[ _-]?key|[\w.+-]+@[\w.-]+|[a-zA-Z0-9_-]{32,}|://",
    re.IGNORECASE,
)


def _action():
    if request.method != "POST":
        return
    args = request.view_args or {}
    if request.endpoint == "command":
        return args["action"] if args["action"] in _LABELS else None
    if request.endpoint == "auth" and args["action"] == "setup":
        return "auth.setup"
    return {
        "replay": "lab.run", "media_file": "media.bind", "asset_upload": "asset.create",
    }.get(request.endpoint)


def _actor(con):
    from . import account

    user = account(con, current_app.config["DEMO"])
    if user:
        return {"actor_id": user["id"], "actor": user["username"]}
    return {"actor_id": None, "actor": "未登录"}


def _reason(data, action):
    header = request.headers.get("X-Change-Reason", "")
    note = data.get("note") if action == "quality.review" else None
    for source, text in (("user", unquote(header[:3000])), ("review", note)):
        if not isinstance(text, str):
            continue
        text = " ".join(text.split())
        if not text or not text.isprintable() or _SENSITIVE.search(text):
            continue
        if any(
            isinstance(value, str) and value and value in text
            for value in (data.get("password"), data.get("current"))
        ):
            continue
        return source, text[:200]
    summary = _LABELS[action]
    if action.endswith(".update"):
        fields = [label for key, label in _FIELDS.items() if key in data]
        if fields:
            summary += " · " + "、".join(fields)
    if action == "task.batch" and data.get("action") in ("cancel", "retry", "update"):
        summary = "批量" + _LABELS["task." + data["action"]]
    return "system", summary


def _identifier(value):
    if isinstance(value, str) and re.fullmatch(r"[\w.:+-]{1,160}", value):
        return value
    return ""


def _member(con, uid):
    if type(uid) is not int or not 0 < uid < 2**63:
        return {}
    row = con.execute(
        "SELECT id,username,role,active,permissions FROM accounts WHERE id=?", (uid,)
    ).fetchone()
    if not row:
        return {}
    member = access.identity(row)
    member["active"] = bool(member["active"])
    return member


def _snapshot(row, kind):
    return {k: row[k] for k in _SAFE[kind] if k in row}


def _rows(state, kind, ids):
    table = "evaluations" if kind == "quality" else kind + "s"
    return {r["id"]: r for r in state.get(table, []) if r["id"] in ids}


def policy_snapshot(state):
    from . import scheduler

    cfg = scheduler.config(state)
    return {
        "revision": state.get("schedule_revision", 0),
        "weights": cfg["weights"],
        "aging_seconds": cfg["aging_seconds"],
        "protection_seconds": cfg["protection_seconds"],
        "products": {p["id"]: p["name"] + " · " + p["tier"] for p in cfg["products"]},
    }


def begin(con, state):
    """Read preimages under the same write lock as the business operation."""
    if not has_request_context() or not getattr(g, "audit_action", None):
        return
    action = g.audit_action
    actor = _actor(con)
    g.audit_actor = actor
    if actor["actor_id"] is None and action != "auth.setup":
        return
    # Only /action has a parsed command here. Never parse a file or lab bundle.
    data = request.get_json(silent=True) if request.endpoint == "command" else {}
    source, reason = _reason(data, action)
    entry = dict(
        **actor,
        action=action,
        label=_LABELS[action],
        target="工作区",
        reason_source=source,
        reason=reason,
        before={},
        after={},
    )
    g.audit_entry = entry
    ident = data.get("id")
    kind, verb = action.split(".")
    if action == "scheduler.update":
        entry.update(target="工作区调度策略", before=policy_snapshot(state))
    elif kind == "member" and verb != "create":
        member = _member(con, ident)
        if member:
            entry["target"] = f"{member['username']} (#{ident})"
            if verb == "update":
                entry["before"] = member
    elif action == "account.update":
        entry["target"] = actor["actor"]
        current = con.execute(
            "SELECT email FROM accounts WHERE id=?", (actor["actor_id"],)
        ).fetchone()
        g.audit_profile_fields = []
        email = data.get("email")
        if isinstance(email, str) and current[0] != email.strip().lower():
            g.audit_profile_fields.append("邮箱")
        if data.get("password"):
            g.audit_profile_fields.append("登录密码")
    elif action == "quality.publish":
        key = data.get("key")
        if isinstance(key, str):
            entry["target"] = _identifier(key.strip()) or "评测标准"
            old = next(
                (
                    v
                    for v in reversed(state.get("standards", []))
                    if v["key"] == key.strip()
                ),
                None,
            )
            if old:
                entry["before"] = {"version": old["version"], "enabled": old["enabled"]}
    elif action == "task.batch":
        values = data.get("ids")
        ids = (
            {i for i in values[:500] if _identifier(i)}
            if isinstance(values, list)
            else set()
        )
        rows = _rows(state, kind, ids)
        entry["before"] = {i: _snapshot(r, kind) for i, r in rows.items()}
        entry["target"] = "、".join(rows) or "任务批次"
    elif kind in _SAFE and verb != "create":
        rows = _rows(state, kind, {_identifier(ident)})
        if rows:
            entry["target"] = ident
            entry["before"] = _snapshot(rows[ident], kind)
            # Compare submitted fields in memory. Never serialize their raw contents.
            if verb == "update" and kind in ("template", "server", "tool", "asset"):
                g.audit_original = {k: rows[ident].get(k) for k in _FIELDS if k in data}
    elif action == "media.bind":
        entry["target"] = _identifier(request.view_args["record_id"]) or "评测素材"
    elif kind in ("alert", "token"):
        entry["target"] = _identifier(ident) or "工作区"
    return entry


def _member_result(before, after):
    changes = []
    if before.get("role") != after["role"]:
        changes.append("角色 " + after["role"])
    if before.get("active") != after["active"]:
        changes.append("已启用" if after["active"] else "已停用")
    old, new = set(before.get("permissions", [])), set(after["permissions"])
    if new - old:
        changes.append("新增 " + "、".join(sorted(new - old)))
    if old - new:
        changes.append("移除 " + "、".join(sorted(old - new)))
    if before.get("custom") != after["custom"]:
        changes.append("自定义权限" if after["custom"] else "岗位预设")
    return " · ".join(changes) or "已保存，授权及状态未变化"


def finish(con, state, entry):
    """Save the success inside the transaction, so an audit failure rolls it back."""
    if entry is None:
        return
    action = entry["action"]
    kind, verb = action.split(".")
    result = entry["label"] + "成功"
    if action == "scheduler.update":
        entry["after"] = policy_snapshot(state)
        result = f"已更新至 v{entry['after']['revision']}，下次领取生效"
    elif action == "task.create" and "children" in request.get_json():
        group_id = state["tasks"][0]["parent_id"]
        entry["target"] = group_id
        entry["label"] = "创建主任务"
        entry["after"] = {
            t["id"]: _snapshot(t, "task")
            for t in state["tasks"]
            if t.get("parent_id") == group_id
        }
        result = f"已创建主任务和 {len(entry['after'])} 个子任务"
    elif action == "lab.run":
        # The first lab transaction only checks access, before reading the upload.
        if not con.total_changes:
            return
        head = json.loads(
            con.execute(
                "SELECT head FROM lab_runs ORDER BY rowid DESC LIMIT 1"
            ).fetchone()[0]
        )
        entry["target"] = head["id"]
        entry["after"] = {"source": head["source"], "verdict": head["verdict"]}
        result = "已生成报告 · " + head["verdict"]
    elif action in ("auth.setup", "member.create", "member.update"):
        uid = (
            entry["before"]["id"]
            if verb == "update"
            else con.execute("SELECT max(id) FROM accounts").fetchone()[0]
        )
        member = _member(con, uid)
        if action == "auth.setup":
            entry.update(actor_id=uid, actor=member["username"])
        entry["target"] = f"{member['username']} (#{uid})"
        entry["after"] = member
        result = _member_result(entry["before"], member)
    elif action == "quality.publish":
        spec = state["standards"][-1]
        entry["after"] = {"version": spec["version"], "enabled": spec["enabled"]}
        result = ("已发布" if spec["enabled"] else "已停用") + f" · v{spec['version']}"
    elif action == "task.batch":
        rows = _rows(state, kind, entry["before"])
        entry["after"] = {i: _snapshot(r, kind) for i, r in rows.items()}
        result = f"已处理 {len(rows)} 个任务"
    elif kind in _SAFE and verb != "delete":
        if verb == "create":
            row = state[kind + "s"][0]
            entry["target"] = row["id"]
        else:
            row = _rows(state, kind, {entry["target"]}).get(entry["target"], {})
        entry["after"] = _snapshot(row, kind)
        if verb == "update" and kind in ("template", "server", "tool", "asset"):
            changed = [
                _FIELDS[k] for k, old in g.audit_original.items() if row.get(k) != old
            ]
            result = "已更新" + "、".join(changed) if changed else "已保存，配置未变化"
        if kind == "quality":
            result = {"pass": "合格", "fail": "未达标", "review": "待复核"}[
                row["decision"]
            ]
    elif action == "account.update":
        result = (
            "已更新" + "、".join(g.audit_profile_fields)
            if g.audit_profile_fields
            else "已保存，资料未变化"
        )
    elif action == "media.bind":
        side = request.view_args["side"]
        entry["after"] = {"side": side}
        result = "已绑定原图" if side == "input" else "已绑定产出"
    return _insert(con, entry, 200, result)


def _insert(con, entry, code, result):
    row = dict(
        entry,
        at=int(time.time()),
        code=code,
        result=result,
        status="success" if code == 200 else "failed",
        before=store.encode(entry["before"]),
        after=store.encode(entry["after"]),
    )
    return con.execute(
        "INSERT INTO audit_log(at,actor_id,actor,action,label,target,reason,reason_source,"
        "status,code,result,before,after) VALUES (:at,:actor_id,:actor,:action,:label,"
        ":target,:reason,:reason_source,:status,:code,:result,:before,:after)",
        row,
    ).lastrowid


def committed(audit_id):
    if audit_id is not None:
        g.audit_saved = True


def _read(con):
    args = request.args
    limit = int(args.get("limit", "30")) if args.get("limit", "30").isdecimal() else 0
    offset = int(args.get("offset", "0")) if args.get("offset", "0").isdecimal() else -1
    if not 1 <= limit <= 100 or not 0 <= offset <= 10_000_000:
        raise ValueError("分页范围无效")
    filters, params = [], []
    for key, allowed in (("action", _LABELS), ("status", ("success", "failed"))):
        value = args.get(key)
        if value:
            if value not in allowed:
                raise ValueError("筛选条件无效")
            filters.append(key + "=?")
            params.append(value)
    term = args.get("q", "").strip()
    if term:
        if len(term) > 200:
            raise ValueError("搜索内容最多 200 字")
        filters.append(
            "instr(lower(actor||' '||action||' '||label||' '||target||' '||reason||' '||result),lower(?))>0"
        )
        params.append(term)
    where = " WHERE " + " AND ".join(filters) if filters else ""
    total = con.execute("SELECT count(*) FROM audit_log" + where, params).fetchone()[0]
    rows = con.execute(
        "SELECT * FROM audit_log" + where + " ORDER BY id DESC LIMIT ? OFFSET ?",
        [*params, limit, offset],
    )
    items = [
        dict(r) | {"before": json.loads(r["before"]), "after": json.loads(r["after"])}
        for r in rows
    ]
    return jsonify(
        ok=True,
        result={"items": items, "total": total, "more": offset + len(items) < total},
    )


def install(app):
    from . import account

    with app.app_context(), closing(store.connect()) as con:
        con.executescript(_SCHEMA)

    @app.before_request
    def audit_start():
        g.audit_action = _action()
        g.audit_saved = False
        g.audit_entry = None
        g.audit_actor = None

    @app.after_request
    def audit_failure(response):
        # Exceptions and validation failures have already rolled back at this point.
        action = g.audit_action
        code = response.status_code
        if action and not g.audit_saved and code >= 400:
            with closing(store.connect()) as con, con:
                entry = g.audit_entry or dict(
                    **(g.audit_actor or _actor(con)),
                    action=action,
                    label=_LABELS[action],
                    target="工作区",
                    reason_source="system",
                    reason=_LABELS[action],
                )
                # No preimage from a refused operation and no raw exception text.
                entry.update(before={}, after={})
                _insert(con, entry, code, _FAILURES.get(code, "操作失败"))
        return response

    @app.get("/api/audit")
    def audit_history():
        with closing(store.connect()) as con:
            con.execute("BEGIN")
            user = account(con, app.config["DEMO"])
            if not user:
                return jsonify(ok=False, error="请重新登录"), 401
            if user["role"] != "admin":
                raise access.AccessDenied("仅管理员可查看改动记录")
            return _read(con)
