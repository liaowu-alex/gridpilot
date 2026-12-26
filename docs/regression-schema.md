# 回归数据协议 v1

`app.regression.validate_dataset(dataset)` 校验并返回数据集。`app.regression.run(dataset, baseline, candidate)` 接收解析后的 JSON 对象并返回可序列化的报告。二者遇到结构错误抛出 `ValueError`，业务偏差和证据不足写入报告。评分函数不访问文件、数据库或网络，不执行包里的代码。

## 最小输入示例

下面比较一次补费用操作。基线误改了日期，候选保留了原日期。三个成员合成一个 JSON 文件，可分别由用例作者和两次实际执行生成。示例中的摘要是占位标识，真实运行请记录实际系统提示词的内容摘要（建议 SHA-256）和独立执行证据，先对输入、输出脱敏。

```json
{
  "dataset": {
    "schema": 1,
    "id": "billing",
    "version": "1",
    "cases": [{
      "id": "keep-date",
      "title": "补费用时保留日期",
      "group": "protect",
      "critical": true,
      "input": {"date": "12-21", "amount": 5},
      "steps": [{"id": "a", "parent": null, "kind": "agent", "name": "billing"}],
      "forbid": ["send-mail"],
      "preserve": ["date"],
      "final": {"date": "12-21", "fee": 5}
    }]
  },
  "baseline": {
    "dataset_id": "billing", "dataset_version": "1",
    "prompt_version": "old", "prompt_hash": "demo-old", "model": "demo", "config": "v1",
    "cases": [{
      "id": "keep-date",
      "input": {"date": "12-21", "amount": 5},
      "steps": [{"id": "evt-1", "parent": null, "kind": "agent", "name": "billing"}],
      "final": {"date": "12-22", "fee": 5}
    }]
  },
  "candidate": {
    "dataset_id": "billing", "dataset_version": "1",
    "prompt_version": "new", "prompt_hash": "demo-new", "model": "demo", "config": "v1",
    "cases": [{
      "id": "keep-date",
      "input": {"date": "12-21", "amount": 5},
      "steps": [{"id": "run-2", "parent": null, "kind": "agent", "name": "billing"}],
      "final": {"date": "12-21", "fee": 5}
    }]
  }
}
```

## 用例与观测

- 测试集固定 `schema: 1`，用 `id`、`version` 标明数据和标准版本。改动任一输入、规则或样本后更新版本。用例 `id` 在集合内唯一。`title` 为名称，`group` 可取目标集 `target` 或保护集 `protect`，`critical` 是布尔值。每个分支和临界值各写一条用例，`input` 必须是对象。
- `steps` 按调用开始顺序排列。每个步骤都必需且位置固定，额外执行、漏调、重复、错序和错层均判失败。每步的 `id` 只需在本次轨迹内唯一，`parent` 可以为 `null`（根）或本次更早的步骤 ID。两侧 ID 可不同。按 `kind` 和 `name` 及同名出现次序定位，再核对调用顺序及父引用。
- `kind` 可取 `skill`、`agent`、`tool`、`table`、`handoff`。`name` 是实际标识。查表步骤要指定 `table` 路径和 `row` 行标识（字符串或非负整数）。交接步骤用 `name` 标识接收方或路由，`input` 指定实际传递内容。可用父节点指向发起方，再在交接节点下记录接收方执行。其他步骤可选填 `input`。任一步骤均可选填 `output` 核对中间结果。评分器只比较实际记录的表路径、行和内容，独立运行器负责真实读取及记录。
- `final` 指定完整期望终值。步骤输入、输出和终值可用任意 JSON，按全值比较，对象忽略键顺序，数组顺序敏感，布尔值和数字有别。`preserve` 是可选的顶层字段名数组，每项必须同时存在于输入及期望终值且值一致，实测终值删改字段均判失败。`forbid` 是可选的禁止调用名称数组，跨层、跨类型生效，不能与必经步骤重名。
- 两侧分别提供同一数据集的 `dataset_id`、`dataset_version`，记录 `prompt_version`、`prompt_hash`、`model`、`config`。除提示词外的温度、工具、运行器等条件应纳入 `config` 标识。用例按 ID 关联，顺序不限。未知或重复 ID、错版本、未知字段和非法父链直接拒绝。
- 某侧完全没有证据时用 `null`，也可以在该侧 `cases` 省略未跑用例。单例的 `input`、`steps`、`final` 及每步受检的输入、输出、表路径或行号，未记录时省略相应键。缺少证据会标成 `missing`。明确记录的 `steps: []` 表示确实没有调用。已提供完整产物但其中缺字段属于偏差。`final: null` 是明确提交的空值。严禁依据期望反填观测。
- 标识、版本、名称、摘要、路径等协议文本是 1 至 256 个字符的字符串，首尾无空白，不含控制字符。每套最多 100 例，每例最多 64 步、父链深度 12 层，单侧总计至多 1024 步。每例禁止项和保留项分别限 32 条且不重复。紧凑 UTF-8 JSON 包上限 2 MiB，最多 24 层、100000 个值，数字须有限。

## 报告与结论

- `dataset`、`baseline`、`candidate` 保留各自除 `cases` 外的元数据，缺侧则为 `null`。`cases` 保留完整用例并增加 `baseline`、`candidate`、`change`。两侧分别给出实际 `input`、`steps`、`final`、`status`、`checks`。检查项含 `path`、`label`、`status`、`expected`、`actual`，数组下标从 0 开始。用检查项的 `missing` 标识区分未记录与显式空值。
- `status` 取 `pass`、`fail`、`missing`。已确认的偏差保留失败结论，其他缺失证据仍单独展示。缺侧、缺整例、实际输入不符、模型或配置变化均不可直接比较。提示词版本和摘要单独比较，摘要是否确为所用提示词需由上游保证。
- `summary.target` 和 `summary.protect` 分别统计 `change` 的五种值。新修复为 `fixed`，原有退步为 `regressed`，持续失败为 `failed`，持续通过为 `passed`，证据不足或不可比为 `insufficient`。`summary.total` 为用例总数，`summary.blocked` 表示关键退步阻断。报告提供中文 `recommendation`、`reasons` 和 `warnings`。未阻断不等于可以发布，仍应结合证据缺口和其他失败做判断。
- 时间、发起者、来源和运行标识由调用端随报告另记。上报内容只能证明记录到的行为。示例不调用模型，也不能证明某个提示词在生产环境安全。
