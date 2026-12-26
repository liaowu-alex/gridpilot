"""Workspace assets and attempt-scoped delivery to the assigned worker."""

import json
import time
from contextlib import closing
from uuid import uuid4

from flask import jsonify, request
from werkzeug.exceptions import RequestEntityTooLarge

from . import media, ops, store

DEMO_ID = "asset-demo-valley"
KINDS = {"video": "视频模板", "portrait": "人像资产"}


def _url(ident):
    return f"/api/assets/{ident}/file"


def initialize_demo(state):
    """Only the original test fixture used this clip. Never infer links by key."""
    state["assets"] = []
    task = next((t for t in state["tasks"] if t.get("id") == "T-10446"), None)
    if not task or not (
        task.get("simulated") is True
        and not task.get("_virtual")
        and task.get("key") == "img2vid"
        and task.get("status") == "success"
        and task.get("attempt") == 1
        and "asset_ids" not in task
    ):
        return
    fixtures = [
        row for row in state.get("evaluations", [])
        if row.get("task") == task["id"]
        and row.get("attempt") == 1
        and row.get("key") == task["key"]
        and row.get("execution") == "success"
        and row.get("simulated") is True
        and "asset_ids" not in row
    ]
    # Pre-rename workspaces used the same fixed demo clip under an older title.
    if task.get("name") != "晨谷热气球 · 运镜短片" and not (
        task.get("name") == "深海来信运镜短片" and fixtures
    ):
        return
    info = media.demo_info("output")
    if not info:
        return
    state["assets"].append(dict(
        id=DEMO_ID, kind="video", name="晨谷热气球",
        description="仅供测试的本地渲染素材，非模型实测产出。",
        enabled=True, created=task["created"], mime=info["mime"],
        size=info["size"], url=_url(DEMO_ID),
    ))
    task["asset_ids"] = [DEMO_ID]
    for row in fixtures:
        row["asset_ids"] = [DEMO_ID]


def references(state, ids):
    if not isinstance(ids, list) or len(ids) > len(KINDS):
        raise ValueError("请提交资产编号列表，视频模板和人像资产各限一份")
    kinds = set()
    for ident in ids:
        row = ops._get(state.get("assets", []), ident, "资产")
        if not row["enabled"]:
            raise ValueError("关联资产已停用")
        if row["kind"] in kinds:
            raise ValueError("每种资产只能选择一份")
        kinds.add(row["kind"])
    return ids.copy()


def linked(state, record):
    """Resolve the immutable selection by role, never by order or filename."""
    ids = set(record.get("asset_ids", ()))
    return {
        a["kind"]: a for a in state.get("assets", ()) if a["id"] in ids
    }


def worker_result(state, task):
    """Build transient links. Never write them into task inputs or history."""
    result = task.copy()
    ids = result.pop("asset_ids", [])
    deliver = result.pop("asset_delivery", False)
    if not ids or task.get("simulated"):
        return result
    selected = linked(state, task)
    if not deliver or len(selected) != len(ids) or not all(a["enabled"] for a in selected.values()):
        raise ValueError("素材不可用，请重新确认任务输入")
    result["assets"] = {
        kind: {
            "id": a["id"], "mime": a["mime"], "size": a["size"],
            "url": f"/api/worker/assets/{task['id']}/{task['attempt']}/{kind}",
        }
        for kind, a in selected.items()
    }
    return result


def _stored_file(con, ident):
    info = con.execute(
        "SELECT mime, length(data) AS size FROM asset_files WHERE id=?", (ident,)
    ).fetchone()
    if not info:
        return jsonify(ok=False, error="未找到资产文件"), 404

    def read(start, end):
        return con.execute(
            "SELECT substr(data, ?, ?) FROM asset_files WHERE id=?",
            (start + 1, end - start, ident),
        ).fetchone()[0]

    return media.serve_range(info, read)


def snapshot(state, now):
    """Aggregate by executed attempt. Completed retries have distinct records."""
    assets = state.get("assets", [])
    if not assets:
        return []
    if now is None:
        now = int(time.time())
    zero = dict(calls=0, success=0, failed=0, cancelled=0, running=0)
    stats = {a["id"]: dict(all=zero.copy(), week=zero.copy()) for a in assets}

    def count(row, status, at):
        for ident in row.get("asset_ids", ()):
            if ident not in stats:
                continue
            for window, totals in stats[ident].items():
                if window == "all" or 0 <= now - at <= 7 * 86400:
                    totals["calls"] += 1
                    totals[status] += 1

    for row in state.get("evaluations", []):
        count(row, row["execution"], row["finished"])
    for task in state["tasks"]:
        if task["status"] == "running" and task.get("started"):
            count(task, "running", task["started"])
    return [row | {"stats": stats[row["id"]]} for row in assets]


def _details(data):
    return dict(
        name=ops._text(data.get("name"), "资产名称"),
        description=ops._text(data.get("description", ""), "资产说明", 2048, optional=True),
        enabled=ops._flag(data.get("enabled", True), "启用状态"),
    )


def update(state, data, actor, now):
    ops._fields(data, {"id", "name", "description", "enabled"})
    row = ops._get(state.get("assets", []), data.get("id"), "资产")
    if len(data) == 1:
        raise ValueError("请选择要修改的资产属性")
    row.update(_details(row | data))
    ops.log(state, actor, "编辑资产", row["id"], KINDS[row["kind"]], now)
    return row


def _upload():
    request.max_content_length = media.MAX_BYTES + 64 * 1024
    request.max_form_parts = 4
    form = request.form
    if (
        not set(form) <= {"kind", "name", "description"}
        or any(len(form.getlist(k)) != 1 for k in form)
        or set(request.files) != {"file"}
        or len(request.files.getlist("file")) != 1
    ):
        raise ValueError("每次请提交一份资产及其名称和类型")
    kind = form.get("kind")
    if kind not in KINDS:
        raise ValueError("请选择视频模板或人像资产")
    details = _details(form)
    _, mime, data = media.read_upload(request.files["file"])
    if (kind == "video") != mime.startswith("video/"):
        raise ValueError("视频模板仅支持 MP4、WebM，人像资产仅支持 JPEG、PNG、WebP")
    ident = "asset-" + uuid4().hex
    return dict(
        id=ident, kind=kind, mime=mime, size=len(data), url=_url(ident),
        created=int(time.time()), **details,
    ), data


def register(app, account):
    demo = app.config["DEMO"]
    with app.app_context(), closing(store.connect()) as con, con:
        con.execute(
            "CREATE TABLE IF NOT EXISTS asset_files("
            "id TEXT PRIMARY KEY, mime TEXT NOT NULL, data BLOB NOT NULL)"
        )

    @app.post("/api/assets")
    def asset_upload():
        with closing(store.connect()) as con:
            if not account(con, demo, "assets.write"):
                return jsonify(ok=False, error="请重新登录"), 401
        try:
            row, data = _upload()
        except RequestEntityTooLarge:
            return jsonify(ok=False, error="每次只可提交一份资产，最多 32 MiB"), 413
        with store.transaction() as (con, state):
            user = account(con, demo, "assets.write")
            if not user:
                return jsonify(ok=False, error="请重新登录"), 401
            con.execute("INSERT INTO asset_files VALUES(?,?,?)", (row["id"], row["mime"], data))
            state.setdefault("assets", []).insert(0, row)
            ops.log(state, user["username"], "新增资产", row["id"], KINDS[row["kind"]], row["created"])
            return jsonify(ok=True, result=row)

    @app.get("/api/assets/<ident>/file")
    def asset_file(ident):
        with closing(store.connect()) as con:
            con.execute("BEGIN")
            if not account(con, demo, "assets.read"):
                return jsonify(ok=False, error="请重新登录"), 401
            if demo and ident == DEMO_ID:
                state = json.loads(con.execute("SELECT data FROM workspace WHERE id=1").fetchone()[0])
                info = media.demo_info("output")
                if info and any(a["id"] == ident for a in state.get("assets", [])):
                    return media._serve(con, None, "output", info)
            return _stored_file(con, ident)

    @app.get("/api/worker/assets/<tid>/<int:attempt>/<kind>")
    def worker_asset_file(tid, attempt, kind):
        from . import digest, time as clock
        from .access import AccessDenied

        auth = request.headers.get("Authorization", "")
        denied = AccessDenied("当前节点没有本轮素材的读取权限")
        if demo or not auth.startswith("Bearer ") or kind not in KINDS:
            raise denied
        with closing(store.connect()) as con:
            # Credential, assignment, selection and bytes come from one snapshot.
            con.execute("BEGIN")
            server = con.execute(
                "SELECT server FROM workers WHERE digest=?", (digest(auth[7:]),)
            ).fetchone()
            if not server:
                raise denied
            state = json.loads(con.execute("SELECT data FROM workspace WHERE id=1").fetchone()[0])
            node = next((n for n in state["servers"] if n["id"] == server[0]), None)
            task = next((t for t in state["tasks"] if t["id"] == tid), None)
            if (
                not node or not node["enabled"] or not node["online"]
                or node.get("heartbeat") is None or int(clock.time()) - node["heartbeat"] >= 90
                or not task or task["status"] != "running" or task.get("simulated")
                or not task.get("asset_delivery") or task["attempt"] != attempt
                or task["server"] != server[0]
                or not any(cap["name"] == task["key"] for cap in node["capabilities"])
            ):
                raise denied
            selected = linked(state, task)
            if (
                kind not in selected or not selected[kind]["enabled"]
                or set(node.get("asset_inputs", {}).get(task["key"], ())) != selected.keys()
            ):
                raise denied
            return _stored_file(con, selected[kind]["id"])
