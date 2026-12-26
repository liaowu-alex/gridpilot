"""Example acceptance criteria and simulated output metadata. No files are created."""

from copy import deepcopy

_VIDEO = ("img2vid", "interpolate")

# Each pair is the allowed runtime and a shorter, passing sample runtime in seconds.
_RUNTIME = {
    "txt2img": (270, 38),
    "img2vid": (360, 154),
    "upscale": (300, 63),
    "inpaint": (300, 49),
    "segment": (285, 24),
    "style": (300, 72),
    "interpolate": (360, 126),
}

_MANUAL = {
    "txt2img": "对照提示词核对主体、数量和场景。主体结构明显变形、出现乱码或多余水印时退回。",
    "img2vid": "对照原图检查首帧，完整播放短片。主体突然改变、画面跳闪或运镜方向与要求不符时退回。",
    "inpaint": "将结果与原图叠加对照。遮罩外出现改动、修补边缘有接缝或光影与周围不一致时退回。",
}

# Source, field path, comparison, argument. Common rules are added below.
_CHECKS = {
    "txt2img": (
        ("input", "prompt", "type", "string"),
        ("input", "prompt", "nonempty", None),
        ("output", "artifacts.0.width", "same_input", "width"),
        ("output", "artifacts.0.height", "same_input", "height"),
    ),
    "img2vid": (
        ("input", "source", "nonempty", None),
        ("input", "motion", "nonempty", None),
        ("input", "fps", "gte", 12),
        ("input", "seconds", "gte", 1),
    ),
    "upscale": (
        ("input", "source", "nonempty", None),
        ("input", "scale", "gte", 2),
        ("output", "artifacts.0.width", "gte", 2048),
        ("output", "artifacts.0.height", "gte", 2048),
    ),
    "inpaint": (
        ("input", "source", "nonempty", None),
        ("input", "mask", "nonempty", None),
        ("input", "strength", "gte", 0),
        ("input", "strength", "lte", 1),
    ),
    "segment": (
        ("input", "source", "nonempty", None),
        ("input", "alpha", "eq", True),
        ("input", "feather", "gte", 0),
    ),
    "style": (
        ("input", "source", "nonempty", None),
        ("input", "reference", "nonempty", None),
        ("input", "strength", "gte", 0),
        ("input", "strength", "lte", 1),
    ),
    "interpolate": (
        ("input", "source", "nonempty", None),
        ("input", "source_fps", "gte", 1),
        ("input", "target_fps", "gte", 24),
    ),
}


def _suffix(key):
    return ".mp4" if key in _VIDEO else ".png"


def _dimension(value, default):
    return value if type(value) is int and 1 <= value <= 65536 else default


def output(task: dict, seconds: int, seeded=False) -> dict:
    """Reuse the task's elapsed time so the runtime check agrees with its log."""
    task = task if isinstance(task, dict) else {}
    key = task.get("key")
    data = task.get("input") if isinstance(task.get("input"), dict) else {}
    ident = task.get("id")
    if not isinstance(ident, str) or not ident:
        ident = "sample"
    width, height = (1280, 720) if key in _VIDEO else (1024, 1024)
    if key == "upscale":
        scale = data.get("scale")
        if type(scale) is not int or not 1 <= scale <= 16:
            scale = 4
        width = height = 1024 * scale
    width = _dimension(data.get("width"), width)
    height = _dimension(data.get("height"), height)

    # Only the historical snapshot includes missing files and mismatched sizes.
    # A retry reuses the same task ID but does not inherit these example faults.
    serial = 0
    if seeded:
        digits = ident.rsplit("-", 1)[-1]
        if len(digits) <= 12 and digits.isdecimal():
            serial = int(digits)
    missing = serial > 0 and serial % 37 == 0
    if serial and key == "txt2img" and serial % 11 == 0:
        width = width - 64 if width > 64 else width + 64
    filename = "" if missing else ident + _suffix(key)
    size = max(1, width * height * (4 if key in _VIDEO else 1) // 2)
    artifact = {"file": filename, "bytes": size, "width": width, "height": height}
    return {
        "simulated": True,
        "task": ident,
        "file": filename,
        "duration_seconds": seconds if type(seconds) is int and seconds >= 0 else 0,
        "files": [] if missing else [filename],
        "artifacts": [] if missing else [artifact],
    }


def standards(now: int) -> list[dict]:
    """Build independent version-1 examples with the same keys as the demo templates."""
    from .seed import TEST_ADMIN, _WORKFLOWS

    result = []
    for key, name, _, data in _WORKFLOWS:
        limit, seconds = _RUNTIME[key]
        checks = _CHECKS[key] + (
            ("output", "files", "count_gte", 1),
            ("output", "files.0", "suffix", _suffix(key)),
            ("run", "duration", "lte", limit),
        )
        example = {"id": "sample-" + key, "key": key, "input": deepcopy(data)}
        result.append(
            {
                "key": key,
                "name": name,
                "version": 1,
                "created": now - 30 * 86400,
                "actor": TEST_ADMIN,
                "enabled": True,
                "rules": [
                    {"source": source, "path": path, "op": op, "value": value}
                    for source, path, op, value in checks
                ],
                "manual": _MANUAL.get(key, ""),
                "example_input": example["input"],
                "example_output": output(example, seconds),
                "example_seconds": seconds,
            }
        )
    return result
