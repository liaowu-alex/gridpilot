"""Offline adapter for the old magic database's mongoexport JSON files.

No database client, probing, callbacks, account migration or implicit dispatch.
The caller decides where to commit the fully converted snapshot.
"""

import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app import ops, seed

_COLLECTIONS = ("comfyuiServers", "servers", "templates", "tasks", "jobs")
_TERMINAL = {
    "success": "success",
    "completed": "success",
    "failed": "failed",
    "error": "failed",
    "cancelled": "cancelled",
    "canceled": "cancelled",
}
_REFERENCES = (
    "_id",
    "task_id",
    "queue_id",
    "excute_id",
    "execute_id",
    "key",
    "task",
    "status",
    "progress",
    "retry",
    "template",
    "template_id",
    "server_host",
    "server_port",
    "create_time",
    "start_time",
    "update_time",
    "end_time",
)


def _time(value, fallback=None, *, milliseconds=False):
    if value is None or value == "":
        return fallback
    if isinstance(value, str) and not value.isdigit():
        instant = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if instant.tzinfo is None:  # old forms were in China Standard Time
            instant = instant.replace(tzinfo=timezone(timedelta(hours=8)))
        return int(instant.timestamp())
    number = int(value)
    return number // 1000 if milliseconds or number > 10**11 else number


def _decode(value):
    if isinstance(value, list):
        return [_decode(item) for item in value]
    if isinstance(value, dict):
        if len(value) == 1:
            tag, item = next(iter(value.items()))
            if tag == "$oid":
                return str(item)
            if tag == "$date":
                return _time(_decode(item), milliseconds=True)
            if tag in ("$numberLong", "$numberInt"):
                return int(item)
            if tag == "$numberDouble":
                return _decode(float(item))
        return {k: _decode(v) for k, v in value.items()}
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError("无效的数值")
    return value


def _records(documents, name):
    rows = documents.get(name, [])
    if not isinstance(rows, list):
        raise ValueError(f"{name} 必须是文档列表")
    seen = set()
    for index, raw in enumerate(rows, 1):
        try:
            row = _decode(raw)
            if not isinstance(row, dict) or not row:
                raise ValueError
            if "_id" in row:
                ident = str(row["_id"])
                if ident in seen:
                    raise ValueError
                seen.add(ident)
        except (ValueError, TypeError, OverflowError, RecursionError):
            raise ValueError(f"{name} 第 {index} 条记录无效或 _id 重复") from None
        yield row


def _payload(value):
    if value is None:
        return {}
    return ops._payload(value if isinstance(value, dict) else {"value": value})


def _remember(index, row, ident, fields):
    """Do not guess when multiple documents share a key or template number."""
    for field in fields:
        value = row.get(field)
        if value is not None and value != "":
            key = str(value)
            if index.setdefault(key, ident) != ident:
                index[key] = None


def _metadata(row):
    return {key: row[key] for key in _REFERENCES if key in row}


def _resources(state, documents, now):
    if documents.get("comfyuiServers") and documents.get("servers"):
        raise ValueError("请仅提供 comfyuiServers 或 servers 中的一份")
    servers, templates = {}, {}
    source = "comfyuiServers" if documents.get("comfyuiServers") else "servers"
    for i, row in enumerate(_records(documents, source), 1):
        created = _time(row.get("created_at"), now)
        data = {k: row[k] for k in ("region", "gpu", "slots", "vram") if k in row}
        data.update(
            name=row.get("name") or f"导入节点 {i}",
            host=row.get("host"),
            enabled=row.get("valid", True) in (True, 1, "true", "1"),
            capabilities=row.get("tasks") or [],
        )
        node = ops.apply(state, "server.create", data, "离线导入", created)
        node.update(id=f"s-import-{i}", legacy=_metadata(row))
        servers[node["host"]] = node["id"]

    names = set()
    for i, row in enumerate(_records(documents, "templates"), 1):
        created = _time(row.get("create_time"), now)
        key = row.get("task") or row.get("key")
        number = row.get("template", i)
        base = (row.get("name") or f"{key} · {number}").strip()
        name, count = base, 1
        while name.casefold() in names:
            count += 1
            name = f"{base} ({count})"
        names.add(name.casefold())
        data = dict(
            name=name,
            key=key,
            description=row.get("description") or "",
            input=_payload(row.get("input")),
            enabled=str(row.get("status", 0)) == "0",
        )
        item = ops.apply(state, "template.create", data, "离线导入", created)
        item.update(
            id=f"p-import-{i}",
            updated=_time(row.get("update_time"), created),
            legacy=_metadata(row),
        )
        _remember(templates, row, (item["id"], item["key"]), ("_id", "key", "template"))
    return servers, templates


def _group_tasks(documents):
    """One task per submission, preserving all execution references and orphans."""
    ids, executions, keys = {}, {}, {}
    groups = []
    for i, task in enumerate(_records(documents, "tasks")):
        groups.append((task, [], "tasks"))
        _remember(ids, task, i, ("_id", "task_id"))
        _remember(keys, task, i, ("key",))
        _remember(executions, task, i, ("excute_id", "execute_id"))
    for job in _records(documents, "jobs"):
        ref = str(job.get("task_id") or "")
        if ref:
            parent = ids.get(ref, keys.get(ref))
        else:
            parent = executions.get(
                str(job.get("_id")), executions.get(str(job.get("queue_id")))
            )
            if parent is None:
                parent = keys.get(str(job.get("key")))
        if parent is None:
            groups.append((job, [], "jobs"))
        else:
            groups[parent][1].append(job)
    return groups


def _latest(row):
    return max(
        _time(row.get(k), 0)
        for k in ("create_time", "start_time", "update_time", "end_time")
    )


def _task(index, row, jobs, source, servers, templates, now):
    jobs.sort(key=_latest)
    job = jobs[-1] if jobs else {}
    # A completed submission is authoritative. A newer execution can close an
    # otherwise stale pending task, but can never put it back into execution.
    status = _TERMINAL.get(str(row.get("status")).lower())
    if not status and _latest(job) >= _latest(row):
        status = _TERMINAL.get(str(job.get("status")).lower())
    status = status or "queued"
    held = status == "queued"
    created = _time(row.get("create_time"), _time(job.get("create_time"), now))
    started = _time(job.get("start_time") or row.get("start_time"))
    updated = max(created, _latest(row), _latest(job))
    finished = _time(row.get("end_time") or job.get("end_time"), updated)
    host = str(job.get("server_host") or row.get("server_host") or "").lower().strip()
    port = job.get("server_port") or row.get("server_port")
    if port and ":" not in host:
        host = f"{host}:{port}"
    ref = next(
        (
            row[k]
            for k in ("template_id", "template", "key")
            if row.get(k) not in ("", None)
        ),
        None,
    )
    template, template_key = templates.get(str(ref)) or (None, None)
    key = ops._text(
        row.get("task")
        or job.get("task")
        or template_key
        or row.get("key")
        or "legacy",
        "任务类型",
    )
    if key != template_key:
        template = None
    priority = min(4, max(1, int(row.get("priority") or 2)))
    progress = int(float(job.get("progress") or row.get("progress") or 0))
    if held:
        progress = 0
    elif status == "success":
        progress = 100
    message = (
        row.get("error_message")
        or job.get("error_message")
        or row.get("message")
        or job.get("message")
        or ""
    )
    legacy = dict(_metadata(row), source=source, jobs=[_metadata(j) for j in jobs])
    return dict(
        id=f"T-import-{index}",
        name=str(row.get("name") or key),
        key=key,
        template=template,
        server=servers.get(host),
        priority=priority,
        held=held,
        status=status,
        progress=min(100, max(0, progress)),
        created=created,
        updated=updated,
        started=None if held else started,
        finished=None if held else finished,
        attempt=max(1, int(row.get("retry") or 0) + 1, len(jobs)),
        input=_payload(row.get("input") or job.get("input")),
        output=_payload(row.get("output") or job.get("output")),
        message=str(message),
        owner=str(row.get("user") or "离线导入"),
        legacy=legacy,
    )


def convert(documents, now: int):
    """Build a detached snapshot. Caller must import into an empty live store."""
    if not isinstance(documents, dict):
        raise ValueError("需要以集合名为键的文档列表")
    state = seed.empty()
    try:
        servers, templates = _resources(state, documents, now)
        for i, (row, jobs, source) in enumerate(_group_tasks(documents), 1):
            state["tasks"].append(_task(i, row, jobs, source, servers, templates, now))
    except (TypeError, OverflowError, AttributeError, RecursionError):
        raise ValueError("请检查旧数据的字段类型及日期") from None
    if not any(state[k] for k in ("servers", "tasks", "templates")):
        raise ValueError("未找到可导入的节点、模板或任务")
    state["tasks"].sort(key=lambda task: task["created"], reverse=True)
    # Resource validation generated temporary create events. This is one transaction.
    state["events"].clear()
    summary = f"{len(servers)} 个节点、{len(state['templates'])} 个模板、{len(state['tasks'])} 个任务"
    ops.log(
        state, "系统", "离线导入", "workspace", summary + "，未完成任务已暂缓派发", now
    )
    return state


def import_folder(path, now: int):
    """Read only named export files, either JSON arrays or newline-delimited documents."""
    folder = Path(path)
    if not folder.is_dir():
        raise ValueError("导入目录不存在")
    documents = {}
    for name in _COLLECTIONS:
        for suffix in ("json", "jsonl", "ndjson"):
            file = folder / f"{name}.{suffix}"
            if not file.is_file():
                continue
            if file.is_symlink() or name in documents:
                raise ValueError(f"{name} 应仅提供一份普通文件")
            try:
                data = file.read_text(encoding="utf-8-sig").strip()
                try:
                    rows = json.loads(data) if data else []
                except json.JSONDecodeError:
                    rows = [
                        json.loads(line) for line in data.splitlines() if line.strip()
                    ]
                documents[name] = [rows] if isinstance(rows, dict) else rows
            except (OSError, ValueError, RecursionError):
                raise ValueError(
                    f"请检查 {file.name} 的 UTF-8 编码和 JSON 格式"
                ) from None
    return convert(documents, now)
