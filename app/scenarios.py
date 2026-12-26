"""Offline demo runner. Only case IDs and inputs cross into the recorder."""

import csv
import hashlib
import io
import json
from copy import deepcopy
from decimal import Decimal, InvalidOperation
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "evals"
PROMPTS = {"baseline": "v1", "candidate": "v2"}
TABLE = "skills/approval/limits.csv"


def _versions(fee_only):
    return PROMPTS | {"candidate": "v3"} if fee_only else PROMPTS


def demo_prompt_texts(*, fee_only=False):
    return {
        side: (ROOT / "prompts" / f"{version}.txt").read_text(encoding="utf-8")
        for side, version in _versions(fee_only).items()
    }


def _load_rules():
    """Read the four bundled skills and their one allowed table, never user paths."""
    digest = hashlib.sha256()
    rules = {}
    for key in ("route", "validate", "to-fen", "approval"):
        text = (ROOT / "skills" / key / "SKILL.md").read_text(encoding="utf-8")
        digest.update(text.encode())
        # The bundled headers use only simple, single-line key/value pairs.
        _, header, _ = text.split("---", 2)
        rules[key] = dict(line.split(": ", 1) for line in header.strip().splitlines())
    if rules["approval"]["table"] != TABLE:
        raise ValueError("本地测试仅支持项目自带的审批权限表")
    table = (ROOT / TABLE).read_text(encoding="utf-8")
    digest.update(table.encode())
    rows = list(csv.DictReader(io.StringIO(table)))
    return rules, rows, f"demo-v1/{digest.hexdigest()}"


class _Recorder:
    """Record call order on entry and attach the returned value on exit."""

    def __init__(self, rules, rows, prompt):
        self.rules = rules
        self.rows = rows
        self.prompt = prompt
        self.steps = []

    def start(self, kind, name, parent=None, **fields):
        step = {
            "id": str(len(self.steps) + 1),
            "parent": parent["id"] if parent else None,
            "kind": kind,
            "name": name,
            **deepcopy(fields),
        }
        self.steps.append(step)
        return step

    @staticmethod
    def finish(step, result):
        step["output"] = deepcopy(result)
        return result

    def convert(self, amount, parent=None):
        rule = self.rules["to-fen"]
        step = self.start("skill", rule["name"], parent, input=amount)
        try:
            fen = Decimal(amount) * int(rule["factor"])
        except InvalidOperation as exc:
            raise ValueError("测试金额格式无效") from exc
        if not fen.is_finite() or fen != fen.to_integral_value():
            raise ValueError("测试金额需精确到分")
        return self.finish(step, int(fen))

    def validate(self, amount, parent):
        rule = self.rules["validate"]
        step = self.start("skill", rule["name"], parent)
        fen = self.convert(amount, step)
        return self.finish(step, {"fen": fen, "valid": fen >= int(rule["minimum_fen"])})

    def lookup(self, fen, parent):
        rule = self.rules["approval"]
        step = self.start("skill", rule["name"], parent)
        query = self.start(
            "table", rule["lookup"], step, table=rule["table"], input=fen
        )
        matches = [
            row
            for row in self.rows
            if int(row["minimum_fen"]) <= fen
            and (not row["maximum_fen"] or fen <= int(row["maximum_fen"]))
        ]
        if len(matches) != 1:
            raise ValueError("审批权限表应恰好命中一行")
        row = matches[0]
        query["row"] = row["row"]
        action = self.finish(query, row["action"])
        return self.finish(step, action)

    def route(self, amount, parent):
        rule = self.rules["route"]
        step = self.start("skill", rule["name"], parent)
        check = self.validate(amount, step)
        fen = check["fen"]
        action = self.lookup(fen, step) if check["valid"] else rule["reject"]
        return self.finish(step, {"fen": fen, "action": action})

    def create_record(self, name, fen, agent):
        tool = self.start("tool", name, agent, input=fen)
        status = {"建立待审单": "待复核", "免审登记": "已登记"}[name]
        return self.finish(tool, {"fen": fen, "status": status})

    def finance(self, request, parent):
        agent = self.start("agent", "财务专员", parent)
        result = self.create_record("建立待审单", request["fen"], agent)
        return self.finish(agent, result)

    def submit(self, amount, agent):
        route = self.route(amount, agent)
        if route["action"] == "复核":
            request = {"to": "财务专员", "fen": route["fen"]}
            transfer = self.start("handoff", "移交财务", agent, input=request)
            return self.finish(transfer, self.finance(request, transfer))
        if route["action"] == "免审":
            return self.create_record("免审登记", route["fen"], agent)
        return {"fen": route["fen"], "status": route["action"]}

    def fill(self, payload, agent):
        tool = self.start("tool", "读取票据", agent)
        receipt = self.finish(tool, deepcopy(payload["receipt"]))
        form = {key: payload[key] for key in ("date", "recipient", "fee_fen")}
        # Deliberately over-broad interpretation of v2 for this regression demo.
        if "合并票据字段" in self.prompt:
            form.update(receipt)
        elif "只在费用为空时补录票据金额" in self.prompt:
            if form["fee_fen"] is None:
                form["fee_fen"] = receipt["fee_fen"]
        elif "原样返回报销单" not in self.prompt:
            raise ValueError("测试流程无法识别该回填规则")
        return form

    def execute(self, payload):
        task = payload["task"]
        if task == "convert":
            return self.convert(payload["amount_yuan"])
        agent = self.start("agent", "报销助理")
        if task == "fill":
            result = self.fill(payload, agent)
        elif task == "route":
            result = self.submit(payload["amount_yuan"], agent)
        else:
            raise ValueError("未知的测试任务")
        return self.finish(agent, result)


def demo_bundle(*, fee_only=False):
    """Run the fixed local implementation twice. No LLM or external tool calls."""
    dataset = json.loads((ROOT / "dataset.json").read_text(encoding="utf-8"))
    rules, rows, config = _load_rules()
    bundle = {"dataset": dataset}
    for side, prompt in demo_prompt_texts(fee_only=fee_only).items():
        cases = []
        for case in dataset["cases"]:
            payload = deepcopy(case["input"])
            recorder = _Recorder(rules, rows, prompt)
            final = recorder.execute(payload)
            cases.append(
                {
                    "id": case["id"],
                    "input": payload,
                    "steps": recorder.steps,
                    "final": final,
                }
            )
        bundle[side] = {
            "dataset_id": dataset["id"],
            "dataset_version": dataset["version"],
            "prompt_version": _versions(fee_only)[side],
            "prompt_hash": hashlib.sha256(prompt.encode()).hexdigest(),
            "model": "本地规则测试（未调用模型）",
            "config": config,
            "cases": cases,
        }
    return bundle
