"""Optional synchronous Python instrumentation. The caller supplies trusted code."""

import hashlib
from contextlib import contextmanager
from copy import deepcopy


class Trace:
    """One invocation. An untouched recorder means no evidence, not zero calls."""

    def __init__(self):
        self._steps = []
        self._parent = None
        self._empty = False

    def no_calls(self):
        if self._steps:
            raise ValueError("已有步骤，不能声明零调用")
        self._empty = True

    @contextmanager
    def step(self, kind, name, **fields):
        if self._empty:
            raise ValueError("已声明零调用，不能再记录步骤")
        if fields.keys() - {"input", "table", "row"}:
            raise ValueError("步骤入参只接受 input、table 和 row")
        event = dict(
            id=str(len(self._steps) + 1),
            parent=self._parent,
            kind=kind,
            name=name,
            **deepcopy(fields),
        )
        self._steps.append(event)
        self._parent = event["id"]
        result = {}
        try:
            yield result
            if result.keys() - {"output", "row"}:
                raise ValueError("步骤返回只接受 output 和 row")
            event.update(deepcopy(result))
        finally:
            self._parent = event["parent"]

    def evidence(self):
        return {"steps": deepcopy(self._steps)} if self._steps or self._empty else {}


def _observe(dataset, invoke, *, prompt_version, prompt, model, config):
    meta = {"prompt_version": prompt_version, "model": model, "config": config}
    if any(not isinstance(v, str) or not v.strip() for v in (*meta.values(), prompt)):
        raise ValueError("提示词、版本、模型和配置标识须为非空字符串")
    cases = []
    for case in dataset["cases"]:
        trace = Trace()
        payload = case["input"]
        final = invoke(deepcopy(payload), prompt, trace)
        cases.append(
            dict(
                id=case["id"],
                input=deepcopy(payload),
                final=deepcopy(final),
                **trace.evidence(),
            )
        )
    return dict(
        dataset_id=dataset["id"],
        dataset_version=dataset["version"],
        **meta,
        prompt_hash=hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
        cases=cases,
    )


def capture(dataset, invoke, *, baseline, candidate):
    """Collect two independent runs. Errors propagate so a partial run cannot pass."""
    frozen = deepcopy(dataset)
    return {
        "dataset": frozen,
        "baseline": _observe(frozen, invoke, **baseline),
        "candidate": _observe(frozen, invoke, **candidate),
    }
