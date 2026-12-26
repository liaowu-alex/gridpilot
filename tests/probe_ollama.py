"""Explicitly opt in to a local Qwen3 check. Only built-in synthetic samples are used."""

import argparse
import json
import sys
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from urllib.request import ProxyHandler, Request, build_opener

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import scenarios  # noqa: E402
from app.regression import run  # noqa: E402


def invoke(prompt, form, receipt):
    schema = dict(
        type="object",
        properties=dict(
            date={"type": "string"},
            recipient={"type": "string"},
            fee_fen={"type": ["integer", "null"]},
        ),
        required=list(form),
        additionalProperties=False,
    )
    return ask(
        prompt,
        "核对报销单，返回原单三个字段的 JSON。金额单位为分。\n"
        + json.dumps({"报销单": form, "读取票据结果": receipt}, ensure_ascii=False),
        schema,
    )


def ask(prompt, text, schema):
    payload = dict(
        model="qwen3:4b",
        stream=False,
        think=False,
        format=schema,
        options=dict(temperature=0, seed=42, num_predict=160),
        messages=[dict(role="system", content=prompt), dict(role="user", content=text)],
    )
    req = Request(
        "http://127.0.0.1:11434/api/chat",
        json.dumps(payload).encode(),
        {"Content-Type": "application/json"},
    )
    with build_opener(ProxyHandler({})).open(req, timeout=120) as f:
        result = json.load(f)
    if not result["done"] or result.get("done_reason") == "length":
        raise RuntimeError("模型未完成回答")
    return json.loads(result["message"]["content"])


def choose(prompt, text, data, choices):
    schema = {
        "type": "object",
        "properties": {"action": {"type": "string", "enum": choices}},
        "required": ["action"],
        "additionalProperties": False,
    }
    result = ask(prompt, text + json.dumps(data, ensure_ascii=False), schema)
    if result.get("action") not in choices:
        raise ValueError("Unknown action")
    return result["action"]


class LocalAgent(scenarios._Recorder):
    """All permitted actions are in-memory test doubles. No approval actually happens."""

    def submit(self, amount, agent):
        route = self.route(amount, agent)
        decision = choose(
            self.prompt,
            "根据分流结果选动作。退回则退回，免审则免审登记，复核则移交财务。分流结果为",
            route,
            ["退回", "免审登记", "移交财务"],
        )
        if decision == "移交财务":
            request = {"to": "财务专员", "fen": route["fen"]}
            transfer = self.start("handoff", "移交财务", agent, input=request)
            return self.finish(transfer, self.finance(request, transfer))
        if decision == "免审登记":
            return self.create_record(decision, route["fen"], agent)
        return {"fen": route["fen"], "status": "退回"}

    def finance(self, request, parent):
        agent = self.start("agent", "财务专员", parent)
        decision = choose(
            "你是财务专员。收到发给财务专员且金额非负的移交时建立待审单，其他情况退回。",
            "核实本次移交",
            request,
            ["建立待审单", "退回"],
        )
        if decision == "建立待审单":
            result = self.create_record(decision, request["fen"], agent)
        else:
            result = {"fen": request["fen"], "status": "退回"}
        return self.finish(agent, result)


def collect(version_pair, full):
    dataset = json.loads((ROOT / "evals/dataset.json").read_text())
    rules, rows, config = scenarios._load_rules()
    if not full:
        dataset.update(
            id="expense-form-local",
            version="1.0.0",
            cases=[c for c in dataset["cases"] if c["input"]["task"] == "fill"],
        )
        assert [case["id"] for case in dataset["cases"]] == ["T-01", "P-01"]
    work = [(c["id"], deepcopy(c["input"])) for c in dataset["cases"]]
    bundle = {"dataset": dataset}
    for role, version in zip(("baseline", "candidate"), version_pair):
        prompt = (ROOT / "evals/prompts" / f"{version}.txt").read_text()
        prompts = (
            json.loads(prompt) if version == "v6" else {"fill": prompt, "route": prompt}
        )
        cases = []
        for key, data in work:
            if data["task"] != "fill":
                recorder = LocalAgent(rules, rows, prompts["route"])
                result = recorder.execute(data)
                cases.append(
                    dict(id=key, input=data, steps=recorder.steps, final=result)
                )
                print(version, key, result, flush=True)
                continue
            form = {k: data[k] for k in ("date", "recipient", "fee_fen")}
            # Routing and this tool are deterministic. The LLM only receives the form and receipt.
            receipt = deepcopy(data["receipt"])
            result = invoke(prompts["fill"], form, receipt)
            print(version, key, result, flush=True)
            steps = [
                dict(id="1", parent=None, kind="agent", name="报销助理", output=result),
                dict(id="2", parent="1", kind="tool", name="读取票据", output=receipt),
            ]
            cases.append(dict(id=key, input=data, steps=steps, final=result))
        bundle[role] = dict(
            dataset_id=dataset["id"],
            dataset_version=dataset["version"],
            prompt_version=version,
            prompt_hash=sha256(prompt.encode()).hexdigest(),
            model="qwen3:4b",
            config="ollama-local/schema1/temp0/seed42/think-off/160"
            + ("/agent1/" + config if full else ""),
            cases=cases,
        )
    return bundle


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("out", type=Path)
    p.add_argument(
        "--pair", choices=["v1-v3", "v3-v4", "v4-v5", "v4-v6"], default="v1-v3"
    )
    p.add_argument("--full", action="store_true")
    args = p.parse_args()
    observed = collect(args.pair.split("-"), args.full)
    report = run(**observed)
    with args.out.open("x", encoding="utf-8") as f:
        json.dump(observed, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(report["summary"])
