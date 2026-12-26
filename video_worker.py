"""Optional CPU worker. Compose the selected video and still into a silent MP4.

Requires NumPy and an OpenCV build with an H.264 encoder. The worker accepts
only GridPilot file slots, never paths, executable commands or arbitrary URLs.
"""

import argparse
import math
import os
import sys
import tempfile
import time
from pathlib import Path

from worker import Endpoint, HEARTBEAT, MAX_MEDIA, POLL, RemoteError

KEY = "video.overlay"
INPUTS = {KEY: ["video", "portrait"]}
SUPPORT = {"keys": [KEY], "asset_inputs": INPUTS}
CORNERS = {"top-left", "top-right", "bottom-left", "bottom-right"}


def compose(video, portrait, corner, tick):
    """Render in an isolated directory. No filenames originate in the job."""
    os.environ.setdefault("OPENCV_IO_MAX_IMAGE_PIXELS", "24000000")
    import cv2
    import numpy as np

    mime, clip = video
    if mime not in ("video/mp4", "video/webm") or not portrait[0].startswith("image/"):
        raise ValueError("视频模板或人像格式无效")
    image = cv2.imdecode(np.frombuffer(portrait[1], dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("无法解码人像资产")
    with tempfile.TemporaryDirectory(prefix="gridpilot-video-") as tmp:
        source = Path(tmp) / ("input.mp4" if mime == "video/mp4" else "input.webm")
        target = Path(tmp) / "result.mp4"
        source.write_bytes(clip)
        cap = cv2.VideoCapture(str(source), cv2.CAP_FFMPEG)
        writer = None
        frames = 0
        try:
            fps = cap.get(cv2.CAP_PROP_FPS)
            w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
            h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            if not cap.isOpened() or not 1 <= fps <= 60 or min(w, h) < 32 or w*h > 1920*1080:
                raise ValueError("视频需可解码，帧率 1 至 60，像素总量不超过 1080p")
            limit = math.ceil(fps*30)
            if total > limit:
                raise ValueError("视频模板不能超过 30 秒")
            w, h = w - w % 2, h - h % 2
            ih, iw = image.shape[:2]
            scale = min(w * 0.25 / iw, h * 0.4 / ih)
            dw, dh = max(1, round(iw * scale)), max(1, round(ih * scale))
            overlay = cv2.resize(image, (dw, dh), interpolation=cv2.INTER_AREA)
            inset = max(2, round(min(w, h) * 0.04))
            x = inset if corner.endswith("left") else w - dw - inset
            y = inset if corner.startswith("top") else h - dh - inset
            writer = cv2.VideoWriter(str(target), cv2.VideoWriter_fourcc(*"avc1"), fps, (w, h))
            if not writer.isOpened():
                raise ValueError("本机未提供 H.264 编码器，请检查 OpenCV 构建")
            while True:
                ok, frame = cap.read()
                if not ok:
                    break
                if frames >= limit or target.stat().st_size > MAX_MEDIA:
                    raise ValueError("成片超过 30 秒或 32 MiB")
                if (frame.shape[0] & ~1, frame.shape[1] & ~1) != (h, w):
                    raise ValueError("模板分辨率发生变化")
                frame[y:y + dh, x:x + dw] = overlay
                writer.write(frame[:h, :w])
                frames += 1
                tick(min(95, 15 + 80*frames // max(total, 1)))
        finally:
            cap.release()
            if writer is not None:
                writer.release()
        if not frames or (total > 0 and frames < total):
            raise ValueError("视频解码不完整")
        if not target.is_file() or not 0 < target.stat().st_size <= MAX_MEDIA:
            raise ValueError("未生成可回传的 MP4 或成片超过 32 MiB")
        return target.read_bytes(), dict(width=w, height=h, frames=frames, files=[target.name])


def step(control, node):
    def call(verb, **fields):
        response = control("/api/worker/" + verb, {"id": node, **fields})
        if response.get("ok") is not True or not isinstance(response.get("result"), dict):
            raise RemoteError("GridPilot")
        return response["result"]

    call("heartbeat", **SUPPORT)
    task = call("claim", **SUPPORT)
    if not task:
        return {}
    lease = dict(task=task["id"], attempt=task["attempt"])
    progress = 0
    next_beat = time.monotonic() + HEARTBEAT

    def tick(percent, force=False):
        nonlocal next_beat, progress
        if force or time.monotonic() >= next_beat:
            call("heartbeat", **SUPPORT)
            call("report", **lease, progress=percent, status="running")
            progress = percent
            next_beat = time.monotonic() + HEARTBEAT

    try:
        options = task.get("input")
        if task.get("key") != KEY or set(task.get("assets", {})) != set(INPUTS[KEY]):
            raise ValueError("本工具需要视频模板和人像各一份")
        if not isinstance(options, dict) or options.keys() - {"corner"}:
            raise ValueError("仅支持 corner 参数")
        corner = options.get("corner", "bottom-right")
        if not isinstance(corner, str) or corner not in CORNERS:
            raise ValueError("请指定画中画所在的角落")
        video = control.download_asset(task, "video")
        portrait = control.download_asset(task, "portrait")
        tick(15, True)
        data, output = compose(video, portrait, corner, tick)
    except Exception as exc:
        # Do not put decoder diagnostics, filenames, credentials or paths into a task.
        message = "素材下载或视频合成失败，请检查本轮素材与编码环境"
        if type(exc) is ValueError and str(exc).startswith(("仅支持", "请指定", "本机未提供", "本工具需要")):
            message = str(exc)
        return call("report", **lease, status="failed", message=message, progress=progress)
    result = call("report", **lease, status="success", progress=100, output=output,
                  message="视频合成完成")
    # The control plane only accepts files against an already completed attempt.
    control.upload(node, task, "output", ("result.mp4", "video/mp4", data))
    return result


def main():
    parser = argparse.ArgumentParser(description="GridPilot · 视频画中画执行端")
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    node = os.getenv("GCBD_NODE_ID", "").strip()
    token = os.getenv("GCBD_WORKER_TOKEN", "").strip()
    if not node or not token:
        parser.error("请指定 GCBD_NODE_ID 和 GCBD_WORKER_TOKEN")
    try:
        import cv2  # noqa: F401
        import numpy  # noqa: F401
        control = Endpoint(os.getenv("GCBD_URL", "http://127.0.0.1:7312"), token)
        while True:
            result = step(control, node)
            if args.once:
                print(result.get("status", "没有可领取的任务"))
                return int(result.get("status") == "failed")
            time.sleep(POLL)
    except ImportError:
        print("请先安装支持 H.264 编码的 OpenCV 和 NumPy", file=sys.stderr)
        return 1
    except (RemoteError, ValueError, OSError):
        print("执行端连接或成片回传异常，请核对节点及本次评测附件。", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
