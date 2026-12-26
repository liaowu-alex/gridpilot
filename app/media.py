"""Immutable, authenticated media for a single evaluation attempt."""

import binascii
import hmac
import re
import time
from contextlib import closing
from pathlib import Path

from flask import Response, current_app, jsonify, request, url_for
from werkzeug.exceptions import RequestEntityTooLarge

from . import ops, store

MAX_BYTES = 32 * 1024 * 1024
SIDES = ("input", "output")
SAMPLE_DIR = Path(__file__).resolve().parents[1] / "demo-media"
SAMPLES = {"input": "original.png", "output": "result.mp4"}
TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".mp4": "video/mp4",
    ".webm": "video/webm",
}
SCHEMA = """
CREATE TABLE IF NOT EXISTS media (
    evaluation TEXT NOT NULL, attempt INTEGER NOT NULL, side TEXT NOT NULL,
    mime TEXT NOT NULL, name TEXT NOT NULL, source TEXT NOT NULL, data BLOB NOT NULL,
    PRIMARY KEY (evaluation, attempt, side)
)
"""


def reset(con):
    con.execute("DELETE FROM media")


def _sample(record):
    return (
        current_app.config["DEMO"]
        and record.get("simulated") is True
        and record["task"] == "T-10446"
        and record["key"] == "img2vid"
        and record["attempt"] == 1
        and record["execution"] == "success"
    )


def demo_info(side):
    path = SAMPLE_DIR / SAMPLES[side]
    try:
        if not path.is_symlink() and path.is_file():
            size = path.stat().st_size
            if 0 < size <= MAX_BYTES:
                return {
                    "name": path.name,
                    "size": size,
                    "mime": TYPES[path.suffix],
                    "source": "demo",
                }
    except OSError:
        pass
    return None


def _metadata(con, record, side):
    if _sample(record):
        return demo_info(side)
    row = con.execute(
        "SELECT name, mime, source, length(data) AS size FROM media "
        "WHERE evaluation=? AND attempt=? AND side=?",
        (record["id"], record["attempt"], side),
    ).fetchone()
    return dict(row) if row else None


def _source_asset(state, record, kind):
    if not record.get("asset_delivery"):
        return None
    from .assets import linked

    return linked(state, record).get(kind)


def has_pair(con, s, record):
    original = _source_asset(s, record, "portrait") or _metadata(con, record, "input")
    result = _metadata(con, record, "output")
    return bool(
        original
        and original["mime"].startswith("image/")
        and result
        and (record["key"] != "img2vid" or result["mime"].startswith("video/"))
    )


def _public(record, side, info):
    if info:
        return dict(info, url=url_for("media_file", record_id=record["id"], side=side))


def _comparison(con, state, row, info):
    """Only pair unambiguous sibling runs. Filenames and claimed hashes are untrusted."""
    if (
        row["execution"] != "success"
        or not info["input"]
        or not info["output"]
        or not info["output"]["mime"].startswith("video/")
    ):
        return None
    tasks = {t["id"]: t for t in state["tasks"]}
    current = tasks.get(row["task"])
    if not current or not current.get("parent_id") or current["attempt"] != row["attempt"]:
        return None
    match = None
    for other in state["evaluations"]:
        sibling = tasks.get(other["task"])
        if (
            not sibling
            or sibling is current
            or sibling.get("parent_id") != current["parent_id"]
            or sibling["attempt"] != other["attempt"]
            or other["execution"] != "success"
            or other["key"] != row["key"]
            or other["version"] != row["version"]
        ):
            continue
        # Compare immutable bytes in SQLite; never serialize a second image into JSON.
        output = con.execute(
            """SELECT v.name, v.mime, v.source, length(v.data) AS size
               FROM media a JOIN media b ON a.side=b.side
               JOIN media v ON v.evaluation=b.evaluation AND v.attempt=b.attempt
               WHERE a.evaluation=? AND a.attempt=? AND a.side='input'
                 AND b.evaluation=? AND b.attempt=? AND a.mime=b.mime
                 AND a.mime LIKE 'image/%' AND v.side='output' AND v.mime LIKE 'video/%'
                 AND length(a.data)=length(b.data) AND a.data=b.data""",
            (row["id"], row["attempt"], other["id"], other["attempt"]),
        ).fetchone()
        if output:
            if match:
                return None
            match = dict(id=other["id"], output=_public(other, "output", output))
    return match


def _serve(con, record, side, info):
    def read(start, end):
        if info["source"] == "demo":
            try:
                with (SAMPLE_DIR / SAMPLES[side]).open("rb") as stream:
                    stream.seek(start)
                    data = stream.read(end - start)
            except OSError:
                return None
        else:
            data = con.execute(
                "SELECT substr(data, ?, ?) FROM media WHERE evaluation=? AND attempt=? AND side=?",
                (start + 1, end - start, record["id"], record["attempt"], side),
            ).fetchone()[0]
        return data

    return serve_range(info, read)


def serve_range(info, read):
    """Only read the bytes requested, even for a seek into a large SQLite BLOB."""
    size = info["size"]
    start, end = 0, size
    headers = {"Accept-Ranges": "bytes"}
    partial = "Range" in request.headers
    if partial:
        interval = request.range.range_for_length(size) if request.range else None
        if not interval:
            return Response(status=416, headers={"Content-Range": f"bytes */{size}"})
        start, end = interval
        headers["Content-Range"] = f"bytes {start}-{end - 1}/{size}"
    data = b"" if request.method == "HEAD" else read(start, end)
    if data is None:
        return jsonify(ok=False, error="未找到测试素材"), 404
    res = Response(data, 206 if partial else 200, headers, mimetype=info["mime"])
    res.content_length = end - start
    return res


def _png(data):
    if not data.startswith(b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR"):
        return False
    view = memoryview(data)
    offset, pixels = 8, False
    while offset + 12 <= len(data):
        length = int.from_bytes(data[offset : offset + 4], "big")
        kind = data[offset + 4 : offset + 8]
        end = offset + 8 + length
        if end + 4 > len(data) or binascii.crc32(
            view[offset + 4 : end]
        ) != int.from_bytes(data[end : end + 4], "big"):
            return False
        if kind == b"IDAT" and length:
            pixels = True
        if kind == b"IEND":
            return pixels and length == 0 and end + 4 == len(data)
        offset = end + 4
    return False


def _mp4(data):
    if data[4:8] != b"ftyp" or data[8:12] not in (
        b"isom",
        b"iso2",
        b"iso4",
        b"iso5",
        b"iso6",
        b"mp41",
        b"mp42",
        b"avc1",
        b"M4V ",
        b"dash",
    ):
        return False
    offset, video, frames = 0, False, False
    while offset + 8 <= len(data):
        size = int.from_bytes(data[offset : offset + 4], "big")
        kind = data[offset + 4 : offset + 8]
        header = 8
        if size == 1:
            size = int.from_bytes(data[offset + 8 : offset + 16], "big")
            header = 16
        elif size == 0:
            size = len(data) - offset
        if size < header or offset + size > len(data):
            return False
        if kind == b"moov":
            video = data.find(b"vide", offset + header, offset + size) != -1
        if kind == b"mdat" and size > header:
            frames = True
        offset += size
    return video and frames and offset == len(data)


def _matches(mime, data):
    """Check container signatures and structure. Playback still depends on the browser."""
    if mime == "image/png":
        return _png(data)
    if mime == "image/jpeg":
        return (
            data.startswith(b"\xff\xd8\xff")
            and data.endswith(b"\xff\xd9")
            and any(
                marker in data for marker in (b"\xff\xc0", b"\xff\xc1", b"\xff\xc2")
            )
            and b"\xff\xda" in data
        )
    if mime == "image/webp":
        return (
            data[:4] == b"RIFF"
            and data[8:12] == b"WEBP"
            and int.from_bytes(data[4:8], "little") == len(data) - 8
            and data[12:16] in (b"VP8 ", b"VP8L", b"VP8X")
            and len(data) >= 26
            and 0 < int.from_bytes(data[16:20], "little") <= len(data) - 20
        )
    if mime == "video/webm":
        return (
            data.startswith(b"\x1aE\xdf\xa3")
            and b"\x42\x82\x84webm" in data[:4096]
            and b"\x18\x53\x80\x67" in data
            and b"\x1f\x43\xb6\x75" in data
            and any(codec in data for codec in (b"V_VP8", b"V_VP9", b"V_AV1"))
        )
    return mime == "video/mp4" and _mp4(data)


def _upload(side, worker=False):
    if side not in SIDES:
        raise ValueError("请选择原图或产出")
    # Limit just these multipart requests. Never wait for a file inside a write transaction.
    request.max_content_length = MAX_BYTES + 64 * 1024
    request.max_form_parts = 4 if worker else 1
    fields = {"id", "task", "attempt"} if worker else set()
    if set(request.form) != fields or set(request.files) != {"file"}:
        raise ValueError("请按要求提交一份文件和本轮信息")
    return read_upload(request.files["file"], image_only=side == "input")


def read_upload(file, *, image_only=False):
    name = file.filename or ""
    if not 1 <= len(name) <= 255 or re.search(r"[/\\:\x00-\x1f\x7f]", name):
        raise ValueError("请提交不含路径的文件名")
    mime = TYPES.get(Path(name).suffix.lower())
    if not mime or file.mimetype != mime:
        raise ValueError(
            "请核对文件扩展名和内容类型，支持 PNG、JPEG、WebP、MP4 和 WebM"
        )
    if image_only and not mime.startswith("image/"):
        raise ValueError("原图仅支持 PNG、JPEG 和 WebP")
    data = file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise RequestEntityTooLarge()
    if not _matches(mime, data):
        raise ValueError("文件内容与声明格式不符或文件不完整，请核对源文件")
    return name, mime, data


def _save(con, state, record, side, upload, source, actor):
    name, mime, data = upload
    if record["execution"] != "success" or record.get("review"):
        raise ValueError("仅能为执行成功且尚未人工复核的记录添加素材")
    if side == "input" and _source_asset(state, record, "portrait"):
        raise ValueError("输入人像已从本轮资产读取，不允许替换")
    if _sample(record) or _metadata(con, record, side):
        raise ValueError("该轮素材已经绑定，请刷新后查看")
    if (
        side == "output"
        and record["key"] == "img2vid"
        and not mime.startswith("video/")
    ):
        raise ValueError("图生视频的产出需为 MP4 或 WebM 视频")
    con.execute(
        "INSERT INTO media(evaluation,attempt,side,name,mime,source,data) VALUES(?,?,?,?,?,?,?)",
        (record["id"], record["attempt"], side, name, mime, source, data),
    )
    label = "原图" if side == "input" else "产出"
    ops.log(
        state,
        actor,
        "绑定素材",
        record["task"],
        f"第 {record['attempt']} 次 · {label}",
        int(time.time()),
    )
    return jsonify(ok=True, result=_public(record, side, _metadata(con, record, side)))


def register(app, account, AccessDenied):
    demo = app.config["DEMO"]
    with app.app_context(), closing(store.connect()) as con, con:
        con.execute(SCHEMA)

    @app.get("/api/evaluations/<record_id>/media")
    def media_list(record_id):
        with store.transaction() as (con, state):
            user = account(con, demo, "quality.read")
            if not user:
                return jsonify(ok=False, error="请重新登录"), 401
            row = ops._get(state.get("evaluations", []), record_id, "评测记录")
            result = {
                side: _public(row, side, _metadata(con, row, side)) for side in SIDES
            }
            if row.get("asset_delivery"):
                # Reference the permission-checked original. Don't duplicate private
                # inputs in the less restrictive evaluation media store.
                if "assets.read" in user["permissions"]:
                    for kind, side in (("portrait", "input"), ("video", "template_video")):
                        asset = _source_asset(state, row, kind)
                        if asset:
                            result[side] = dict(
                                name=asset["name"], mime=asset["mime"], size=asset["size"],
                                source="asset", url=asset["url"],
                            )
                return jsonify(ok=True, result=result, comparison=None)
            return jsonify(ok=True, result=result, comparison=_comparison(con, state, row, result))

    @app.route("/api/evaluations/<record_id>/media/<side>", methods=["GET", "POST"])
    def media_file(record_id, side):
        if request.method == "POST":
            with closing(store.connect()) as con:
                if not account(con, demo, "quality.review"):
                    return jsonify(ok=False, error="请重新登录"), 401
            try:
                upload = _upload(side)
            except RequestEntityTooLarge:
                return jsonify(
                    ok=False, error="单份素材最多 32 MiB，每次只可提交一份"
                ), 413
            with store.transaction() as (con, state):
                user = account(con, demo, "quality.review")
                if not user:
                    return jsonify(ok=False, error="请重新登录"), 401
                row = ops._get(state.get("evaluations", []), record_id, "评测记录")
                return _save(con, state, row, side, upload, "upload", user["username"])

        with store.transaction() as (con, state):
            if not account(con, demo, "quality.read"):
                return jsonify(ok=False, error="请重新登录"), 401
            row = ops._get(state.get("evaluations", []), record_id, "评测记录")
            info = _metadata(con, row, side) if side in SIDES else None
            if not info:
                return jsonify(ok=False, error="此轮尚未绑定该素材"), 404
            return _serve(con, row, side, info)

    @app.post("/api/worker/media/<side>")
    def worker_media(side):
        from . import digest

        auth = request.headers.get("Authorization", "")
        if demo or not auth.startswith("Bearer "):
            raise AccessDenied("节点未授权")
        key = digest(auth[7:])
        with closing(store.connect()) as con:
            if not con.execute(
                "SELECT 1 FROM workers WHERE digest=?", (key,)
            ).fetchone():
                raise AccessDenied("节点未授权")
        try:
            upload = _upload(side, worker=True)
        except RequestEntityTooLarge:
            return jsonify(ok=False, error="单份素材最多 32 MiB，每次只可提交一份"), 413
        sid, tid, attempt = (request.form[k] for k in ("id", "task", "attempt"))
        with store.transaction() as (con, state):
            node = con.execute(
                "SELECT digest FROM workers WHERE server=?", (sid,)
            ).fetchone()
            if not node or not hmac.compare_digest(node[0], key):
                raise AccessDenied("节点未授权")
            task = ops._get(state["tasks"], tid, "任务")
            if task["server"] != sid:
                raise AccessDenied("该节点未领取此任务")
            if task["status"] != "success" or str(task["attempt"]) != attempt:
                raise ValueError("任务未成功或轮次已失效")
            row = next(
                (
                    r
                    for r in state.get("evaluations", [])
                    if r["task"] == tid and r["attempt"] == task["attempt"]
                ),
                None,
            )
            if not row or row["server"] != sid or row.get("simulated"):
                raise ValueError("未找到此节点对应的评测轮次")
            if side == "output":
                refs = row["output"].get("files")
                if not isinstance(refs, list) or not any(
                    isinstance(ref, str) and ref.split("/")[-1] == upload[0]
                    for ref in refs
                ):
                    raise ValueError("文件名与该轮上报的产出不符")
            return _save(con, state, row, side, upload, "worker", "节点 " + sid)
