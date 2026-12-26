# T-010 开发、测试与生产环境隔离，主子任务与多产品公平调度 实现记录

- **测试文档**　[T-010.md](T-010.md)
- **记录方式**　此处仅记录 2.5.2 事后核对，后续复验在最上方追加差异。[逐用例报告](../../.sdd/test-reports/test-T-010.md)

## 第 1 次补录（2026-12-26，2.5.2 管理源码工作树）

2026-12-26 的 GridPilot 2.5.2 事后补录。保留[历史摘要](../../.sdd/test-reports/T-010.md)原文，未将本轮结果倒填为开发前记录。2.5 的顶部预览已由 2.5.1 的任务行展开替代。层级交互详见 T-011。2.5.2 的暂缓汇总与筛选、导出一致性由 T-012 独立验收。

### 配置

| 项 | 实际值 | 在哪 |
|---|---|---|
| 运行环境 | Python 3.13.4、Flask 3.1.3、Node v24.14.0 | 本机解释器和 Node |
| 外部依赖 | 不调用业务 Agent、模型、GPU 或计费服务，模型温度和重试不适用 | 测试夹具及本地页面 |
| 真实与本地测试 | 按开发、测试、生产排列，真实 7312、7313、7310，本地测试 7314、7311、7315 | app/__init__.py、run.py |
| 分组 | 单次拆分 1 至 100 项，展开后参数总量上限 512 KiB | app/ops.py、app/task_groups.py |
| 调度 | P1/P2/P3 权重 5/3/2。提权 300 秒，保护 900 秒。人工 1 至 4 级 | app/scheduler.py、app/dispatch.py |
| 实验 | 初始时间 1700000000，节点 A 512 个空位。任务组测试节点 2 个空位 | tests/test_scheduler.py、tests/test_task_groups.py |

### 功能里的规则

环境决定数据库、会话和节点认证。组仅做汇总，执行项独立领取。子项输入为整份覆盖，校验失败不保存本批。按节点筛选后，在可执行等级间加权轮询，同等级在产品间轮转，产品内优先保护项，再持卡、普通。只读预览用计数副本。权重、产品集合或等级变动重置轮转，单改等待窗口保留。

### 代码里的程序规则，和测试文档对照

| 代码实际做的 | 测试文档对应项 | 处理 |
|---|---|---|
| 检查默认组合、互斥参数、端口预检和环境菜单。两脚本参数为 --mode live --all 及 --mode test --all。单环境依次为 7310、7311、7312。冲突提示 7313，释放已占用的模拟套接字，未打开库。五档环境菜单有两个其他入口。 | T-010-01 / AC-901 | 一致 |
| 验证目标库和会话、请求来源、节点凭据。数据库名为 dev、test、live、demo-dev、demo、demo-prod。密钥及 Cookie 名分别有 6 个。三份同名前缀的 -accounts.txt 权限 0600，12 个初始口令各异。外来会话需登录，跨端请求及错误令牌 403，同端 200，三本地测试均 403。真实任务和变更人均属本环境。 | T-010-02 / AC-902 | 一致 |
| 校验旧库归属和重复升级后的持久数据。错误环境抛 RuntimeError，原入口为 prod 和 test。密钥、口令文件和旧任务未变化，组编号唯一，task.create 记录仍为 1 条。本地测试迁移另验个人授权。 | T-010-03 / AC-903 | 一致 |
| 验证主子双向引用、顺序及复制参数。夏日返回 G- 前缀和两条 child_ids。两项 parent_id 一致，均为 film。追加后顺序为第一张、第二张、放大。搜索命中 G-10001 并能展开四项，复制探针收到 G-10001。 | T-010-04 / AC-1001 | 一致 |
| 按子项展开输入并核对两份对象和取消前后状态。首项仅有 x，末项仅有 y。取消后排队 99、取消 1，首项内容不变。 | T-010-05 / AC-1001 | 一致 |
| 用当前轮次求平均并校验原有执行记录。前两项被领取，第三次空领。汇总为 43%，重试时 66%，旧报告被拒绝。第 2 轮完成后 100%，成功 3，其他两项快照不变。 | T-010-06 / AC-1002 | 一致 |
| 校验数量、参数总量、嵌套、授权和响应投影。异常请求前后状态相同，未残留组。越权指定节点或设卡为 403。游客 401、设计师 403，仅查看者可查但无 input、output、template，server 为空。 | T-010-07 / AC-1003 | 一致 |
| 累计 worker.claim 实际产品并逐项比较预览编号。两轮次数与预期相同，前 100 个编号与预览完全一致。无 P2 时两个 P1 交替，P3 获得 12 次。 | T-010-08 / AC-1101 | 一致 |
| 按请求节点重新筛选，预览前后深比较状态。B 的 14 项均为 fictionwick。A 领 10 个 fictionwick 和 4 个 image。空领和满载未改状态。离线预览无顺位，原因含「在线」。 | T-010-09 / AC-1101 | 一致 |
| 按入队时间核对临界秒和实际领取顺序。299 秒时新普通项领先，300 秒老项升到 2，原值仍 1。899 秒卡领先，900 秒老项先领。短窗口前 9 次为卡，第 10 次普通项先领。恢复、重试计时断言通过。 | T-010-10 / AC-1102 | 一致 |
| 检查配置权限、版本、取值、审计和下一次领取。审计显示 300→200、版本 0→1。两次错误配置为 400，重启仍为 1。调度员越权 403，管理员可设卡。另一次领取选中新 P1 的 image，原运行项快照不变。 | T-010-11 / AC-1103 | 一致 |

### 验证证据

在项目根目录运行以下回归命令。

```sh
/Library/Frameworks/Python.framework/Versions/3.13/bin/python3 -B -m unittest discover -s tests -p 'test*.py'
```

本次补录启动时的工作树共收集 189 项，47.805 秒，退出码 0。此后 T-012 的暂停状态用例另有改动，上述数字不代表最终发布总数。T-012 新测试先落地时，定向 91 项中有 3 项暂缓汇总断言失败。修复后同命令 91 项全部通过（22.431 秒），随后上面的全量回归 191 项通过（29.871 秒）。三项前后结果在[附表](../../.sdd/test-reports/test-T-010.md#关联回归)单列。

布局验证另用 `/Library/Frameworks/Python.framework/Versions/3.13/bin/python3 -B tests/test_layout.py` 的同一 `preview()` 在 `127.0.0.1:7318` 临时提供页面。无头 Chrome 使用独立临时配置，以 `--dump-dom --virtual-time-budget=9000` 读取 `#summary`，默认和 `--force-prefers-reduced-motion` 两轮各 5 档通过。布局页使用测试数据，不连接工作区。

| 用例 | 测试或交付文件 | 本轮实际结果 |
|---|---|---|
| T-010-01 | [启动工作区.command](../../启动工作区.command)、[启动测试.command](../../启动测试.command)、[tests/test_environments.py](../../tests/test_environments.py) `test_busy_port_aborts_before_migrations_and_releases_other_ports`、[tests/layout.js](../../tests/layout.js) | 两脚本参数为 --mode live --all 及 --mode test --all。单环境依次为 7310、7311、7312。冲突提示 7313，释放已占用的模拟套接字，未打开库。五档环境菜单有两个其他入口。 |
| T-010-02 | [tests/test_environments.py](../../tests/test_environments.py) `test_distinct_stores_accounts_sessions_and_demo_passwords`、[tests/test_environments.py](../../tests/test_environments.py) `test_foreign_cookie_csrf_and_cross_port_origin_are_refused`、[tests/test_environments.py](../../tests/test_environments.py) `test_credentials_jobs_and_audit_belong_to_one_live_environment` | 数据库名为 dev、test、live、demo-dev、demo、demo-prod。密钥及 Cookie 名分别有 6 个。三份同名前缀的 -accounts.txt 权限 0600，12 个初始口令各异。外来会话需登录，跨端请求及错误令牌 403，同端 200，三本地测试均 403。真实任务和变更人均属本环境。 |
| T-010-03 | [tests/test_environments.py](../../tests/test_environments.py) `test_old_db_can_only_be_upgraded_by_its_original_environment`、[tests/test_environments.py](../../tests/test_environments.py) `test_legacy_demo_upgrades_samples_once_and_preserves_local_work`、[tests/test_demo_seed.py](../../tests/test_demo_seed.py) `test_migration_preserves_individual_grants_and_existing_passwords` | 错误环境抛 RuntimeError，原入口为 prod 和 test。密钥、口令文件和旧任务未变化，组编号唯一，task.create 记录仍为 1 条。本地测试迁移另验个人授权。 |
| T-010-04 | [tests/test_dispatch.py](../../tests/test_dispatch.py) `test_group_ids_and_product_references`、[tests/test_task_groups.py](../../tests/test_task_groups.py) `test_attach_by_group_id_and_inherit_inputs`、[tests/layout.js](../../tests/layout.js) | 夏日返回 G- 前缀和两条 child_ids。两项 parent_id 一致，均为 film。追加后顺序为第一张、第二张、放大。搜索命中 G-10001 并能展开四项，复制探针收到 G-10001。 |
| T-010-05 | [tests/test_task_groups.py](../../tests/test_task_groups.py) `GroupTests`、[app/ops.py](../../app/ops.py) | 首项仅有 x，末项仅有 y。取消后排队 99、取消 1，首项内容不变。 |
| T-010-06 | [tests/test_task_groups.py](../../tests/test_task_groups.py) `test_independent_claim_progress_failure_and_retry` | 前两项被领取，第三次空领。汇总为 43%，重试时 66%，旧报告被拒绝。第 2 轮完成后 100%，成功 3，其他两项快照不变。 |
| T-010-07 | [tests/test_task_groups.py](../../tests/test_task_groups.py) `test_validation_is_atomic_including_expanded_template_size`、[tests/test_dispatch.py](../../tests/test_dispatch.py) `test_operator_and_template_user`、[tests/test_environments.py](../../tests/test_environments.py) `test_group_and_child_lookup_obey_permissions_and_demo_simulation` | 异常请求前后状态相同，未残留组。越权指定节点或设卡为 403。游客 401、设计师 403，仅查看者可查但无 input、output、template，server 为空。 |
| T-010-08 | [tests/test_scheduler.py](../../tests/test_scheduler.py) `test_100_claims_with_continuous_backlog_and_restart`、[tests/test_scheduler.py](../../tests/test_scheduler.py) `test_multiple_products_share_one_tier` | 两轮次数与预期相同，前 100 个编号与预览完全一致。无 P2 时两个 P1 交替，P3 获得 12 次。 |
| T-010-09 | [tests/test_scheduler.py](../../tests/test_scheduler.py) `test_capability_filter_does_not_consume_shared_turns`、[tests/test_scheduler.py](../../tests/test_scheduler.py) `test_empty_and_full_claims_are_side_effect_free` | B 的 14 项均为 fictionwick。A 领 10 个 fictionwick 和 4 个 image。空领和满载未改状态。离线预览无顺位，原因含「在线」。 |
| T-010-10 | [tests/test_scheduler.py](../../tests/test_scheduler.py) `test_aging_and_protection_boundaries`、[tests/test_scheduler.py](../../tests/test_scheduler.py) `test_normal_job_survives_continuous_paid_arrivals`、[tests/test_task_groups.py](../../tests/test_task_groups.py) `test_queued_edits_and_releases_reset_only_the_expected_clocks` | 299 秒时新普通项领先，300 秒老项升到 2，原值仍 1。899 秒卡领先，900 秒老项先领。短窗口前 9 次为卡，第 10 次普通项先领。恢复、重试计时断言通过。 |
| T-010-11 | [tests/test_dispatch.py](../../tests/test_dispatch.py) `test_policy_concurrency_audit_and_restart`、[tests/test_dispatch.py](../../tests/test_dispatch.py) `test_operator_and_template_user`、[app/dispatch.py](../../app/dispatch.py) `update` | 审计显示 300→200、版本 0→1。两次错误配置为 400，重启仍为 1。调度员越权 403，管理员可设卡。另一次领取选中新 P1 的 image，原运行项快照不变。 |

两份启动文件仅检查参数。命令行启动和端口冲突用替身，不拉起业务服务。六套库用临时目录。隔离性直接抽查账号、任务、令牌和变更记录，其他数据依照环境分库，未逐一复演全部业务。补充实验借用 EnvironmentTest 和 GroupTests 夹具，分别对本地测试三端发送开发节点心跳、创建 100 项并单项取消、互换产品等级再领取。没有物理隔离测试、真实 GPU 吞吐、付费或外部门户验证。当前记录对应补录时可读源码，未还原历史提交或声称比对过当年的测试文件。
