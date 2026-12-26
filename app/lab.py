"""Workspace-local replay of paired observations. Never invoke uploaded code."""

import hashlib
import json
import time
from uuid import uuid4

from flask import Response, jsonify, request

from . import access, ops, store

_SCHEMA = """
CREATE TABLE IF NOT EXISTS lab_versions (
 name TEXT NOT NULL, version TEXT NOT NULL, fingerprint TEXT NOT NULL,
 PRIMARY KEY(name,version)
);
CREATE TABLE IF NOT EXISTS lab_runs (
 id TEXT PRIMARY KEY, head TEXT NOT NULL, body TEXT NOT NULL
);
"""


def reset(con):
    con.execute("DELETE FROM lab_runs")
    con.execute("DELETE FROM lab_versions")


def _unique(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise ValueError("JSON 存在重复字段，请检查导入包")
        out[k] = v
    return out


def _payload():
    request.max_content_length = 4 * 1024 * 1024
    if not request.is_json:
        raise ValueError("需要 JSON 格式的对照包")
    try:
        data = json.loads(
            request.get_data().decode("utf-8-sig"), object_pairs_hook=_unique
        )
        store.encode(data).encode()
    except (UnicodeError, RecursionError, json.JSONDecodeError, OverflowError) as exc:
        raise ValueError("请检查 JSON 编码、括号或嵌套深度") from exc
    if not isinstance(data, dict):
        raise ValueError("需要一份包含测试集与两侧记录的 JSON 对象")
    return data


def evaluate(bundle=None, *, fee_only=False):
    from .regression import run

    prompts = None
    if bundle is None:
        from .scenarios import demo_bundle, demo_prompt_texts

        bundle = demo_bundle(fee_only=fee_only)
        prompts = demo_prompt_texts(fee_only=fee_only)
    if set(bundle) != {"dataset", "baseline", "candidate"}:
        raise ValueError("对照包应包含 dataset、baseline 和 candidate 三个字段")
    try:
        report = run(**bundle)
        canonical = json.dumps(
            bundle["dataset"],
            sort_keys=True,
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
        )
        fingerprint = hashlib.sha256(canonical.encode()).hexdigest()
    except (RecursionError, OverflowError, UnicodeError) as exc:
        raise ValueError("请检查内容长度、编码或嵌套深度") from exc
    return dict(report=report, bundle=bundle, prompts=prompts, dataset_hash=fingerprint)


def register(app, account, AccessDenied):
    demo = app.config["DEMO"]
    with app.app_context():
        con = store.connect()
        try:
            con.executescript(_SCHEMA)
        finally:
            con.close()

    @app.get("/api/lab")
    @app.get("/api/lab/<ref>")
    def history(ref=None):
        with store.transaction() as (con, _):
            if not account(con, demo, "lab.read"):
                return jsonify(ok=False, error="请重新登录"), 401
            if ref is None:
                offset = request.args.get("offset", 0, type=int)
                if not 0 <= offset <= 10000000:
                    raise ValueError("历史位置无效")
                rows = con.execute(
                    "SELECT head FROM lab_runs ORDER BY rowid DESC LIMIT 51 OFFSET ?",
                    (offset,),
                ).fetchall()
                return jsonify(
                    ok=True,
                    result=dict(
                        items=[json.loads(r[0]) for r in rows[:50]], more=len(rows) > 50
                    ),
                )
            if ref != "example":
                row = con.execute(
                    "SELECT head,body FROM lab_runs WHERE id=?", (ref,)
                ).fetchone()
                if not row:
                    raise ValueError("找不到这次运行，请刷新历史")
                result = json.loads(row[0]) | json.loads(row[1])
        if ref == "example":
            result = dict(id="example", source="preview", **evaluate())
        kind = request.args.get("download")
        if kind in ("bundle", "report"):
            raw = store.encode(result["bundle"] if kind == "bundle" else result)
            return Response(
                raw,
                mimetype="application/json",
                headers={
                    "Content-Disposition": f'attachment; filename="gridpilot-{kind}-{ref}.json"'
                },
            )
        return jsonify(ok=True, result=result)

    @app.post("/api/lab/run")
    def replay():
        with store.transaction() as (con, _):
            user = account(con, demo, "lab.run")
            if not user:
                return jsonify(ok=False, error="请重新登录"), 401
        data = _payload()
        fee_only = data.get("demo") is True and data == {
            "demo": True,
            "variant": "fee_only",
        }
        sample = fee_only or (set(data) == {"demo"} and data["demo"] is True)
        if not sample:
            access.require(user, "lab.import")
        body = evaluate(None if sample else data, fee_only=fee_only)
        encoded = store.encode(body)
        if len(encoded.encode()) > 16 * 1024 * 1024:
            raise ValueError("报告过大，请拆分测试集")
        dataset = body["bundle"]["dataset"]
        name, version = dataset["id"], dataset["version"]
        fingerprint = body["dataset_hash"]
        with store.transaction() as (con, state):
            current = account(con, demo, "lab.run" if sample else "lab.import")
            if not current or current["id"] != user["id"]:
                raise AccessDenied("身份已变化，请刷新后重试")
            key = (name, version)
            con.execute(
                "INSERT OR IGNORE INTO lab_versions VALUES(?,?,?)", key + (fingerprint,)
            )
            saved = con.execute(
                "SELECT fingerprint FROM lab_versions WHERE name=? AND version=?", key
            ).fetchone()
            if saved[0] != fingerprint:
                raise ValueError(
                    "这套评测集的同名版本已有不同内容，请同步更新数据集和两侧记录的版本号"
                )
            head = dict(
                id=uuid4().hex,
                actor=current["username"],
                at=int(time.time()),
                source="demo" if sample else "import",
                name=name,
                version=version,
                verdict=body["report"]["recommendation"],
            )
            con.execute(
                "INSERT INTO lab_runs VALUES(?,?,?)",
                (head["id"], store.encode(head), encoded),
            )
            ops.log(
                state,
                head["actor"],
                "运行回归测试",
                head["id"],
                f"{name} · {version} · {head['verdict']}",
                head["at"],
            )
        return jsonify(ok=True, result=head | body)
