# T-004 在后台对照证据、留档、导出并回归 实现记录

- **测试文档**　[T-004.md](T-004.md)
- **怎么补**　后续复验向上追加变化和证据，保留本次结果。
- **对不上的地方**　按下表逐项登记。首次补录之前的过程无法由本轮复跑还原。

---

## 第 1 次补录　2026-12-26，2.5.2 工作副本

2026-12-26　2.5.2 事后补录。按当前需求整理已有用例与本轮复跑证据。未改测试代码，不追认开发前写过测试文档。 [原验收记录](../../.sdd/test-reports/T-004.md) 只作历史参考。

### 配置

| 项 | 实际值 | 在哪 |
|---|---|---|
| 环境 | Python 3.13.4、Flask 3.1.3、SQLite 3.49.1、Node v24.14.0 | 项目根目录，临时库或内存夹具 |
| 接口上限 | 请求 4 MiB，紧凑包 2 MiB，存档 16 MiB | app/__init__.py、app/regression.py、app/lab.py |
| 附件重放 | CLI 限时 15 秒，Node 渲染限时 12 秒 | tests/test_acceptance.py、tests/test_render.py |
| 历史 | 单页最多 50 项，预览不入库 | app/lab.py |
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

- **复核与预览**　task、attempt、input、output → API-001 至 API-003 的记录、权限和单次决策。demo、variant → lab.run，缺省或 fee_only。
- **运行档案**　dataset、baseline、candidate → lab.import、大小、版本、关联、比较条件。id、report、bundle、dataset_hash → 历史按 lab.read 鉴权，原始文件取已存档内容。download → 有效附件种类，不查外部模型实际推理。

### 代码里的程序规则，和测试文档对照

| 代码实际做的 | 测试文档里有没有 | 处理 |
|---|---|---|
| task、attempt、input、output。按轮次读写。缺侧不通过，不替换。 | 有，复核与预览 | 一致 |
| demo、variant。生成两版观测。未知 variant 返回 400。 | 有，复核与预览 | 一致 |
| dataset、baseline、candidate。按来源单独保存。越权 403，非法或版本冲突 400。 | 有，运行档案 | 一致 |
| id、report、bundle、dataset_hash。重复运行新 ID。旧版不覆盖。 | 有，运行档案 | 一致 |
| download。发送原始 JSON 附件。无权下载不返回内容。 | 有，运行档案 | 一致 |

### 复跑结果

在项目根目录执行 `/Library/Frameworks/Python.framework/Versions/3.13/bin/python3 -B -m unittest discover -s tests -v`。首次全量 191 项中 4 项失败，涉及并行开发中的 T-012 暂缓汇总与筛选。变更后全量重跑 191/191 通过，耗时 41.791 秒，无跳过。首轮和复跑的区别见[集成记录](../../.sdd/test-reports/test-T-004.md)。

相关模块包含 `test_media.py` 9 项、`test_quality_flow.py` 11 项、`test_lab.py` 5 项、`test_acceptance.py` 1 项、`test_regression.py` 14 项、`test_scenarios.py` 6 项、`test_capture.py` 4 项、`test_access.py` 12 项、`test_render.py` 2 项。不同任务引用相同测试，不重复计入全量。

| 用例 | 关联 | 本轮自动检查结果 | 证据（tests/ 下） |
|---|---|---|---|
| 004-01 | AC-101、AC-102、AC-103 | 通过。观察员写 403、缺侧 400、完整后结论保留，重复 400，旧轮无素材。 | test_media.py::test_demo_only_preset_and_reset、test_real_round_permissions_ranges_review_and_restart |
| 004-02 | AC-301、AC-401、AC-402 | 通过。预览历史为空，v2 阻断，P-05 为 standard，轨迹显示交接与审批权限。 | test_lab.py::test_example_readonly_repeat_history_and_reset，test_render.py::test_demo_views，test_scenarios.py::test_three_skills_boundary_routes_and_negative_short_circuit |
| 004-03 | AC-301、AC-302、AC-303 | 通过。授权结果符合预期，改版本后新摘要不同，并发同版不同内容仅一次写入。 | test_lab.py::test_access、test_version_conflict_and_bad_import_atomic、test_concurrent_version_publication，test_access.py::test_designer_tester_and_custom_access |
| 004-04 | AC-302、AC-303 | 通过。JSON 附件、摘要和逐例结果一致，重放保留预设阻断，重新导入成功，旧报告不变。 | test_acceptance.py::test_t004_ac303_download_then_replay_preserves_numbers，test_lab.py::test_example_readonly_repeat_history_and_reset |
| 004-05 | AC-303、AC-402 | 通过。v3 七项通过，v2 旧档仍为 blocked。 | test_lab.py::test_narrow_prompt_passes_same_set_without_overwriting_first_report |
| 004-06 | AC-401、AC-403 | 通过。两处错误各有指向，另四种均标证据不足。此项直接调用评分器。 | test_regression.py::test_input_or_config_change_is_not_a_prompt_regression、test_evidence_missing_vs_observed_null，T-002 附录 |

自动化范围内未发现待用户决定的规则差异。未复验浏览器原生播放、下载交互和真实模型输出。缺少开发前档案，无法比对历史原始测试快照。
