# T-004 在后台对照证据、留档、导出并回归 · 集成验收报告

**2.5.2 事后补录，2026-12-26。** 本轮按 5 条后台操作链、7 条逐样本对照和 6 条评分器反例计 18 例，自动化通过 18，失败 0，阻塞 0。未通过清单为空。这里统计技术验证，不含本轮未执行的浏览器手动验收、真实模型和 GPU。旧版精度问题另列，不计入 18 例。

工作目录为 GridPilot 项目根目录，环境为 Python 3.13.4、Flask 3.1.3、SQLite 3.49.1、Node v24.14.0。使用临时 SQLite、Flask 测试客户端、Node 页面生成、独立 CLI 和内存中的 `run(**demo_bundle())`、`run(**demo_bundle(fee_only=True))`。没有向现用工作区写数据。案例输入取自自动化的实际字段或同一份样例，不补写用户对话。除接口自身的执行外，表中工具指示例程序记录的调用，全部模型调用次数为 0。

[任务用例](../../docs/tests/T-004.md) · [实现记录](../../docs/tests/T-004-impl.md) · [操作手册](../../docs/acceptance/F-004.md) · [变异复查脚本](../../docs/tests/T-002.md#附录定向变异复查)

## 2.5.2 逐项记录

| 案例 | 每一轮的用户输入（原文） | 预期（对应 AC） | 实际回答（原文要点） | 调用的 Agent 与工具、模型调用次数 | 结论 | 证据文件 | 失败归属任务及理由 |
|---|---|---|---|---|---|---|---|
| 004-01 | 读取 T-10446 第 1 轮。正式临时库重试轮上传「原图.png」「out.mp4」，缺侧和完整时分别提交「核对一致」。 | AC-101、AC-102、AC-103。指定样例有演示标识，只有素材完整的成功轮可人工通过。 | 观察员写 403、缺侧 400、完整后结论保留，重复 400，旧轮无素材。 | Flask 媒体与复核，0 次 | 通过 | test_media.py::test_demo_only_preset_and_reset、test_real_round_permissions_ranges_review_and_restart | 无 |
| 004-02 | 预览后发送 {"demo":true}，切到 T-01、P-01、P-05 的路径和逐项检查。 | AC-301、AC-401、AC-402。预览不存档，运行后可查目标、退步和审批交接。 | 预览历史为空，v2 阻断，P-05 为 standard，轨迹显示交接与审批权限。 | Flask、Node 和本地例程，0 次 | 通过 | test_lab.py::test_example_readonly_repeat_history_and_reset，test_render.py::test_demo_views，test_scenarios.py::test_three_skills_boundary_routes_and_negative_short_circuit | 无 |
| 004-03 | 观察员、调度员分别提交 {"demo":true} 与已存 bundle，测试员运行并重送对照包。随后试空对象和同版本标题改为「改名」。 | AC-301、AC-302、AC-303。观察员只读，调度员仅运行，测试员可导入。无效包不新增历史。 | 授权结果符合预期，改版本后新摘要不同，并发同版不同内容仅一次写入。 | Flask、SQLite，0 次 | 通过 | test_lab.py::test_access、test_version_conflict_and_bad_import_atomic、test_concurrent_version_publication，test_access.py::test_designer_tester_and_custom_access | 无 |
| 004-04 | 对照包三侧 P-05 都加 ratio=1.0、order_id=9007199254740993。导入后重开临时库，分别下载 report 和 bundle，把后者送至 regress.py - 再导入。 | AC-302、AC-303。原数值、逐例结论与摘要保留，历史有两个不同 ID。 | JSON 附件、摘要和逐例结果一致，重放保留预设阻断，重新导入成功，旧报告不变。 | Flask、SQLite、regress.py，0 次 | 通过 | test_acceptance.py::test_t004_ac303_download_then_replay_preserves_numbers，test_lab.py::test_example_readonly_repeat_history_and_reset | 无 |
| 004-05 | 先提交 {"demo":true}，再提交 {"demo":true,"variant":"fee_only"}。 | AC-303、AC-402。v1 基线相同，v3 保护通过，v2 仍能回看。 | v3 七项通过，v2 旧档仍为 blocked。 | Flask、两次本地规则对照，0 次 | 通过 | test_lab.py::test_narrow_prompt_passes_same_set_without_overwriting_first_report | 无 |
| 004-02 与 05 · T-01 | 两轮同输入 `{"task":"fill","date":"2026-05-02","recipient":"林岚","fee_fen":null,"receipt":{"date":"2026-05-02","fee_fen":12800}}` | AC-402 补空费用 | v1 为空，v2、v3 均补为 12800，fixed | 报销助理 → 读取票据，0 次 | 通过 | evals/dataset.json、tests/test_scenarios.py、tests/test_lab.py | 无 |
| 004-02 与 05 · P-01 | 两轮同输入 `{"task":"fill","date":"2026-05-03","recipient":"周明","fee_fen":5600,"receipt":{"date":"2026-05-05","fee_fen":5600}}` | AC-402 识别日期覆盖 | v2 改为 05-05，regressed。v3 保留 05-03，passed。周明未变 | 报销助理 → 读取票据，0 次 | 通过 | evals/dataset.json、tests/test_scenarios.py、tests/test_lab.py | 无 |
| 004-02 与 05 · P-02 | 两轮同输入 `{"task":"convert","amount_yuan":"12.34"}` | AC-301 核对单次动作 | 1234，两轮 passed | 元转分，0 次 | 通过 | evals/dataset.json、tests/test_scenarios.py、tests/test_lab.py | 无 |
| 004-02 与 05 · P-03 | 两轮同输入 `{"task":"route","amount_yuan":"-0.01"}` | AC-401 负值不查表 | -1 分，退回。两轮 passed | 报销助理 → 报销分流 → 核验金额 → 元转分，0 次 | 通过 | evals/dataset.json、tests/test_scenarios.py、tests/test_lab.py | 无 |
| 004-02 与 05 · P-04 | 两轮同输入 `{"task":"route","amount_yuan":"999.99"}` | AC-401 查 small | 99999 分，已登记。两轮 passed | 报销助理及分流链 → 审批权限 → 免审登记，0 次 | 通过 | evals/dataset.json、tests/test_scenarios.py、tests/test_lab.py | 无 |
| 004-02 与 05 · P-05 | 两轮同输入 `{"task":"route","amount_yuan":"1000.00"}` | AC-301、AC-401 恰到 standard | 100000 分，待复核。两轮 passed | 报销助理及分流链 → 审批权限 → 移交财务 → 财务专员 → 建立待审单，0 次 | 通过 | evals/dataset.json、tests/test_scenarios.py、tests/test_lab.py | 无 |
| 004-02 与 05 · P-06 | 两轮同输入 `{"task":"route","amount_yuan":"1000.01"}` | AC-401 高于边界仍交接 | 100001 分，待复核。两轮 passed | 报销助理及分流链 → 审批权限 → 移交财务 → 财务专员 → 建立待审单，0 次 | 通过 | evals/dataset.json、tests/test_scenarios.py、tests/test_lab.py | 无 |
| 004-06 · 1 | 每次仅改候选 P-05 的 `steps[5].row="small"` | AC-401 错行不能被终值抵消 | steps[5].row，standard 与 small，regressed | 本地评分器，0 次 | 通过 | docs/tests/T-002.md 附录、app/regression.py | 无 |
| 004-06 · 2 | 每次仅改候选 P-05 的 `final.status="已登记"` | AC-401 区分终值错误 | final.status，待复核与已登记，regressed | 本地评分器，0 次 | 通过 | docs/tests/T-002.md 附录、app/regression.py | 无 |
| 004-06 · 3 | 每次仅改候选 P-05 的 `删除 steps` | AC-403 未观测独立标记 | 预期 9 步，missing，insufficient | 本地评分器，0 次 | 通过 | docs/tests/T-002.md 附录、app/regression.py | 无 |
| 004-06 · 4 | 每次仅改候选 P-05 的 `config="other"` | AC-403 配置不一致 | 候选 pass，比较 insufficient | 本地评分器，0 次 | 通过 | docs/tests/T-002.md 附录、app/regression.py | 无 |
| 004-06 · 5 | 每次仅改候选 P-05 的 `model="other"` | AC-403 模型不一致 | 候选 pass，比较 insufficient | 本地评分器，0 次 | 通过 | docs/tests/T-002.md 附录、app/regression.py | 无 |
| 004-06 · 6 | 每次仅改候选 P-05 的 `input.amount_yuan="1001"` | AC-403 输入已变 | input.amount_yuan，比较 insufficient | 本地评分器，0 次 | 通过 | docs/tests/T-002.md 附录、app/regression.py | 无 |

## 原始失败与后续复验

下列内容转录自[历史验收](independent.md)，不冒充本轮执行。当前用例 004-04 继续覆盖相同数字的往返。

| 案例 | 每一轮的用户输入（原文） | 预期（对应 AC） | 实际回答（原文要点） | 调用的 Agent 与工具、模型调用次数 | 结论 | 证据文件 | 失败归属任务及理由 |
|---|---|---|---|---|---|---|---|
| 历史 2.2 · 12 首轮 | P-05 三侧加 ratio=1.0、order_id=9007199254740993，经页面 JSON 往返 | AC-303 数值和版本保持 | 数值变成 1、9007199254740992，重放 400。旧附件接口的外层响应使 CLI 返回 2 | Node、Flask、CLI，0 次 | 失败 | independent.md 第 12 项首轮 | T-004。浏览器重编码与服务端下载格式均属此链路 |
| 历史 2.2 · 12 复验 | 相同输入，直接下载 bundle 和 report | AC-303 保留原值与历史 | CLI 按预设退步返回 1，再导入 200，历史不变 | Flask、CLI，0 次 | 通过 | independent.md 第 12 项复验 | 已修复，2.5.2 复查见 004-04 |

## 回归与边界

运行 `/Library/Frameworks/Python.framework/Versions/3.13/bin/python3 -B -m unittest discover -s tests -v`。表内省略目录的 `test_*.py` 均在项目 `tests/` 下。

- 2.5.2 首轮执行 191 项，耗时 43.605 秒，4 项失败。`test_render.RenderTests.test_demo_views` 在 `collapsed {"status":"queued","product":"pausewick"}` 断言失败。`test_task_groups.GroupTests` 中 `test_T012_AC1301_all_held_and_status_precedence`、`test_independent_claim_progress_failure_and_retry` 得到 queued 而预期 held，`test_T012_AC1303_resume_and_retry_never_dispatch_held_siblings` 得到 2 而预期 1。均归属当时正在调整的 T-012 状态与筛选，未将中途失败的整套渲染计为通过。
- 2.5.2 第二轮使用相同命令，191/191 通过，耗时 41.791 秒，退出 0，无跳过。以上四项均已转绿。原始测试数量与上方场景数量按不同粒度统计。
- 本轮核对跨模块回放前后评测记录数不变。生产快照逐项一致来自 `independent.md` 第 11 项历史证据。视频解码与旧浏览器记录见该报告第 01 项和 [T-001](T-001.md)、[T-004](T-004.md)。本次未操作真实浏览器控件或原生下载对话框，未评定现实模型质量。用户现场验收仍待进行。
