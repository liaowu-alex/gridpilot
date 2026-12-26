"""Optional serial GridPilot worker for one operator-controlled local ComfyUI."""

import argparse
import binascii
import http.client
import json
import os
import re
import secrets
import stat
import struct
import subprocess
import sys
import time
from contextlib import ExitStack
from copy import deepcopy
from pathlib import Path
from typing import NamedTuple
from urllib.parse import urlsplit

POLL = 2
HEARTBEAT = 15
MAX_BODY = 8 * 1024 * 1024
MAX_MEDIA = 32 * 1024 * 1024
MEDIA_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".mp4": "video/mp4",
    ".webm": "video/webm",
}
ASSET_LOADERS = {
    "video": {
        ("LoadVideo", "file"),
        ("LoadVideo", "video"),
        ("VHS_LoadVideo", "video"),
    },
    "portrait": {("LoadImage", "image")},
}
ASSET_EXTENSIONS = {
    "video": {"video/mp4": ".mp4", "video/webm": ".webm"},
    "portrait": {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp"},
}
TEXT_FIELDS = {"text", "text_g", "text_l", "prompt", "positive", "negative"}
NUMBER_FIELDS = {
    "seed": (0, 2**64 - 1),
    "noise_seed": (0, 2**64 - 1),
    "width": (64, 4096),
    "height": (64, 4096),
    "steps": (1, 150),
    "cfg": (0, 50),
    "denoise": (0, 1),
}


class RemoteError(Exception):
    def __init__(self, service, status=0):
        self.service = service
        self.status = status
        suffix = f"HTTP {status}" if status else "连接失败或返回格式无效"
        super().__init__(f"{service} {suffix}")


class Endpoint:
    """Explicit origins only. No proxies, redirects or automatic POST retries."""

    def __init__(self, url, token=None):
        parsed = urlsplit(url)
        host = parsed.hostname
        local = host in ("127.0.0.1", "::1", "localhost")
        if (
            not host
            or parsed.username is not None
            or parsed.query
            or parsed.fragment
            or parsed.path not in ("", "/")
            or parsed.scheme not in ("https", "http")
            or (not local and (token is None or parsed.scheme != "https"))
            or parsed.port == 0
        ):
            raise ValueError(
                "ComfyUI 仅允许本机回环地址，远程管理台需使用 HTTPS，地址仅含协议、主机和端口"
            )
        self.host = "127.0.0.1" if host == "localhost" else host
        self.port = parsed.port
        self.client = (
            http.client.HTTPSConnection
            if parsed.scheme == "https"
            else http.client.HTTPConnection
        )
        self.service = "GridPilot" if token is not None else "ComfyUI"
        self.headers = {
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
        if token is not None:
            if not re.fullmatch(r"[!-~]{1,512}", token):
                raise ValueError("请检查 GCBD_WORKER_TOKEN")
            self.headers["Authorization"] = "Bearer " + token

    def __call__(self, path, data=None):
        body = None if data is None else json.dumps(data, allow_nan=False).encode()
        return self._request(path, body, self.headers)

    def download_asset(self, task, kind):
        """Fetch one role with this node's credentials from the current lease only."""
        if self.service != "GridPilot" or kind not in ASSET_EXTENSIONS:
            raise ValueError("素材接收端或类别无效")
        tid, attempt = task.get("id"), task.get("attempt")
        assets = task.get("assets")
        item = assets.get(kind) if isinstance(assets, dict) else None
        if (
            not isinstance(tid, str)
            or not re.fullmatch(r"T-[0-9]{1,20}", tid)
            or type(attempt) is not int
            or not 1 <= attempt <= 2**31 - 1
            or not isinstance(item, dict)
        ):
            raise ValueError("任务或素材清单无效")
        path = f"/api/worker/assets/{tid}/{attempt}/{kind}"
        size, mime, ident = item.get("size"), item.get("mime"), item.get("id")
        if (
            item.get("url") != path
            or not isinstance(ident, str)
            or not ident
            or type(size) is not int
            or not 0 < size <= MAX_MEDIA
            or not isinstance(mime, str)
            or mime not in ASSET_EXTENSIONS[kind]
        ):
            raise ValueError("素材地址、类型或大小无效")
        conn = self.client(self.host, self.port, timeout=20)
        try:
            headers = {"Authorization": self.headers["Authorization"], "Accept": mime}
            conn.request("GET", path, None, headers)
            res = conn.getresponse()
            if res.status != 200:
                raise RemoteError(self.service, res.status)
            actual = res.getheader("Content-Type", "").split(";")[0].strip().lower()
            if actual != mime or res.getheader("Content-Length") not in (
                None,
                str(size),
            ):
                raise RemoteError(self.service)
            data = res.read(size + 1)
            if len(data) == size and media_header_matches(mime, data[:33]):
                return mime, data
        except (OSError, http.client.HTTPException, ValueError):
            pass
        finally:
            conn.close()
        raise RemoteError(self.service)

    def upload(self, node, task, side, media):
        """Send one locally selected file only to the configured control plane."""
        if self.service != "GridPilot" or side not in ("input", "output"):
            raise ValueError("素材接收端无效")
        name, mime, data = media
        boundary = secrets.token_hex(24)
        fields = {"id": node, "task": task["id"], "attempt": task["attempt"]}
        parts = [
            f'--{boundary}\r\nContent-Disposition: form-data; name="{field}"\r\n\r\n{value}\r\n'.encode()
            for field, value in fields.items()
        ]
        parts.extend(
            (
                (
                    f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n'
                    f"Content-Type: {mime}\r\n\r\n"
                ).encode(),
                data,
                f"\r\n--{boundary}--\r\n".encode(),
            )
        )
        headers = self.headers | {
            "Content-Type": "multipart/form-data; boundary=" + boundary
        }
        reply = self._request("/api/worker/media/" + side, b"".join(parts), headers)
        if reply.get("ok") is not True:
            raise RemoteError(self.service)

    def _request(self, path, body, headers):
        conn = self.client(self.host, self.port, timeout=10)
        try:
            conn.request("GET" if body is None else "POST", path, body, headers)
            res = conn.getresponse()
            if not 200 <= res.status < 300:
                raise RemoteError(self.service, res.status)
            raw = res.read(MAX_BODY + 1)
            if len(raw) <= MAX_BODY:
                value = json.loads(raw)
                if isinstance(value, dict):
                    return value
        except (OSError, http.client.HTTPException, ValueError, RecursionError):
            pass
        finally:
            conn.close()
        # Never send raw remote errors, headers or workflows back through the queue.
        raise RemoteError(self.service)


def read_object(path):
    if path.stat().st_size > MAX_BODY:
        raise ValueError("JSON 文件不能超过 8 MiB")
    obj = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(obj, dict) or not obj:
        raise ValueError("配置和工作流必须是非空 JSON 对象")
    json.dumps(obj, allow_nan=False)
    return obj


def valid_input(field, value):
    if field in TEXT_FIELDS:
        return type(value) is str and len(value) <= 8192 and "\0" not in value
    if field not in NUMBER_FIELDS or type(value) not in (int, float):
        return False
    if type(value) is float and field not in ("cfg", "denoise"):
        return False
    low, high = NUMBER_FIELDS[field]
    return low <= value <= high


class Workflow(NamedTuple):
    graph: dict
    bindings: dict
    required: set
    asset_bindings: dict | None = None


def load_workflows(config):
    """Only local configuration chooses nodes and fields, including media loaders."""
    settings = read_object(config)
    specs = settings.get("workflows")
    if (
        not isinstance(specs, dict)
        or not specs
        or len(specs) > 256
        or set(settings) - {"workflows", "comfy_url"}
    ):
        raise ValueError("配置需要非空 workflows 对象，最多 256 项")
    url = settings.get("comfy_url", "http://127.0.0.1:8188")
    if not isinstance(url, str):
        raise ValueError("comfy_url 需要字符串")
    comfy = Endpoint(url)
    base = config.resolve().parent
    workflows = {}
    for key, spec in specs.items():
        if (
            not 1 <= len(key) <= 128
            or key != key.strip()
            or not key.isprintable()
            or not isinstance(spec, dict)
            or not isinstance(spec.get("file"), str)
            or set(spec) - {"file", "bindings", "required", "asset_bindings"}
        ):
            raise ValueError(
                "检查工作流名称、file、bindings、required 和 asset_bindings"
            )
        source = (base / spec["file"]).resolve()
        if not source.is_relative_to(base) or source.suffix.lower() != ".json":
            raise ValueError(f"{key} 工作流必须位于配置目录下并使用 .json 后缀")
        graph = read_object(source)
        if not all(
            isinstance(n, dict)
            and isinstance(n.get("class_type"), str)
            and isinstance(n.get("inputs"), dict)
            for n in graph.values()
        ):
            raise ValueError(f"{key} 需要 ComfyUI API 格式工作流")
        bindings, required = spec.get("bindings", {}), spec.get("required", [])
        if (
            not isinstance(bindings, dict)
            or not isinstance(required, list)
            or not all(isinstance(k, str) and k in bindings for k in required)
        ):
            raise ValueError(f"{key} 参数配置无效")
        targets = set()
        for name, target in bindings.items():
            if (
                not name
                or not isinstance(target, list)
                or len(target) != 2
                or not all(isinstance(k, str) for k in target)
                or tuple(target) in targets
            ):
                raise ValueError(f"{key} 参数映射必须为不重复的 [节点编号, 输入字段]")
            node, field = target
            if not valid_input(field, graph.get(node, {}).get("inputs", {}).get(field)):
                raise ValueError(f"{key} 的 {name} 必须映射到允许的标量输入")
            targets.add(tuple(target))
        assets = spec.get("asset_bindings", {})
        if not isinstance(assets, dict) or assets.keys() - ASSET_LOADERS.keys():
            raise ValueError(f"{key} 素材只允许 video 和 portrait 两类")
        for kind, target in assets.items():
            if (
                not isinstance(target, list)
                or len(target) != 2
                or not all(isinstance(part, str) and part for part in target)
                or tuple(target) in targets
            ):
                raise ValueError(f"{key} 素材映射需要 [节点编号, 输入字段]")
            node, field = target
            loader = graph.get(node, {})
            supported = (loader.get("class_type"), field) in ASSET_LOADERS[kind]
            if not supported or not isinstance(
                loader.get("inputs", {}).get(field), str
            ):
                raise ValueError(f"{key} 的 {kind} 必须映射到对应的本机文件加载节点")
            targets.add(tuple(target))
        workflows[key] = Workflow(graph, bindings, set(required), assets)
    return comfy, workflows


def build_prompt(workflows, key, inputs):
    if not isinstance(key, str) or key not in workflows:
        raise ValueError("此节点未配置该工作流，请核对任务类型")
    graph, bindings, required = workflows[key][:3]
    if (
        not isinstance(inputs, dict)
        or not required.issubset(inputs)
        or inputs.keys() - bindings.keys()
    ):
        raise ValueError("任务参数缺失或未在工作流中声明")
    prompt = deepcopy(graph)
    for name, value in inputs.items():
        node, field = bindings[name]
        if not valid_input(field, value):
            raise ValueError(f"工作流参数 {name} 类型或范围无效")
        prompt[node]["inputs"][field] = value
    return prompt


def safe_output_parts(parts):
    return sum(map(len, parts)) <= 512 and all(
        p and p not in (".", "..") and not re.search(r"[/:\\\x00-\x1f]", p)
        for p in parts
    )


def files(outputs):
    """Return file references, never file bytes or local absolute paths."""
    if not isinstance(outputs, dict):
        raise RemoteError("ComfyUI")
    result = []
    for node in outputs.values():
        if not isinstance(node, dict):
            continue
        for kind in ("images", "gifs", "audio", "video"):
            group = node.get(kind)
            if not isinstance(group, list):
                continue
            for item in group:
                if not isinstance(item, dict) or item.get("type") != "output":
                    continue
                name, folder = item.get("filename"), item.get("subfolder", "")
                if not isinstance(name, str) or not isinstance(folder, str):
                    continue
                parts = (folder.split("/") if folder else []) + [name]
                if not safe_output_parts(parts):
                    continue
                result.append("/".join(parts))
                if len(result) == 32:
                    return result
    return result


def png_dimensions(header):
    """Check only the signature and complete IHDR. Never decode the image."""
    if len(header) != 33 or header[:16] != b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR":
        return {}
    if binascii.crc32(header[12:29]) != int.from_bytes(header[29:], "big"):
        return {}
    width, height, depth, color, compression, filters, interlace = struct.unpack(
        ">IIBBBBB", header[16:29]
    )
    depths = {0: (1, 2, 4, 8, 16), 2: (8, 16), 3: (1, 2, 4, 8), 4: (8, 16), 6: (8, 16)}
    if (
        not 0 < width < 2**31
        or not 0 < height < 2**31
        or depth not in depths.get(color, ())
        or compression
        or filters
        or interlace > 1
    ):
        return {}
    return {"width": width, "height": height}


def open_dirs(stack, parts, parent=None):
    """Resolve each component relative to a pinned directory without following links."""
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_NONBLOCK
    for name in parts:
        parent = os.open(name, flags, dir_fd=parent)
        stack.callback(os.close, parent)
    return parent


def inspect_output(root_fd, entry):
    parts = entry["file"].split("/")
    if len(parts) > 16 or not safe_output_parts(parts):
        return
    with ExitStack() as stack:
        folder = open_dirs(stack, parts[:-1], root_fd)
        name = parts[-1]
        before = os.stat(name, dir_fd=folder, follow_symlinks=False)
        if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
            return
        if name.lower().endswith(".png") and before.st_size >= 33:
            flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
            fd = os.open(name, flags, dir_fd=folder)
            stack.callback(os.close, fd)
            current = os.fstat(fd)
            if (
                not os.path.samestat(before, current)
                or not stat.S_ISREG(current.st_mode)
                or current.st_nlink != 1
                or current.st_size != before.st_size
            ):
                return
            entry.update(png_dimensions(os.read(fd, 33)))
        entry["bytes"] = before.st_size


def supported_directory(root):
    return (
        root.anchor == "/"
        and len(root.parts) >= 2
        and ".." not in root.parts
        and hasattr(os, "O_NOFOLLOW")
        and hasattr(os, "O_DIRECTORY")
        and hasattr(os, "O_NONBLOCK")
    )


def input_folder(stack, directory):
    root = Path(directory or "")
    if not supported_directory(root):
        raise ValueError("素材工作流需要设置本机 GCBD_INPUT_DIR 绝对路径")
    folder = open_dirs(stack, root.parts)
    if not os.access(".", os.W_OK | os.X_OK, dir_fd=folder):
        raise ValueError("请检查 GCBD_INPUT_DIR 的写入权限")
    return folder


def remove_staged(folder, name):
    try:
        os.unlink(name, dir_fd=folder)
    except FileNotFoundError:
        pass


def media_header_matches(mime, header):
    """Avoid sending unrelated content just because its name has a media extension."""
    if mime == "image/png":
        return bool(png_dimensions(header))
    if mime == "image/jpeg":
        return header.startswith(b"\xff\xd8\xff")
    if mime == "image/webp":
        return header[:4] == b"RIFF" and header[8:12] == b"WEBP"
    if mime == "video/mp4":
        return header[4:8] == b"ftyp"
    return mime == "video/webm" and header.startswith(b"\x1aE\xdf\xa3")


def read_media(directory, ref, *, image_only=False):
    """Pin each path component, exclude links and special files, and bound the read."""
    if not directory or not isinstance(ref, str):
        return None
    root, parts = Path(directory), ref.split("/")
    if not supported_directory(root) or len(parts) > 16 or not safe_output_parts(parts):
        return None
    name = parts[-1]
    mime = MEDIA_TYPES.get(Path(name).suffix.lower())
    if not mime or '"' in name or (image_only and not mime.startswith("image/")):
        return None
    try:
        with ExitStack() as stack:
            folder = open_dirs(stack, (*root.parts, *parts[:-1]))
            before = os.stat(name, dir_fd=folder, follow_symlinks=False)
            if (
                not stat.S_ISREG(before.st_mode)
                or before.st_nlink != 1
                or not 0 < before.st_size <= MAX_MEDIA
            ):
                return None
            fd = os.open(
                name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder
            )
            stack.callback(os.close, fd)
            current = os.fstat(fd)
            if not os.path.samestat(before, current) or current.st_nlink != 1:
                return None
            with os.fdopen(fd, "rb", closefd=False) as stream:
                if not media_header_matches(mime, stream.read(33)):
                    return None
                stream.seek(0)
                data = stream.read(before.st_size + 1)
            after = os.fstat(fd)
            if (
                len(data) != before.st_size
                or not media_header_matches(mime, data[:33])
                or after.st_mtime_ns != before.st_mtime_ns
                or after.st_nlink != 1
            ):
                return None
            return name, mime, data
    except (OSError, ValueError, NotImplementedError):
        return None


def artifacts(directory, references):
    """Best-effort local metadata only, one entry per reported file."""
    result = [{"file": ref} for ref in references]
    root = Path(directory)
    if not supported_directory(root):
        return result
    deadline = time.monotonic() + 1
    try:
        with ExitStack() as stack:
            root_fd = open_dirs(stack, root.parts)
            for entry in result:
                if time.monotonic() >= deadline:
                    break
                try:
                    inspect_output(root_fd, entry)
                except (OSError, ValueError, NotImplementedError):
                    continue
    except (OSError, ValueError, NotImplementedError):
        pass
    return result


def memory_percent(stats):
    system = stats.get("system")
    if not isinstance(system, dict):
        raise RemoteError("ComfyUI")
    total, free = system.get("ram_total"), system.get("ram_free")
    if type(total) is int and type(free) is int and 0 <= free <= total and total > 0:
        return round(100 * ((total - free) / total))
    return None


def cpu_ticks():
    """Read the Linux aggregate counters, excluding already-counted guest time."""
    if sys.platform != "linux":
        return None
    try:
        with open("/proc/stat", "rb") as stream:
            fields = stream.readline(1024).split()
    except OSError:
        return None
    counts = fields[1:9]
    if (
        fields[:1] != [b"cpu"]
        or len(counts) < 4
        or not all(value.isdigit() for value in counts)
    ):
        return None
    return tuple(map(int, counts))


def cpu_percent(previous, current):
    if not previous or not current or len(previous) != len(current):
        return None
    delta = [now - then for then, now in zip(previous, current)]
    total = sum(delta)
    if min(delta) < 0 or total == 0:
        return None
    idle = sum(delta[3:5])  # idle and iowait
    return round(100 * ((total - idle) / total))


def gpu_percent(index):
    """Query one administrator-selected NVIDIA device, never a default GPU."""
    if not isinstance(index, str) or not re.fullmatch(r"0|[1-9][0-9]{0,4}", index):
        return None
    try:
        result = subprocess.run(
            [
                "nvidia-smi",
                f"--id={index}",
                "--query-gpu=index,utilization.gpu",
                "--format=csv,noheader,nounits",
            ],
            shell=False,
            check=True,
            timeout=2,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env={"PATH": os.environ.get("PATH", os.defpath), "LC_ALL": "C"},
        )
    except (OSError, subprocess.SubprocessError):
        return None
    match = re.fullmatch(rb"([0-9]+),[ \t]*([0-9]{1,3})", result.stdout.strip())
    if not match or match[1] != index.encode():
        return None
    value = int(match[2])
    return value if value <= 100 else None


class Worker:
    def __init__(
        self,
        control,
        node,
        comfy,
        workflows,
        timeout=1800,
        gpu_index=None,
        output_dir=None,
        input_dir=None,
        media_input_node=None,
        media_output_node=None,
    ):
        self.control, self.node = control, node
        self.comfy, self.workflows, self.timeout = comfy, workflows, timeout
        self.gpu_index = gpu_index
        self.output_dir = output_dir
        self.input_dir = input_dir
        self.media_input_node = media_input_node
        self.media_output_node = media_output_node
        self.asset_bindings = {
            key: spec.asset_bindings
            for key, spec in workflows.items()
            if isinstance(spec, Workflow) and spec.asset_bindings
        }
        self.advertisement = {"keys": sorted(self.workflows)}
        if self.asset_bindings:
            with ExitStack() as stack:
                input_folder(stack, input_dir)
            self.advertisement["asset_inputs"] = {
                key: list(bindings) for key, bindings in self.asset_bindings.items()
            }
        self.last_cpu = None
        self.next_beat = 0

    def call(self, op, **data):
        response = self.control("/api/worker/" + op, {"id": self.node, **data})
        if response.get("ok") is not True or not isinstance(
            response.get("result"), dict
        ):
            raise RemoteError("GridPilot")
        return response["result"]

    def heartbeat(self):
        if time.monotonic() >= self.next_beat:
            stats = self.comfy("/system_stats")
            ticks = cpu_ticks()
            self.call(
                "heartbeat",
                **self.advertisement,
                memory=memory_percent(stats),
                cpu=cpu_percent(self.last_cpu, ticks),
                usage=gpu_percent(self.gpu_index),
            )
            self.last_cpu = ticks
            self.next_beat = time.monotonic() + HEARTBEAT
            return True
        return False

    def _push(self, task, side, media):
        if media:
            try:
                self.control.upload(self.node, task, side, media)
                return
            except (RemoteError, OSError, ValueError):
                pass
        label = "原图" if side == "input" else "产出"
        print(f"{label}未确认上传，请在评测详情核查并按需补传。", file=sys.stderr)

    def step(self):
        self.heartbeat()
        task = self.call("claim", **self.advertisement)
        if not task:
            return
        if not isinstance(task.get("id"), str) or type(task.get("attempt")) is not int:
            raise RemoteError("GridPilot")
        with ExitStack() as staging:
            self._execute(task, staging)

    def _stage_assets(self, task, prompt, staging):
        bindings = self.asset_bindings.get(task["key"], {})
        selected = task.get("assets", {})
        if not isinstance(selected, dict) or selected.keys() != bindings.keys():
            raise ValueError("所选素材与工作流要求不一致")
        if not bindings:
            return
        folder = input_folder(staging, self.input_dir)
        # No task-supplied path or asset name ever becomes part of a local filename.
        prefix = f"gridpilot-{secrets.token_hex(16)}-{task['attempt']}"
        for kind, (node, field) in bindings.items():
            mime, data = self.control.download_asset(task, kind)
            name = f"{prefix}-{kind}{ASSET_EXTENSIONS[kind][mime]}"
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
            fd = os.open(name, flags, 0o600, dir_fd=folder)
            staging.callback(remove_staged, folder, name)
            with os.fdopen(fd, "wb") as out:
                out.write(data)
            prompt[node]["inputs"][field] = name

    def _execute(self, task, staging):
        progress, output = 0, {}

        def report(status, message):
            self.call(
                "report",
                task=task["id"],
                attempt=task["attempt"],
                progress=progress,
                status=status,
                output=output,
                message=message,
            )

        try:
            prompt = build_prompt(self.workflows, task.get("key"), task.get("input"))
        except ValueError as err:
            report("failed", str(err))
            return
        try:
            self._stage_assets(task, prompt, staging)
        except (ValueError, OSError, RemoteError):
            report(
                "failed", "素材下载或加载失败，未提交工作流。请核对本轮素材与节点配置"
            )
            return
        progress = 5
        report("running", "工作流校验通过")
        original = None
        # Asset access and review access are separate. Never republish a downloaded
        # portrait to the review library under the legacy static-image setting.
        capture_input = (
            self.media_input_node and self.input_dir and not task.get("assets")
        )
        if capture_input:
            source = prompt.get(self.media_input_node, {})
            if source.get("class_type") == "LoadImage":
                original = read_media(
                    self.input_dir, source["inputs"].get("image"), image_only=True
                )
        try:
            submitted = self.comfy("/prompt", {"prompt": prompt})
            pid = submitted.get("prompt_id")
            if not isinstance(pid, str) or not re.fullmatch(
                r"[A-Za-z0-9_-]{1,128}", pid
            ):
                raise RemoteError("ComfyUI")
            output = {"prompt_id": pid}
            progress, message = 20, "已提交至本机 ComfyUI"
            report("running", message)
            deadline = time.monotonic() + self.timeout
            while time.monotonic() < deadline:
                active = self.heartbeat()
                record = self.comfy("/history/" + pid).get(pid)
                if record is not None:
                    status = record.get("status") if isinstance(record, dict) else None
                    if not isinstance(status, dict):
                        raise RemoteError("ComfyUI")
                    if (
                        status.get("status_str") == "error"
                        or status.get("completed") is False
                    ):
                        report("failed", "ComfyUI 执行失败或中断，请在本机查看执行历史")
                        return
                    if (
                        status.get("status_str") != "success"
                        or status.get("completed") is not True
                    ):
                        raise RemoteError("ComfyUI")
                    progress = 100
                    output["files"] = files(record.get("outputs", {}))
                    if self.output_dir:
                        output["artifacts"] = artifacts(
                            self.output_dir, output["files"]
                        )
                    report("success", "ComfyUI 执行完成")
                    if capture_input:
                        self._push(task, "input", original)
                    if self.media_output_node and self.output_dir:
                        destination = self.media_output_node
                        candidates = []
                        if destination in prompt:
                            selected = record.get("outputs", {}).get(destination)
                            candidates = [
                                ref
                                for ref in files({destination: selected})
                                if ref in output["files"]
                                and Path(ref).suffix.lower() in MEDIA_TYPES
                                and (
                                    task.get("key") != "img2vid"
                                    or Path(ref).suffix.lower() in (".mp4", ".webm")
                                )
                            ]
                        media = (
                            read_media(self.output_dir, candidates[0])
                            if len(candidates) == 1
                            else None
                        )
                        self._push(task, "output", media)
                    return
                if progress < 50:
                    queue = self.comfy("/queue").get("queue_running")
                    if not isinstance(queue, list):
                        raise RemoteError("ComfyUI")
                    if any(
                        isinstance(row, list) and len(row) > 1 and row[1] == pid
                        for row in queue
                    ):
                        progress, message = 50, "ComfyUI 正在执行"
                        active = True
                if active:
                    report("running", message)
                time.sleep(POLL)
            report("failed", "等待结果超时，任务可能仍在本机运行，请先核对再重试")
            raise TimeoutError
        except RemoteError as exc:
            if exc.service != "ComfyUI":
                raise
            report("failed", f"{exc}，请先在本机核对执行记录")
            # A POST may have reached ComfyUI. Do not enqueue a duplicate.
            if exc.status != 400:
                raise


def main():
    parser = argparse.ArgumentParser(description="GridPilot · 本机 ComfyUI 执行端")
    parser.add_argument("--config", type=Path, required=True, help="本地工作流配置文件")
    parser.add_argument(
        "--check", action="store_true", help="仅检查本地工作流配置，不联网"
    )
    parser.add_argument(
        "--once", action="store_true", help="尝试领取一次并等待该任务结束"
    )
    parser.add_argument("--timeout", type=int, default=1800, help="等待结果的最长秒数")
    args = parser.parse_args()
    if args.timeout < POLL:
        parser.error("等待时间至少为 2 秒")
    try:
        comfy, workflows = load_workflows(args.config)
        if args.check:
            print(f"已检查 {len(workflows)} 个工作流，未连接任何服务。")
            return 0
        node = os.environ.get("GCBD_NODE_ID", "").strip()
        token = os.environ.get("GCBD_WORKER_TOKEN", "").strip()
        if not node or not token:
            parser.error("需要 GCBD_NODE_ID 和 GCBD_WORKER_TOKEN")
        control = Endpoint(os.environ.get("GCBD_URL", "http://127.0.0.1:7310"), token)
        worker = Worker(
            control,
            node,
            comfy,
            workflows,
            args.timeout,
            gpu_index=os.environ.get("GCBD_GPU_INDEX"),
            output_dir=os.environ.get("GCBD_OUTPUT_DIR"),
            input_dir=os.environ.get("GCBD_INPUT_DIR"),
            media_input_node=os.environ.get("GCBD_MEDIA_INPUT_NODE"),
            media_output_node=os.environ.get("GCBD_MEDIA_OUTPUT_NODE"),
        )
        while True:
            worker.step()
            if args.once:
                return 0
            time.sleep(POLL)
    except RemoteError as exc:
        print(f"{exc}，已停止领取。请核对任务、节点权限与服务状态。", file=sys.stderr)
    except TimeoutError:
        print("执行超时，已停止领取。请核对本机 ComfyUI 记录。", file=sys.stderr)
    except ValueError as exc:
        print(f"请检查配置。{exc}", file=sys.stderr)
    except (OSError, RecursionError):
        print("请检查文件路径与 JSON 嵌套深度。", file=sys.stderr)
    except KeyboardInterrupt:
        print("已退出轮询。本机已提交的工作流可能继续运行。", file=sys.stderr)
        return 130
    return 1


if __name__ == "__main__":
    sys.exit(main())
