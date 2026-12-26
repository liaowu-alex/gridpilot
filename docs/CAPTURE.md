# 直接采集 Python Agent 的两版轨迹

如果已有同步 Python 调用函数，可以让[采集器](../evals/capture.py)逐例调用它，自动分配步骤 ID、跟踪父子关系、计算提示词摘要并生成对照包。只用标准库。代码由开发者在本地显式传入，网页和 CLI 只接收 JSON。

## 先跑一个本地函数

将下列代码保存为项目根目录下的 `capture_local.py`。这里从示例取出两条回填用例，给子集一个新名称。函数在内存里读取模拟票据，候选只填空费用，不会连接外部服务或模型。

```python
import json
from pathlib import Path
from evals.capture import capture

dataset = json.loads(Path("evals/dataset.json").read_text(encoding="utf-8"))
dataset["id"] = "receipt-fill"
dataset["cases"] = [c for c in dataset["cases"] if c["input"]["task"] == "fill"]

def invoke(data, prompt, trace):
    with trace.step("agent", "报销助理") as agent:
        with trace.step("tool", "读取票据") as tool:
            receipt = data["receipt"]
            tool["output"] = receipt
        form = {k: data[k] for k in ("date", "recipient", "fee_fen")}
        if prompt == "只补空费用" and form["fee_fen"] is None:
            form["fee_fen"] = receipt["fee_fen"]
        agent["output"] = form
        return form

common = {"model": "local-demo", "config": "receipt-tools-v1"}
bundle = capture(
    dataset, invoke,
    baseline={**common, "prompt_version": "v1", "prompt": "原样返回"},
    candidate={**common, "prompt_version": "v2", "prompt": "只补空费用"},
)
with open("captured.json", "x", encoding="utf-8") as out:
    json.dump(bundle, out, ensure_ascii=False)
```

在项目根目录运行以下命令。输出文件需使用新名称。

```sh
python3 capture_local.py
python3 regress.py captured.json -o captured-report.json
```

预期退出码为 0。T-01 从失败变成通过，P-01 保留原日期和收件人，两版均通过该保护项。也可以在「回归测试 → 导入轨迹」中选择 `captured.json`。

## 换成自己的调用

- 先按[构建指南](EVALS.md)写独立的期望。采集器先跑基线再跑候选，每例只传业务输入的深拷贝、该侧提示词全文和一个新记录器。让自己的 `invoke` 真正使用传入的提示词，并返回完整终值。两侧间清空共享会话与缓存。该版本只支持顺序同步执行，未捕获异常会中断采集。
- 在实际调用点套上 `with trace.step(kind, name, input=实际入参) as node:`。在块内写 `node["output"] = 实际返回值`，嵌套块自动记录父子关系。查表用 `trace.step("table", "审批权限", table=表路径)`，查到后写 `node["row"] = 实际行键`。交接用 `trace.step("handoff", "移交财务", input=实际移交对象)`，在块内记录接收方 Agent。
- **未埋点的调用不可见。** 完全没记录步骤会省略 `steps`，评分时标记缺证据。只有确认本例没有调用时才写 `trace.no_calls()`，这将记录空数组，预期的调用会被判漏调。已有部分步骤时，评分器将它们视作完整轨迹，请确保埋点齐全。
- 填写实际模型名、配置标识和提示词版本。包内只保存传入提示词的 SHA-256 摘要和版本，采集器无法确认底层模型最终收到的内容。输入、步骤与终值会进入报告，须先脱敏，勿记录密钥。更多字段和限制见[数据协议](regression-schema.md)。
