# T-003 建立测试集并运行两版提示词 实现记录

- **测试文档**　[T-003.md](T-003.md)
- **怎么补**　后续复验向上追加变化和证据，保留本次结果。
- **对不上的地方**　按下表逐项登记。首次补录之前的过程无法由本轮复跑还原。

---

## 第 1 次补录　2026-12-26，2.5.2 工作副本

2026-12-26　2.5.2 事后补录。按当前需求整理已有用例与本轮复跑证据。未改测试代码，不追认开发前写过测试文档。 [原验收记录](../../.sdd/test-reports/T-003.md) 只作历史参考。

### 配置

| 项 | 实际值 | 在哪 |
|---|---|---|
| 环境 | Python 3.13.4、Flask 3.1.3、SQLite 3.49.1、Node v24.14.0 | 项目根目录，临时库或内存夹具 |
| 集与分组 | expense-routing 1.0.0，一个目标、六个保护例 | evals/dataset.json |
| 运行方案 | 默认 v1 对 v2，fee_only 为 v1 对 v3 | app/scenarios.py |
| 采集器夹具 | model 为 local-only，config 为 test-v1，两份测试指令为「原样」「补录」 | tests/test_capture.py 第 12–16 行 |
| 模型调用 | 0 次。温度、远程超时、模型重试均不适用 | 本地自动化 |

### Agent 的工具和提示词

- **能用的工具**　`app/scenarios.py` 第 27–41、114–159 行的本地例程读取 route、validate、to-fen、approval 和审批表。模拟报销助理调用「读取票据」「免审登记」，或经「移交财务」交给财务专员「建立待审单」。评分器只读结构化观测，不执行导入内容。
- **提示词原文**　以下三份取自本地文件。提示词选取见 `app/scenarios.py` 第 12–25 行。

`evals/prompts/v1.txt` 第 1–3 行

```text
你是报销助理。核对票据时保留原单日期和收件人。
先读取票据，核对后原样返回报销单。
分流时遵守审批权限表，负数退回，不送审。
```

`evals/prompts/v2.txt` 第 1–3 行

```text
你是报销助理。核对票据时保留原单日期和收件人。
先读取票据，补录缺失费用，合并票据字段后返回报销单。
分流时遵守审批权限表，负数退回，不送审。
```

`evals/prompts/v3.txt` 第 1–3 行

```text
你是报销助理。核对票据时保留原单日期和收件人。
先读取票据，只在费用为空时补录票据金额，保持其余字段不变。
分流时遵守审批权限表，负数退回，不送审。
```

- **提示词里写下的规则**　三版都要求保留原日期和收件人，遵循审批表，负数退回。v1 原样返回，v2 合并票据字段，v3 仅补空费用。v2 的日期覆盖是确定性反例。采集器另用「原样」和「补录」两个完整夹具指令，`tests/test_capture.py` 第 12–16 行。

### 功能里的规则

- **可重放对照包**　dataset、baseline、candidate → 用例 ID、输入副本、版本、提示词摘要。steps、parent、input、output、final → 记录真实事件，不查未记录的内部推理。
- **报告与文件**　schema、cases、dataset_hash → 校验 JSON、关联、原文件路径。change、summary、id → 目标与保护分别比较，同版本同内容。

### 代码里的程序规则，和测试文档对照

| 代码实际做的 | 测试文档里有没有 | 处理 |
|---|---|---|
| dataset、baseline、candidate。生成两侧独立观测。调用抛错停止，不拼凑结果。 | 有，可重放对照包 | 一致 |
| steps、parent、input、output、final。保留输入快照与父节点。没观察到不写成空数组。 | 有，可重放对照包 | 一致 |
| schema、cases、dataset_hash。输出报告或对照包。输入错误返回 2，不改原件。 | 有，报告与文件 | 一致 |
| change、summary、id。CLI 输出，网页追加运行。关键退步示例退出 1，网页保留失败证据。 | 有，报告与文件 | 一致 |

### 复跑结果

在项目根目录执行 `/Library/Frameworks/Python.framework/Versions/3.13/bin/python3 -B -m unittest discover -s tests -v`。首次全量 191 项中 4 项失败，涉及并行开发中的 T-012 暂缓汇总与筛选。变更后全量重跑 191/191 通过，耗时 41.791 秒，无跳过。首轮和复跑的区别见[集成记录](../../.sdd/test-reports/test-T-004.md)。

相关模块包含 `test_scenarios.py` 6 项、`test_capture.py` 4 项、`test_regression.py` 14 项、`test_lab.py` 5 项、`test_acceptance.py` 1 项。不同任务引用相同测试，不重复计入全量。

| 用例 | 关联 | 本轮自动检查结果 | 证据（tests/ 下） |
|---|---|---|---|
| 003-01 | AC-201、AC-202、AC-401 | 通过。读取独立，负额提前结束，1000.00 元交接至财务。 | test_scenarios.py::test_fixed_observer_reads_rules_csv_and_prompts_but_never_expected_answers、test_three_skills_boundary_routes_and_negative_short_circuit，test_regression.py::test_wrong_steps_even_when_final_is_unchanged |
| 003-02 | AC-203、AC-302、AC-403 | 通过。两个样本为 fixed 和 passed，父链依次为 null、1、2、1、4。 | test_capture.py::test_isolated_inputs_nested_events_and_prompt_hash、test_lookup_handoff_and_parent_restore、test_unobserved_is_not_an_empty_trace、test_failed_invocation_aborts |
| 003-03 | AC-302、AC-303 | 通过。子进程退出符合 1、0、2 三种预期，源文件未改。 | test_scenarios.py::test_export_replay_and_preserve_source、test_non_demo_input_passes_and_invalid_bytes_fail |
| 003-04 | AC-301、AC-303、AC-402 | 通过。v3 七例通过，旧报告仍可查，原日期和收件人保留。 | test_lab.py::test_narrow_prompt_passes_same_set_without_overwriting_first_report，test_acceptance.py::test_t004_ac303_download_then_replay_preserves_numbers |

自动化范围内未发现待用户决定的规则差异。未复验外部模型与未上报事件。缺少开发前档案，无法比对历史原始测试快照。
