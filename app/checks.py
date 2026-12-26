"""Deterministic checks over JSON snapshots. Paths only traverse keys and indexes."""

import json
import math

_TYPES = {
    "string": "字符串",
    "number": "数字",
    "boolean": "布尔值",
    "array": "数组",
    "object": "对象",
    "integer": "整数",
}
_OPS = (
    "exists",
    "nonempty",
    "eq",
    "gte",
    "lte",
    "contains",
    "suffix",
    "count_gte",
    "same_input",
    "type",
)
_MISSING = object()


def _number(value):
    return type(value) is int or (type(value) is float and math.isfinite(value))


def _same(a, b):
    """Python's equality would treat [False] as [0], including inside objects."""
    if _number(a):
        return _number(b) and a == b
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(_same(a[k], b[k]) for k in a)
    if isinstance(a, list):
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b))
    return a == b


def _path(value):
    value = value.strip() if isinstance(value, str) else ""
    if (
        not value
        or len(value) > 1024
        or any(not p.strip() for p in value.split("."))
        or any(ord(c) < 32 or 0xD800 <= ord(c) <= 0xDFFF for c in value)
    ):
        raise ValueError("路径应为点分隔的非空字段，最多 1024 个字符")
    return value


def _value(op, rule):
    value = rule.get("value")
    if op in ("exists", "nonempty"):
        if value is not None:
            raise ValueError("该操作无需填写比较值")
        return None
    if "value" not in rule:
        raise ValueError("缺少比较值")
    if op == "same_input":
        return _path(value)
    if op == "type" and (not isinstance(value, str) or value not in _TYPES):
        raise ValueError("请指定字段类型，可选 " + "、".join(_TYPES))
    if op in ("gte", "lte") and not _number(value):
        raise ValueError("比较值必须是有限数字")
    if op == "count_gte" and (type(value) is not int or value < 0):
        raise ValueError("最小长度必须是非负整数")
    if op == "suffix" and (not isinstance(value, str) or not value.strip()):
        raise ValueError("后缀必须是非空字符串")
    return value


def validate(rules):
    """Normalize optional checks, rejecting ambiguous or non-JSON values."""
    if rules is None:
        return []
    if not isinstance(rules, list) or len(rules) > 24:
        raise ValueError("评测规则应为数组，最多 24 条")
    normalized = []
    for i, rule in enumerate(rules, 1):
        try:
            if not isinstance(rule, dict) or not rule.keys() <= {
                "source",
                "path",
                "op",
                "value",
            }:
                raise ValueError("规则应为对象且仅包含 source、path、op、value")
            source, op = rule.get("source"), rule.get("op")
            if source not in ("input", "output", "run"):
                raise ValueError("来源应为 input、output 或 run")
            path = _path(rule.get("path"))
            if source == "run" and path != "duration":
                raise ValueError("运行信息仅支持 duration（秒）")
            if op not in _OPS:
                raise ValueError("未知评测操作")
            normalized.append(
                {"source": source, "path": path, "op": op, "value": _value(op, rule)}
            )
        except ValueError as exc:
            raise ValueError(f"第 {i} 条评测规则无效，{exc}") from None
    # Detach nested values and reject conversions such as non-string keys or tuples.
    try:
        encoded = json.dumps(normalized, allow_nan=False, ensure_ascii=False).encode()
        copied = json.loads(encoded)
        if _same(normalized, copied):
            return copied
    except (TypeError, ValueError, RecursionError, OverflowError):
        pass
    raise ValueError("评测值必须是有效的 JSON，键名须为字符串")


def _read(obj, path):
    for key in path.split("."):
        if isinstance(obj, dict) and key in obj:
            obj = obj[key]
        elif isinstance(obj, list):
            if not key.isascii() or not key.isdecimal():
                return _MISSING, "数组需要从 0 开始的整数下标"
            digits = key.lstrip("0") or "0"
            if len(digits) > 19 or int(digits) >= len(obj):
                return _MISSING, f"数组下标越界，当前只有 {len(obj)} 项"
            obj = obj[int(digits)]
        else:
            return _MISSING, f"找不到字段「{key[:100]}」"
    return obj, ""


def _describe(value):
    if value is _MISSING:
        return "字段缺失"
    if value is None:
        return "空值（null）"
    if type(value) is bool:
        return "真（true）" if value else "假（false）"
    if isinstance(value, list):
        return f"数组（共 {len(value)} 项）"
    if isinstance(value, dict):
        return f"对象（共 {len(value)} 个字段）"
    if isinstance(value, str):
        text = json.dumps(value[:180], ensure_ascii=False)
    else:
        text = str(value)
    return text if len(text) <= 180 else text[:179] + "…"


def _failure(actual, op, value, inputs):
    if op == "exists":
        return "字段为 null" if actual is None else ""
    if op == "nonempty":
        if actual is None:
            return "字段为 null"
        if isinstance(actual, str) and not actual.strip():
            return "字符串为空或只有空白"
        if isinstance(actual, (list, dict)) and not actual:
            return "数组或对象为空"
        return ""
    if op == "type":
        types = {
            "string": str,
            "boolean": bool,
            "array": list,
            "object": dict,
            "integer": int,
        }
        match = _number(actual) if value == "number" else type(actual) is types[value]
        return "" if match else f"字段类型应为{_TYPES[value]}"
    if op == "eq":
        return (
            "" if _same(actual, value) else "与预期值不一致，期望 " + _describe(value)
        )
    if op == "same_input":
        expected, error = _read(inputs, value)
        if error:
            return "无法读取输入字段，" + error
        return (
            ""
            if _same(actual, expected)
            else f"与输入字段「{value[:100]}」不一致，期望 {_describe(expected)}"
        )
    if op in ("gte", "lte"):
        if not _number(actual):
            return "该字段不是有限数字"
        if op == "gte" and actual < value:
            return f"低于下限 {_describe(value)}"
        if op == "lte" and actual > value:
            return f"超过上限 {_describe(value)}"
        return ""
    if op == "count_gte":
        if not isinstance(actual, (list, str)):
            return "只有数组和字符串支持长度检查"
        return (
            ""
            if len(actual) >= value
            else f"实际长度为 {len(actual)}，小于 {_describe(value)}"
        )
    if op == "suffix":
        if not isinstance(actual, str):
            return "只有字符串支持后缀检查"
        return (
            ""
            if actual.casefold().endswith(value.casefold())
            else "后缀应为 " + _describe(value)
        )
    if op == "contains":
        if isinstance(actual, list):
            return (
                ""
                if any(_same(item, value) for item in actual)
                else "数组中没有目标元素"
            )
        if isinstance(actual, (str, dict)):
            if not isinstance(value, str):
                return "查找子串或对象键时，比较值应为字符串"
            if value in actual:
                return ""
            return "缺少目标键" if isinstance(actual, dict) else "未找到指定文本"
        return "包含检查需要字符串、数组或对象"
    raise ValueError("未知评测操作")


def evaluate(rules, inputs: dict, outputs: dict, duration: int | None):
    """Evaluate every rule in order without changing either the rules or task data."""
    rules = validate(rules)
    if not isinstance(inputs, dict) or not isinstance(outputs, dict):
        raise ValueError("输入和输出应为 JSON 对象")  # noqa: TRY004 - API validation errors use ValueError
    if duration is not None and (type(duration) is not int or duration < 0):
        raise ValueError("运行时长应为非负整数秒或空值")
    roots = {"input": inputs, "output": outputs, "run": {"duration": duration}}
    results = []
    for rule in rules:
        actual, error = _read(roots[rule["source"]], rule["path"])
        reason = error or _failure(actual, rule["op"], rule["value"], inputs)
        results.append(
            dict(rule, actual=_describe(actual), passed=not reason, reason=reason)
        )
    return results
