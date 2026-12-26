"""Score recorded traces against immutable expectations. No I/O or model calls."""

import json
import math
from collections import defaultdict, deque

_MISSING = object()
_META = ("dataset_id", "dataset_version", "prompt_version", "prompt_hash", "model", "config")
_CHANGES = {
    ("pass", "pass"): "passed",
    ("pass", "fail"): "regressed",
    ("fail", "pass"): "fixed",
    ("fail", "fail"): "failed",
}


def _snapshot(value):
    """Bound traversal before encoding and detach evidence from mutable runner state."""
    remaining = 100_000
    chars = 2 * 1024 * 1024

    def visit(item, depth):
        nonlocal remaining, chars
        remaining -= 1
        if depth > 24 or remaining < 0:
            raise ValueError("JSON 超过 24 层或 100000 个值，请拆分测试集")
        if type(item) is dict:
            for key, child in item.items():
                if type(key) is not str:
                    raise ValueError("JSON 键名必须是字符串")
                chars -= len(key)
                visit(child, depth + 1)
        elif type(item) is list:
            for child in item:
                visit(child, depth + 1)
        elif type(item) is str:
            chars -= len(item)
        elif item is not None and type(item) not in (int, bool):
            if type(item) is not float or not math.isfinite(item):
                raise ValueError("只接受标准 JSON 值，数字须有限")
        if chars < 0:
            raise ValueError("JSON 内容超过 2 MiB，请拆分测试集")

    visit(value, 1)
    try:
        encoded = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()
    except (ValueError, OverflowError) as exc:
        raise ValueError("JSON 编码或数值无效") from exc
    if len(encoded) > 2 * 1024 * 1024:
        raise ValueError("JSON 内容超过 2 MiB，请拆分测试集")
    return json.loads(encoded)


def _keys(obj, path, required, optional=()):
    if type(obj) is not dict:
        raise ValueError(f"{path} 必须是对象")
    missing = set(required) - obj.keys()
    if missing:
        raise ValueError(f"{path} 缺少 {', '.join(sorted(missing))}")
    extra = obj.keys() - set(required) - set(optional)
    if extra:
        raise ValueError(f"{path} 含未知字段 {min(extra)[:80]}")


def _text(value, path):
    if (type(value) is not str or not 1 <= len(value) <= 256
            or value != value.strip() or not value.isprintable()):
        raise ValueError(f"{path} 应为 1 至 256 个可打印字符，首尾不含空白")


def _steps(steps, path, expected):
    if type(steps) is not list or len(steps) > 64 or (expected and not steps):
        raise ValueError(f"{path} 应为最多 64 步的数组，预期步骤不能为空")
    depths = {}
    for i, step in enumerate(steps):
        p = f"{path}[{i}]"
        _keys(step, p, ("id", "parent", "kind", "name"), ("table", "row", "input", "output"))
        for key in ("id", "name"):
            _text(step[key], f"{p}.{key}")
        sid, parent, kind = step["id"], step["parent"], step["kind"]
        if sid in depths:
            raise ValueError(f"{p}.id 重复")
        if parent is not None and (type(parent) is not str or parent not in depths):
            raise ValueError(f"{p}.parent 必须为空或指向之前的步骤，不允许循环")
        depths[sid] = depths.get(parent, 0) + 1
        if depths[sid] > 12:
            raise ValueError(f"{p} 父链超过 12 层")
        if kind not in ("skill", "agent", "tool", "table", "handoff"):
            raise ValueError(f"{p}.kind 节点类型不支持")
        if kind == "table":
            if expected or "table" in step:
                _text(step.get("table"), p + ".table")
            if expected or "row" in step:
                row = step.get("row")
                if type(row) is not int or row < 0:
                    _text(row, p + ".row")
        elif "table" in step or "row" in step:
            raise ValueError(f"{p} 只有 table 类型可带表路径或行号")
        if expected and kind == "handoff" and "input" not in step:
            raise ValueError(f"{p}.input 需提供交接内容")


def _rules(case, path):
    _text(case["title"], path + ".title")
    if case["group"] not in ("target", "protect") or type(case["critical"]) is not bool:
        raise ValueError(f"{path} 需指定 target 或 protect 分组及布尔值 critical")
    for field in ("preserve", "forbid"):
        names = case.get(field, [])
        if type(names) is not list or len(names) > 32:
            raise ValueError(f"{path}.{field} 应为最多 32 项的数组")
        for name in names:
            _text(name, path + "." + field)
        if len(set(names)) != len(names):
            raise ValueError(f"{path}.{field} 不可重复")
    if set(case.get("forbid", ())).intersection(s["name"] for s in case["steps"]):
        raise ValueError(f"{path}.forbid 禁止项与预期步骤矛盾")
    for name in case.get("preserve", ()):
        final = case["final"]
        if (name not in case["input"] or type(final) is not dict or name not in final
                or _difference("", case["input"][name], final[name])):
            raise ValueError(f"{path}.preserve 需在输入和期望终值中保留同一字段 {name}")


def _cases(data, side, known=None):
    expected = known is None
    cases = data["cases"]
    if type(cases) is not list or len(cases) > 100 or (expected and not cases):
        raise ValueError(f"{side}.cases 应为最多 100 条的数组，测试集不能为空")
    indexed = {}
    count = 0
    for i, case in enumerate(cases):
        path = f"{side}.cases[{i}]"
        if expected:
            _keys(case, path, ("id", "title", "group", "critical", "input", "steps", "final"),
                  ("preserve", "forbid"))
        else:
            _keys(case, path, ("id",), ("input", "steps", "final"))
        key = case["id"]
        _text(key, path + ".id")
        if key in indexed or (not expected and key not in known):
            raise ValueError(f"{path}.id 用例重复或不属于测试集")
        indexed[key] = case
        if "input" in case and type(case["input"]) is not dict:
            raise ValueError(f"{path}.input 应为对象")
        if "steps" in case:
            _steps(case["steps"], path + ".steps", expected)
            count += len(case["steps"])
            if count > 1024:
                raise ValueError(f"{side} 总步骤数超过 1024")
        if expected:
            _rules(case, path)
    return indexed


def _dataset(data):
    _keys(data, "dataset", ("schema", "id", "version", "cases"))
    if type(data["schema"]) is not int or data["schema"] != 1:
        raise ValueError("dataset.schema 仅支持整数版本 1")
    for key in ("id", "version"):
        _text(data[key], "dataset." + key)
    return _cases(data, "dataset")


def validate_dataset(dataset):
    """Validate a standalone test set without synthesizing observations."""
    dataset = _snapshot(dataset)
    _dataset(dataset)
    return dataset


def _observations(data, side, dataset, known):
    if data is None:
        return {}
    _keys(data, side, (*_META, "cases"))
    for key in _META:
        _text(data[key], side + "." + key)
    if data["dataset_id"] != dataset["id"] or data["dataset_version"] != dataset["version"]:
        raise ValueError(f"{side} 关联的测试集或版本不匹配")
    return _cases(data, side, known)


def _field(path, name):
    if name.isidentifier():
        return f"{path}.{name}"
    return f"{path}[{json.dumps(name, ensure_ascii=False)}]"


def _difference(path, expected, actual):
    """Find the first precise discrepancy; never equate true with 1."""
    if type(expected) is dict and type(actual) is dict:
        for key in sorted(expected.keys() | actual.keys()):
            field = _field(path, key)
            if key not in expected or key not in actual:
                return field, expected.get(key, _MISSING), actual.get(key, _MISSING)
            diff = _difference(field, expected[key], actual[key])
            if diff:
                return diff
    elif type(expected) is list and type(actual) is list:
        for i, (left, right) in enumerate(zip(expected, actual)):
            diff = _difference(f"{path}[{i}]", left, right)
            if diff:
                return diff
        if len(expected) != len(actual):
            return path + ".length", len(expected), len(actual)
    elif type(expected) in (int, float) and type(actual) in (int, float):
        if expected != actual:
            return path, expected, actual
    elif type(expected) is not type(actual) or expected != actual:
        return path, expected, actual
    return None


def _check(path, label, expected, actual=_MISSING, status=None):
    if not status:
        if actual is _MISSING:
            status = "missing"
        else:
            diff = _difference(path, expected, actual)
            status = "fail" if diff else "pass"
            if diff:
                path, expected, actual = diff
                if actual is _MISSING:
                    label += "（缺字段）"
                elif expected is _MISSING:
                    label += "（多余字段）"
    return dict(path=path, label=label, status=status,
                expected=None if expected is _MISSING else expected,
                actual=None if actual is _MISSING else actual)


def _trace(case, actual):
    expected = case["steps"]
    if actual is None:
        yield _check("steps", "未记录调用轨迹", len(expected))
        return

    # Pair occurrences before checking position. Inserting one call must not
    # make every later step look as though it returned another step's output.
    required = {(s["kind"], s["name"]) for s in expected}
    positions = defaultdict(deque)
    for j, step in enumerate(actual):
        positions[step["kind"], step["name"]].append(j)
    pairs = {}
    for i, step in enumerate(expected):
        matches = positions[step["kind"], step["name"]]
        if matches:
            pairs[i] = matches.popleft()
    unused = set(range(len(actual))) - set(pairs.values())
    # A repeated call replacing a required one is both a duplicate and an
    # omission. Only pair a true substitution to show its changed kind/name.
    for i in range(len(expected)):
        if i not in pairs and i in unused and (actual[i]["kind"], actual[i]["name"]) not in required:
            pairs[i] = i
            unused.remove(i)

    parent_a = {s["id"]: i + 1 for i, s in enumerate(expected)}
    parent_b = {s["id"]: j + 1 for j, s in enumerate(actual)}
    for i, want in enumerate(expected):
        if i not in pairs:
            yield _check(f"steps[{i}]", "漏调", want["name"], None, "fail")
            continue
        j = pairs[i]
        got = actual[j]
        path = f"steps[{j}]"
        yield _check(path + ".order", "调用顺序", i + 1, j + 1)
        yield _check(path + ".kind", "调用类型", want["kind"], got["kind"])
        yield _check(path + ".name", "调用名称", want["name"], got["name"])
        yield _check(path + ".parent", "父节点序号",
                     parent_a.get(want["parent"]), parent_b.get(got["parent"]))
        for field, label in (("table", "表路径"), ("row", "表行"),
                             ("input", "节点输入"), ("output", "节点输出")):
            if field in want:
                if field == "input" and want["kind"] == "handoff":
                    label = "交接内容"
                yield _check(path + "." + field, label, want[field], got.get(field, _MISSING))

    for j in sorted(unused):
        step = actual[j]
        label = "重复调用" if (step["kind"], step["name"]) in required else "额外调用"
        yield _check(f"steps[{j}]", label, None, step["name"], "fail")
    for i, name in enumerate(case.get("forbid", ())):
        calls = [j + 1 for j, step in enumerate(actual) if step["name"] == name]
        yield _check(f"forbid[{i}]", f"禁止调用 {name}（步骤序号）", [], calls,
                     "fail" if calls else "pass")


def _score(case, observed):
    if observed is None:
        checks = [_check("case", "缺少用例记录", case["id"])]
        return dict(status="missing", checks=checks, input=None, steps=None, final=None), "missing"
    input_check = _check("input", "用例输入", case["input"], observed.get("input", _MISSING))
    checks = [input_check, *_trace(case, observed.get("steps"))]
    final = observed.get("final", _MISSING)
    checks.append(_check("final", "最终产出", case["final"], final))
    for name in case.get("preserve", ()):
        result = final.get(name, _MISSING) if type(final) is dict else _MISSING
        absent = final is not _MISSING and result is _MISSING
        checks.append(_check(_field("preserve", name), f"保留字段 {name}",
                             case["input"][name], result, "fail" if absent else None))

    statuses = {check["status"] for check in checks}
    status = "fail" if "fail" in statuses else "missing" if "missing" in statuses else "pass"
    result = dict(status=status, checks=checks, input=observed.get("input"),
                  steps=observed.get("steps"), final=observed.get("final"))
    return result, input_check["status"]


def _meta(data):
    return None if data is None else {k: v for k, v in data.items() if k != "cases"}


def run(dataset, baseline, candidate):
    """Evaluate independent observations and compare like-for-like cases only."""
    bundle = _snapshot(dict(dataset=dataset, baseline=baseline, candidate=candidate))
    dataset, baseline, candidate = bundle["dataset"], bundle["baseline"], bundle["candidate"]
    cases = _dataset(dataset)
    old = _observations(baseline, "baseline", dataset, cases)
    new = _observations(candidate, "candidate", dataset, cases)
    warnings = []
    comparable = baseline is not None and candidate is not None
    if not comparable:
        warnings.append("基线或候选缺少整组观测，无法比较。")
    else:
        for field, label in (("model", "模型"), ("config", "运行配置")):
            if baseline[field] != candidate[field]:
                warnings.append(f"{label}不同，不能将结果变化归因于提示词，请统一条件后补测。")
                comparable = False
        if baseline["prompt_hash"] == candidate["prompt_hash"]:
            warnings.append("两侧提示词摘要相同，未观测到提示词内容变化。")
        elif baseline["prompt_version"] == candidate["prompt_version"]:
            warnings.append("提示词版本号相同但摘要不同，请核实版本记录。")

    counts = dict.fromkeys((*_CHANGES.values(), "insufficient"), 0)
    summary = dict(target=counts.copy(), protect=counts.copy(), total=len(cases), blocked=False)
    results = []
    reasons = []
    for key, case in cases.items():
        a, input_a = _score(case, old.get(key))
        b, input_b = _score(case, new.get(key))
        change = "insufficient"
        if "fail" in (input_a, input_b):
            warnings.append(f"{key} 实际输入与测试集不一致，无法直接比较。")
        elif comparable and input_a == input_b == "pass":
            change = _CHANGES.get((a["status"], b["status"]), "insufficient")
        results.append(dict(case, baseline=a, candidate=b, change=change))
        summary[case["group"]][change] += 1
        if change == "regressed":
            summary["blocked"] |= case["critical"]
            first = next(c for c in b["checks"] if c["status"] == "fail")
            level = "关键退步" if case["critical"] else "退步"
            reasons.append(f"{key} {case['title']} {level}，{first['label']} {first['path']}。")

    for group, label in (("target", "目标集"), ("protect", "保护集")):
        for kind, text in (("fixed", "新修复"), ("failed", "持续失败"), ("insufficient", "证据不足或不可比")):
            if summary[group][kind]:
                reasons.append(f"{label}有 {summary[group][kind]} 例{text}。")
    if summary["blocked"]:
        recommendation = "阻断发布"
    elif any(c["change"] in ("regressed", "failed") for c in results):
        recommendation = "暂缓发布，修复偏差后复测"
    elif any(c["change"] == "insufficient" for c in results):
        recommendation = "证据不足，请补测"
    else:
        recommendation = "已测样本通过，建议人工复核"
        reasons.append("结论仅覆盖本次记录的输入、调用和产出。")
    return dict(dataset=_meta(dataset), baseline=_meta(baseline), candidate=_meta(candidate),
                cases=results, summary=summary, recommendation=recommendation,
                reasons=reasons, warnings=warnings)
