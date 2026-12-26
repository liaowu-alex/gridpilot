# T-002 按标准核验多层 Skill 与 Agent 执行证据 实现记录

- **测试文档**　[T-002.md](T-002.md)
- **怎么补**　后续复验向上追加变化和证据，保留本次结果。
- **对不上的地方**　按下表逐项登记。首次补录之前的过程无法由本轮复跑还原。

---

## 第 1 次补录　2026-12-26，2.5.2 工作副本

2026-12-26　2.5.2 事后补录。按当前需求整理已有用例与本轮复跑证据。未改测试代码，不追认开发前写过测试文档。 [原验收记录](../../.sdd/test-reports/T-002.md) 只作历史参考。

### 配置

| 项 | 实际值 | 在哪 |
|---|---|---|
| 环境 | Python 3.13.4、Flask 3.1.3、SQLite 3.49.1、Node v24.14.0 | 项目根目录，临时库或内存夹具 |
| 轨迹边界 | 每集最多 100 例、每例最多 64 步、父链最大深度 12 | app/regression.py |
| JSON 边界 | 紧凑体积 2 MiB，嵌套深度 24，节点预算 100000 | app/regression.py |
| 表格 | 0 至 99999 分走 small，从 100000 分起走 standard | evals/skills/approval/limits.csv |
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

- **提示词里写下的规则**　三版都要求保留原日期和收件人，遵循审批表，负数退回。v1 原样返回，v2 合并票据字段，v3 仅补空费用。v2 的日期覆盖是确定性反例。

### 功能里的规则

- **逐例评分**　schema、id、version、cases → 版本、唯一性和数量。id、parent、kind、name → 先父后子、类型、次数、次序、层级。table、row、input、output、final → 按约束逐项检查，不查自由语言质量。
- **基线与候选对比**　dataset_id、dataset_version、model、config、input → 版本关联、配置和同例输入。prompt_version、prompt_hash → 版本和摘要一致性。target、protect、blocked → 单例关键退步独立判断。

### 代码里的程序规则，和测试文档对照

| 代码实际做的 | 测试文档里有没有 | 处理 |
|---|---|---|
| schema、id、version、cases。关联相同用例。拒绝非法结构。 | 有，逐例评分 | 一致 |
| id、parent、kind、name。逐项对齐。非法结构拒绝，错误路径判偏差。 | 有，逐例评分 | 一致 |
| table、row、input、output、final。记录证据与位置。缺失单列，明确错误算失败。 | 有，逐例评分 | 一致 |
| dataset_id、dataset_version、model、config、input。给出 change。关联非法拒绝，可比性不足标 insufficient。 | 有，基线与候选对比 | 一致 |
| prompt_version、prompt_hash。显示差异。疑点附 warnings。 | 有，基线与候选对比 | 一致 |
| target、protect、blocked。列出修复与持续通过。关键退步阻断。 | 有，基线与候选对比 | 一致 |

### 复跑结果

在项目根目录执行 `/Library/Frameworks/Python.framework/Versions/3.13/bin/python3 -B -m unittest discover -s tests -v`。首次全量 191 项中 4 项失败，涉及并行开发中的 T-012 暂缓汇总与筛选。变更后全量重跑 191/191 通过，耗时 41.791 秒，无跳过。首轮和复跑的区别见[集成记录](../../.sdd/test-reports/test-T-004.md)。

相关模块包含 `test_regression.py` 14 项、`test_scenarios.py` 6 项。不同任务引用相同测试，不重复计入全量。

| 用例 | 关联 | 本轮自动检查结果 | 证据（tests/ 下） |
|---|---|---|---|
| 002-01 | AC-201、AC-401 | 通过。P-05 的 100000 分和 P-06 的 100001 分均待复核，P-04 为 99999 分已登记。 | test_scenarios.py::test_three_skills_boundary_routes_and_negative_short_circuit |
| 002-02 | AC-202、AC-401 | 通过。独立变异定位两处指定路径，fees 夹具的错误父链位置及输出偏差被识别。 | test_regression.py::test_wrong_steps_even_when_final_is_unchanged、test_extra_omitted_order_duplicate_and_forbidden，本文附录 |
| 002-03 | AC-203、AC-403 | 通过。缺轨迹标 missing，换模型或配置时单侧可 pass 而比较不足，输入变化定位 input.amount_yuan。 | test_regression.py::test_invalid_schema_and_association、test_invalid_depth_parent_and_id、test_replay_with_unrelated_event_ids_and_same_prompt，本文附录 |
| 002-04 | AC-402 | 通过。补回 12800 分，旧日期变为 05-05，报告阻断。 | test_scenarios.py::test_demo_keeps_the_same_total_but_blocks_the_date_regression，test_regression.py::test_fix_does_not_cancel_critical_regression |

自动化范围内未发现待用户决定的规则差异。未复验外部 Agent 自由回答及其内部推理。缺少开发前档案，无法比对历史原始测试快照。
