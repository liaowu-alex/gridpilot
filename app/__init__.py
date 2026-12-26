"""Flask presentation and access layer for GridPilot."""

import hashlib
import hmac
import re
import secrets
import sqlite3
import time
from contextlib import closing
from datetime import timedelta
from pathlib import Path

from flask import Flask, jsonify, redirect, render_template, request, session
from werkzeug.security import check_password_hash, generate_password_hash

from . import access, monitor, store, tools
from .access import AccessDenied

ROOTS = {
    "/": "overview",
    "/index": "overview",
    "/admin/": "overview",
    "/admin": "overview",
    "/admin/servers": "servers",
    "/admin/jobs": "queue",
    "/admin/tasks": "tasks",
    "/admin/templates": "templates",
    "/admin/tools": "tools",
    "/admin/assets": "assets",
    "/admin/evaluations": "quality",
    "/admin/regression": "lab",
    "/admin/users": "users",
    "/admin/audit": "audit",
    "/profile": "account",
    "/auth/login": "overview",
}
NODES = {"worker.heartbeat", "worker.claim", "worker.report"}

# Keep 2.4's production and demo test stores, ports and cookie names in place.
DEFAULT_ENVIRONMENTS = {"live": "prod", "demo": "test"}
ENVIRONMENTS = {"dev": "开发环境", "test": "测试环境", "prod": "生产环境"}
WORKSPACES = {
    "live": {"dev": ("dev", 7312), "test": ("test", 7313), "prod": ("live", 7310)},
    "demo": {
        "dev": ("demo-dev", 7314),
        "test": ("demo", 7311),
        "prod": ("demo-prod", 7315),
    },
}


def account(con, demo, permission=None):
    # Both workspaces require a fresh password sign-in after the 2.3 upgrade.
    uid = session.get("user")
    if uid is None or session.get("password_login") is not True:
        return None
    row = con.execute(
        "SELECT * FROM accounts WHERE id=? AND active=1", (uid,)
    ).fetchone()
    if not row or session.get("version") != row["version"]:
        return None
    user = access.identity(row)
    if permission:
        access.require(user, permission)
    return user


def checked_user(data):
    user, email = data.get("username"), data.get("email")
    if not isinstance(user, str) or not re.fullmatch(r"[\w.\-]{2,40}", user.strip()):
        raise ValueError("用户名需为 2 至 40 位字母、汉字、数字、点、下划线或短横线")
    if (
        not isinstance(email, str)
        or len(email) > 120
        or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email.strip())
    ):
        raise ValueError("请输入有效的邮箱")
    return user.strip(), email.strip().lower()


def password_hash(password):
    if not isinstance(password, str) or not 10 <= len(password) <= 160:
        raise ValueError("密码长度需为 10 至 160 个字符")
    return generate_password_hash(password)


def add_user(con, data, role, now):
    permissions = access.assignment(role, data)
    username, email = checked_user(data)
    hashed = password_hash(data.get("password"))
    return con.execute(
        "INSERT INTO accounts(username,email,role,password_hash,created,permissions) "
        "VALUES(?,?,?,?,?,?)",
        (username, email, role, hashed, now, permissions),
    ).lastrowid


def change_member(con, state, action, data, user, now):
    from . import ops

    actor = user["username"]
    if action == "member.create":
        uid = add_user(con, data, data.get("role", "viewer"), now)
        ops.log(state, actor, "添加成员", data["username"], "已创建工作区成员", now)
        return uid
    uid = data.get("id")
    if type(uid) != int or not 0 < uid < 2**63:
        raise ValueError("无效的成员编号")
    if uid == user["id"]:
        raise ValueError("不能变更自己的管理权限，请在个人资料中修改密码")
    target = con.execute("SELECT * FROM accounts WHERE id=?", (uid,)).fetchone()
    if not target:
        raise ValueError("找不到成员")
    if action == "member.password":
        ops._fields(data, {"id", "password"})
        hashed = password_hash(data.get("password"))
        con.execute(
            "UPDATE accounts SET password_hash=?,version=version+1 WHERE id=?",
            (hashed, uid),
        )
        ops.log(state, actor, "重置成员密码", target["username"], "旧会话已失效", now)
        return uid
    ops._fields(data, {"id", "active", "role", "permissions"})
    active = data.get("active", bool(target["active"]))
    if type(active) != bool or set(data) == {"id"}:
        raise ValueError("请指定有效的角色、权限或状态")
    role = data.get("role", target["role"])
    grants = target["permissions"]
    if "permissions" in data or role != target["role"] or "active" not in data:
        grants = access.assignment(role, data)
    con.execute(
        "UPDATE accounts SET active=?,role=?,permissions=?,version=version+1 WHERE id=?",
        (active, role, grants, uid),
    )
    detail = role + (" · 自定义权限" if grants else " · 岗位预设")
    ops.log(
        state,
        actor,
        "更新成员",
        target["username"],
        detail + (" · 已启用" if active else " · 已停用"),
        now,
    )
    return uid


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def token():
    return session.setdefault("csrf", secrets.token_urlsafe(30))


def create_app(config=None):
    app = Flask(__name__)
    app.config.update(
        DEMO=False,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_NAME="gridpilot",
        PERMANENT_SESSION_LIFETIME=timedelta(hours=12),
        SESSION_REFRESH_EACH_REQUEST=False,
        MAX_CONTENT_LENGTH=512 * 1024,
    )
    app.config.update(config or {})
    demo = app.config["DEMO"]
    mode = "demo" if demo else "live"
    environment = app.config.setdefault("ENVIRONMENT", DEFAULT_ENVIRONMENTS[mode])
    if environment not in ENVIRONMENTS:
        raise ValueError("环境必须是 dev、test 或 prod")
    workspace, port = WORKSPACES[mode][environment]
    app.config["WORKSPACE_NAME"] = workspace
    environments = [
        {
            "id": key,
            "label": label,
            "port": app.config.get("PORT", port)
            if key == environment
            else WORKSPACES[mode][key][1],
        }
        for key, label in ENVIRONMENTS.items()
    ]
    app.config.setdefault(
        "DATABASE", str(Path(app.instance_path) / (workspace + ".sqlite3"))
    )
    # Cookies on the same hostname are sent to every port.
    app.config["SESSION_COOKIE_NAME"] += "_" + workspace.replace("-", "_")
    app.json.ensure_ascii = False
    with app.app_context():
        app.secret_key = store.bootstrap()
    from . import assets, audit, lab, media, ops, quality, seed

    media.register(app, account, AccessDenied)
    assets.register(app, account)
    lab.register(app, account, AccessDenied)
    audit.install(app)

    @app.after_request
    def headers(resp):
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Referrer-Policy"] = "same-origin"
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' blob:; media-src 'self' blob:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; style-src 'self' 'unsafe-inline'; form-action 'self'"
        )
        if request.endpoint in {"asset_file", "worker_asset_file"}:
            resp.headers["Cross-Origin-Resource-Policy"] = "same-origin"
        if request.endpoint != "static":
            resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.before_request
    def check_origin():
        if request.endpoint in {"asset_file", "worker_asset_file"} or (
            request.method == "POST" and not request.path.startswith("/api/worker/")
        ):
            origin = request.headers.get("Origin")
            if origin is not None and origin != request.host_url.rstrip("/"):
                raise AccessDenied("请求来源与当前工作区不一致，请在当前环境重新操作")
            if request.method != "POST":
                return
            csrf = session.get("csrf", "")
            if not csrf or not hmac.compare_digest(
                csrf.encode(), request.headers.get("X-CSRF-Token", "").encode()
            ):
                raise AccessDenied("页面已过期，请刷新后重试")

    @app.errorhandler(ValueError)
    def invalid(exc):
        return jsonify(ok=False, error=str(exc)), 400

    @app.errorhandler(AccessDenied)
    def denied(exc):
        return jsonify(ok=False, error=str(exc)), 403

    @app.errorhandler(sqlite3.IntegrityError)
    def duplicate(exc):
        return jsonify(ok=False, error="用户名或邮箱已被使用"), 409

    @app.errorhandler(413)
    def too_big(exc):
        limit = "4 MiB" if request.path == "/api/lab/run" else "512 KB"
        return jsonify(ok=False, error=f"请求过大，最多 {limit}"), 413

    def home():
        return render_template(
            "index.html",
            csrf=token(),
            page=ROOTS[request.path],
            demo=demo,
            environment=environment,
        )

    for path in ROOTS:
        app.add_url_rule(path, view_func=home)

    if demo:

        @app.get("/demo/<int:member_id>/", strict_slashes=False)
        def retired_preview(member_id):
            return redirect("/")

    def body():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            raise ValueError("请发送 JSON 对象")
        return data

    @app.get("/api/auth/status")
    def auth_status():
        # Focus checks must not issue cookies, advance the demo or sample metrics.
        with closing(store.connect()) as con:
            user = account(con, demo)
        if user is None:
            return jsonify(login=True)
        return jsonify({key: user[key] for key in ("id", "role", "permissions")})

    @app.get("/api/state")
    def state():
        now = int(time.time())
        with store.transaction() as (con, s):
            me = account(con, demo)
            if me is None:
                first = (
                    not demo
                    and con.execute("SELECT 1 FROM accounts LIMIT 1").fetchone() is None
                )
                return jsonify(
                    ok=True,
                    login=True,
                    setup=first,
                    demo=demo,
                    csrf=token(),
                )
            quality.initialize(s, demo, now)
            if demo:
                monitor.simulate(s, now)
            else:
                ops.expire(s, now)
            monitor.sample(s, now)
            users = (
                [
                    access.public(access.identity(r))
                    for r in con.execute(
                        "SELECT " + access.PUBLIC + " FROM accounts ORDER BY id"
                    )
                ]
                if me["role"] == "admin"
                else []
            )
            workers = (
                dict(con.execute("SELECT server,issued FROM workers"))
                if me["role"] == "admin"
                else {}
            )
            return jsonify(
                ok=True,
                now=now,
                csrf=token(),
                demo=demo,
                environment=environment,
                environments=environments,
                me=access.public(me),
                users=users,
                workers=workers,
                policy=access.POLICY if me["role"] == "admin" else None,
                **access.snapshot(s, me["permissions"], now),
            )

    @app.get("/api/tasks/<task_id>")
    def task_detail(task_id):
        from . import task_groups

        with store.transaction() as (con, s):
            user = account(con, demo, "tasks.read")
            if not user:
                return jsonify(ok=False, error="请重新登录"), 401
            for task in s["tasks"]:
                if task["id"] == task_id:
                    return jsonify(
                        ok=True,
                        result=access.project(task, "task", user["permissions"]),
                    )
            if task_id.startswith("G-"):
                for group in task_groups.summaries(s):
                    if group["id"] == task_id:
                        return jsonify(ok=True, result=group)
            return jsonify(ok=False, error="找不到任务或任务组"), 404

    @app.get("/api/evaluations/<record_id>")
    def evaluation(record_id):
        with store.transaction() as (con, s):
            user = account(con, demo, "quality.read")
            if not user:
                return jsonify(ok=False, error="请重新登录"), 401
            row = ops._get(s.get("evaluations", []), record_id, "评测记录")
            return jsonify(
                ok=True, result=access.project(row, "quality", user["permissions"])
            )

    @app.post("/api/auth/<action>")
    def auth(action):
        data = body()
        if action == "logout":
            session.clear()
            return jsonify(ok=True, csrf=token())
        if action == "demo" or (demo and action == "setup"):
            raise AccessDenied("请使用账号和密码登录")
        now = int(time.time())
        with store.transaction() as (con, s):
            if action == "setup":
                if con.execute("SELECT 1 FROM accounts LIMIT 1").fetchone():
                    raise AccessDenied("已完成初始化，请登录")
                uid = add_user(con, data, "admin", now)
                user = con.execute(
                    "SELECT * FROM accounts WHERE id=?", (uid,)
                ).fetchone()
                ops.log(
                    s, user["username"], "初始化工作区", str(uid), "已创建管理员", now
                )
            elif action == "login":
                name = data.get("username") or data.get("email")
                password = data.get("password")
                if (
                    not isinstance(name, str)
                    or not isinstance(password, str)
                    or not 1 <= len(name.strip()) <= 120
                    or len(password) > 160
                ):
                    raise ValueError("请输入用户名或邮箱和密码")
                name = name.strip()
                user = con.execute(
                    "SELECT * FROM accounts WHERE (username=? OR email=?) AND active=1",
                    (name, name.lower()),
                ).fetchone()
                # Both account aliases share the same login retry window.
                ident = f"id:{user['id']}" if user else "name:" + name.casefold()
                bucket = digest(f"{request.remote_addr}\0{ident}")
                con.execute("DELETE FROM login_failures WHERE last<=?", (now - 60,))
                failures = con.execute(
                    "SELECT count,last FROM login_failures WHERE bucket=?", (bucket,)
                ).fetchone()
                if failures and failures["count"] >= 5:
                    wait = str(failures["last"] + 60 - now)
                    return (
                        jsonify(ok=False, error=f"登录尝试过多，请在 {wait} 秒后重试"),
                        429,
                        {"Retry-After": wait},
                    )
                if (
                    not user
                    or not user["password_hash"]
                    or not check_password_hash(user["password_hash"], password)
                ):
                    # Return normally so the failed attempt survives the transaction.
                    con.execute(
                        "INSERT INTO login_failures VALUES(?,1,?) ON CONFLICT(bucket) "
                        "DO UPDATE SET count=count+1,last=excluded.last",
                        (bucket, now),
                    )
                    return jsonify(ok=False, error="账号或密码无效，或账号已停用"), 403
                con.execute("DELETE FROM login_failures WHERE bucket=?", (bucket,))
            else:
                raise ValueError("未知操作")
            session.clear()
            session.update(
                user=user["id"], version=user["version"], password_login=True
            )
            con.execute(
                "UPDATE accounts SET last_login=? WHERE id=?", (now, user["id"])
            )
            return jsonify(ok=True, csrf=token())

    @app.post("/api/worker/<kind>")
    def worker(kind):
        action = "worker." + kind
        if demo or action not in NODES:
            raise AccessDenied("此工作区不接受节点连接")
        data = body()
        sid = data.get("id")
        raw = request.headers.get("Authorization", "")
        if not isinstance(sid, str) or not raw.startswith("Bearer "):
            raise AccessDenied("节点未授权")
        now = int(time.time())
        with store.transaction() as (con, s):
            row = con.execute(
                "SELECT digest FROM workers WHERE server=?", (sid,)
            ).fetchone()
            if not row or not hmac.compare_digest(row[0], digest(raw[7:])):
                raise AccessDenied("节点未授权")
            quality.initialize(s, demo, now)
            ops.expire(s, now)
            result = ops.apply(s, action, data, "节点 " + sid, now)
            monitor.sample(s, now)
            return jsonify(ok=True, result=result)

    @app.post("/api/action/<action>")
    def command(action):
        data = body()
        now = int(time.time())
        with store.transaction() as (con, s):
            user = account(con, demo)
            if user is None:
                return jsonify(ok=False, error="请重新登录"), 401
            actor = user["username"]
            quality.initialize(s, demo, now)
            if not demo:
                ops.expire(s, now)
            if action == "account.update":
                ops._fields(data, {"current", "email", "password"})
                old = data.get("current")
                if not isinstance(old, str) or not check_password_hash(
                    user["password_hash"], old
                ):
                    raise ValueError("当前密码不正确")
                _, email = checked_user({"username": actor, "email": data.get("email")})
                pw = (
                    password_hash(data["password"])
                    if data.get("password")
                    else user["password_hash"]
                )
                con.execute(
                    "UPDATE accounts SET email=?,password_hash=?,version=version+1 WHERE id=?",
                    (email, pw, user["id"]),
                )
                ops.log(s, actor, "更新个人资料", actor, "账号设置已更新", now)
                session["version"] += 1
                return jsonify(ok=True)
            access.authorize(user, action, data, s)
            if action == "asset.update":
                return jsonify(ok=True, result=assets.update(s, data, actor, now))
            if action == "scheduler.update":
                from . import dispatch

                return jsonify(ok=True, result=dispatch.update(s, data, actor, now))
            if action == "quality.review" and data.get("passed") is True:
                record = ops._get(s["evaluations"], data.get("id"), "评测记录")
                if record.get("asset_delivery"):
                    access.require(user, "assets.read")
                if record["key"] == "img2vid" and not media.has_pair(con, s, record):
                    raise ValueError("请先关联本轮输入原图和输出视频，核对后再判为合格")
            if action.startswith("quality."):
                result = quality.action(s, action.split(".", 1)[1], data, actor, now)
                if action in ("quality.review", "quality.backfill"):
                    result = access.project(result, "quality", user["permissions"])
                return jsonify(ok=True, result=result)
            if action == "demo.reset" and demo:
                media.reset(con)
                con.execute("DELETE FROM asset_files")
                lab.reset(con)
                s.clear()
                s.update(seed.demo(now))
                quality.initialize(s, True, now)
                s["_demo_tick"] = now
                return jsonify(ok=True)
            if action == "alert.ack":
                alert = data.get("id")
                ack = s.setdefault("acks", {})
                ack[alert] = {"actor": actor, "at": now}
                if len(ack) > 1000:
                    del ack[next(iter(ack))]
                ops.log(s, actor, "确认告警", alert, "已确认，等待异常解除", now)
                return jsonify(ok=True)
            if action in ("member.create", "member.update", "member.password"):
                uid = change_member(con, s, action, data, user, now)
                return jsonify(ok=True, result={"id": uid})
            if action in ("token.issue", "token.revoke"):
                if demo:
                    raise AccessDenied("测试模式不签发真实凭据")
                sid = data.get("id")
                if not any(n["id"] == sid for n in s["servers"]):
                    raise ValueError("找不到节点")
                con.execute("DELETE FROM workers WHERE server=?", (sid,))
                revoke = action == "token.revoke"
                key = None if revoke else secrets.token_urlsafe(32)
                if key:
                    con.execute(
                        "INSERT INTO workers VALUES(?,?,?)", (sid, digest(key), now)
                    )
                ops.log(
                    s,
                    actor,
                    "撤销节点令牌" if revoke else "签发节点令牌",
                    sid,
                    "旧令牌失效",
                    now,
                )
                return jsonify(ok=True, result={"token": key})
            if not action.startswith(("server.", "template.", "task.", "tool.")):
                raise ValueError("不支持的操作")
            tools.check_visibility(s, user["permissions"], action, data)
            result = ops.apply(s, action, data, actor, now)
            if action == "server.delete":
                con.execute("DELETE FROM workers WHERE server=?", (data["id"],))
            if demo:
                if action == "server.create" or (
                    action == "server.update"
                    and result.get("heartbeat") is None
                    and "host" in data
                ):
                    server = next(n for n in s["servers"] if n["id"] == result["id"])
                    server.update(
                        simulated=True,
                        online=True,
                        heartbeat=now,
                        usage=0,
                        cpu=2,
                        memory=6,
                    )
                if action.startswith("task."):
                    ids = set(
                        result.get("ids") or result.get("child_ids") or [result["id"]]
                    )
                    for t in s["tasks"]:
                        if t["id"] in ids and t["status"] == "queued":
                            t.update(_virtual=True, simulated=True)
            if action != "task.batch":
                result = access.project(
                    result, action.partition(".")[0], user["permissions"]
                )
            return jsonify(ok=True, result=result)

    return app
