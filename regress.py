"""Replay a pair of observations offline, without importing the Flask application."""

import argparse
import getpass
import hashlib
import json
import sys
import time
from pathlib import Path
from uuid import uuid4

# Import the same two files as the web app, also on a Python without Flask.
sys.path.insert(0, str(Path(__file__).resolve().parent / "app"))
from regression import run
from scenarios import demo_bundle

MAX_BYTES = 4 * 1024 * 1024


def _unique(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("JSON 存在重复字段")
        out[key] = value
    return out


def _read(path):
    if path == "-":
        raw = sys.stdin.buffer.read(MAX_BYTES + 1)
    else:
        with Path(path).open("rb") as stream:
            raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("输入文件超过 4 MiB，请拆分测试集")
    data = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique)
    if not isinstance(data, dict) or set(data) != {"dataset", "baseline", "candidate"}:
        raise ValueError("对照包应包含 dataset、baseline 和 candidate 三个字段")
    return data


def _write(path, data):
    text = json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    encoded = text.encode("utf-8")
    if path == "-":
        sys.stdout.buffer.write(encoded)
    else:
        with Path(path).open("xb") as stream:
            stream.write(encoded)


def main():
    parser = argparse.ArgumentParser(
        description="GridPilot · 离线回归测试（不调用模型）"
    )
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("bundle", nargs="?", help="JSON 对照包路径，- 表示标准输入")
    source.add_argument("--demo", action="store_true", help="执行并比较本地演示")
    source.add_argument(
        "--export-demo", metavar="PATH", help="导出可独立重放的演示对照包"
    )
    parser.add_argument("-o", "--output", help="报告文件，默认输出 JSON 到标准输出")
    args = parser.parse_args()
    if args.export_demo is not None and args.output is not None:
        parser.error("--export-demo 已指定导出路径，请勿同时设置 -o")
    try:
        bundle = _read(args.bundle) if args.bundle is not None else demo_bundle()
        report = run(**bundle)
        if args.export_demo is not None:
            _write(args.export_demo, bundle)
            return 0
        canonical = json.dumps(
            bundle["dataset"],
            ensure_ascii=False,
            allow_nan=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        report.update(
            id=uuid4().hex,
            at=int(time.time()),
            actor=getpass.getuser(),
            source="demo" if args.demo else "import",
            dataset_hash=hashlib.sha256(canonical.encode()).hexdigest(),
        )
        _write(args.output or "-", report)
        return int(
            report["summary"]["blocked"]
            or bool(report["warnings"])
            or any(
                case["change"] not in ("passed", "fixed") for case in report["cases"]
            )
        )
    except (ValueError, OSError, RecursionError, OverflowError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
