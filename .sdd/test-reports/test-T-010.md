# T-010 开发、测试与生产环境隔离，主子任务与多产品公平调度 集成验收报告

本轮按下表归并为 11 个案例，通过 11，失败 0，阻塞 0。未通过案例清单为空。结论限本次自动检查，人工验收待验证。

## 版本及方法

2026-12-26 在 GridPilot 2.5.2 管理源码事后补录。见[测试文档](../../docs/tests/T-010.md)、[实现记录](../../docs/tests/T-010-impl.md)及[原摘要](T-010.md)。2.5 的顶部预览已由 2.5.1 的任务行展开替代。层级交互详见 T-011。2.5.2 的暂缓汇总与筛选、导出一致性由 T-012 独立验收。没有用户对话输入，表内按请求字段或页面操作顺序还原测试输入，凭据值不记录。一次场景可对应多个测试方法。

在项目根目录运行以下回归命令。

```sh
/Library/Frameworks/Python.framework/Versions/3.13/bin/python3 -B -m unittest discover -s tests -p 'test*.py'
```

本次补录启动时的工作树共收集 189 项，47.805 秒，退出码 0。此后 T-012 的暂停状态用例另有改动，上述数字不代表最终发布总数。T-012 新测试先落地时，定向 91 项中有 3 项暂缓汇总断言失败。修复后同命令 91 项全部通过（22.431 秒），随后上面的全量回归 191 项通过（29.871 秒）。三项前后结果在[附表](../../.sdd/test-reports/test-T-010.md#关联回归)单列。

布局验证另用 `/Library/Frameworks/Python.framework/Versions/3.13/bin/python3 -B tests/test_layout.py` 的同一 `preview()` 在 `127.0.0.1:7318` 临时提供页面。无头 Chrome 使用独立临时配置，以 `--dump-dom --virtual-time-budget=9000` 读取 `#summary`，默认和 `--force-prefers-reduced-motion` 两轮各 5 档通过。布局页使用测试数据，不连接工作区。

## 第 1 轮补录的逐例结果

| 案例 | 每一轮的用户输入（原文） | 预期（对应 AC） | 实际回答（原文要点） | 调用的 Agent 与工具、模型调用次数 | 结论 | 证据文件 | 失败归属任务及理由 |
|---|---|---|---|---|---|---|---|
| T-010-01 认清入口与端口 | 查看启动工作区.command 和启动演示.command 的 run.py 参数，分别解析默认、--mode demo、--env dev。在模拟 7313 忙碌时尝试 --all。点击顶栏环境名称。 | AC-901 两脚本各自用 --all。登录页标明环境，顶栏只列同模式三入口。端口冲突指出端口并在升级前退出。 | 两脚本参数为 --mode live --all 及 --mode demo --all。单环境依次为 7310、7311、7312。冲突提示 7313，释放已占用的模拟套接字，未打开库。五档环境菜单有两个其他入口。 | 静态阅读、模拟 CLI、Chrome，业务 Agent 0，模型 0 次 | 通过 | [启动工作区.command](../../启动工作区.command)、[启动演示.command](../../启动演示.command)、[tests/test_environments.py](../../tests/test_environments.py) `test_busy_port_aborts_before_migrations_and_releases_other_ports`、[tests/layout.js](../../tests/layout.js) | 无 |
| T-010-02 隔离账号和令牌 | 在真实和演示下分别初始化 dev、test、prod。向生产端递交开发会话、CSRF 和开发来源请求，交叉发送各真实节点心跳。再向三个演示端发送真实开发节点心跳。 | AC-902 六套库各自保存账号和业务，演示口令文件互不相同，其他环境凭据不能使用。 | 数据库名为 dev、test、live、demo-dev、demo、demo-prod。密钥及 Cookie 名分别有 6 个。三份同名前缀的 -accounts.txt 权限 0600，12 个初始口令各异。外来会话需登录，跨端请求及错误令牌 403，同端 200，三演示均 403。真实任务和变更人均属本环境。 | Flask、临时 SQLite、补充心跳，业务 Agent 0，模型 0 次 | 通过 | [tests/test_environments.py](../../tests/test_environments.py) `test_distinct_stores_accounts_sessions_and_demo_passwords`、[tests/test_environments.py](../../tests/test_environments.py) `test_foreign_cookie_csrf_and_cross_port_origin_are_refused`、[tests/test_environments.py](../../tests/test_environments.py) `test_credentials_jobs_and_audit_belong_to_one_live_environment` | 无 |
| T-010-03 旧库升级与幂等 | 用无环境标记的 live、demo 夹具先尝试 dev，再回到原入口。演示加入暂缓任务「保留」，去掉分组和策略字段后连续启动两次。 | AC-903 仅原入口能升级。旧账号授权、已有任务和记录保留，示例组无重复。 | 错误环境抛 RuntimeError，原入口为 prod 和 test。密钥、口令文件和旧任务未变化，组编号唯一，task.create 记录仍为 1 条。演示迁移另验个人授权。 | Flask、临时 SQLite，业务 Agent 0，模型 0 次 | 通过 | [tests/test_environments.py](../../tests/test_environments.py) `test_old_db_can_only_be_upgraded_by_its_original_environment`、[tests/test_environments.py](../../tests/test_environments.py) `test_legacy_demo_upgrades_samples_once_and_preserves_local_work`、[tests/test_demo_seed.py](../../tests/test_demo_seed.py) `test_migration_preserves_individual_grants_and_existing_passwords` | 无 |
| T-010-04 建组、追加和按编号查询 | 给 film 产品创建 draw 主任务「夏日」，子项「片头」「片尾」。逐个访问 GET /api/tasks/编号。另向「海报组」两项后追加「放大」。在演示页搜索 T-10468 并展开主任务、复制编号。 | AC-1001 主编号可查摘要，子编号可查归属。新项排在末尾，可搜索和复制。 | 夏日返回 G- 前缀和两条 child_ids。两项 parent_id 一致，均为 film。追加后顺序为第一张、第二张、放大。搜索命中 G-10001 并能展开四项，复制探针收到 G-10001。 | Flask、内存操作、Chrome 复制替身，业务 Agent 0，模型 0 次 | 通过 | [tests/test_dispatch.py](../../tests/test_dispatch.py) `test_group_ids_and_product_references`、[tests/test_task_groups.py](../../tests/test_task_groups.py) `test_attach_by_group_id_and_inherit_inputs`、[tests/layout.js](../../tests/layout.js) | 无 |
| T-010-05 拆分上限与整份输入 | 在 GroupTests 建立 txt2img「图册」100 项，公共 input 为 {"x":1}，图100 使用 {"y":2}。记录首项后仅取消末项。 | AC-1001 100 项成功，单项完整覆盖公共输入。取消末项不改首项。 | 首项仅有 x，末项仅有 y。取消后排队 99、取消 1，首项内容不变。 | Python 夹具补充实验，业务 Agent 0，模型 0 次 | 通过 | [tests/test_task_groups.py](../../tests/test_task_groups.py) `GroupTests`、[app/ops.py](../../app/ops.py) | 无 |
| T-010-06 领取、上报和重试 | 提交「旅行套图」的雪山、河谷、森林，森林先暂缓。领取前两项，分别报告运行 29% 和成功。雪山失败后放行森林并完成。仅重试雪山，先后提交第 1、2 轮成功。 | AC-1002 仅子任务可领取，平均进度向下取整。重试保留从属且旧轮次不可写，其他项不变。 | 前两项被领取，第三次空领。汇总为 43%，重试时 66%，旧报告被拒绝。第 2 轮完成后 100%，成功 3，其他两项快照不变。 | Python、模拟执行端，业务 Agent 0，模型 0 次 | 通过 | [tests/test_task_groups.py](../../tests/test_task_groups.py) `test_independent_claim_progress_failure_and_retry` | 无 |
| T-010-07 非法子项和越权 | 分别提交 101 项、嵌套、未知产品和大模板三份各约 190000 字节。runner 将 private-node 或优先卡写在子项。用游客、设计师、仅 tasks.read 的成员按编号查询。 | AC-1003 无效输入和越权操作无部分写入。查询按授权隐藏字段。 | 异常请求前后状态相同，未残留组。越权指定节点或设卡为 403。游客 401、设计师 403，仅查看者可查但无 input、output、template，server 为空。 | Flask、SQLite、Python，业务 Agent 0，模型 0 次 | 通过 | [tests/test_task_groups.py](../../tests/test_task_groups.py) `test_validation_is_atomic_including_expanded_template_size`、[tests/test_dispatch.py](../../tests/test_dispatch.py) `test_operator_and_template_user`、[tests/test_environments.py](../../tests/test_environments.py) `test_group_and_child_lookup_obey_permissions_and_demo_simulation` | 无 |
| T-010-08 持续积压和同级轮转 | 为 fictionwick、pausewick、image 各投 51 项，P1 全持卡，P3 为低。预览后领取 17 次，序列化重载再领 83 次。另让两个 P1 产品和 P3 竞争 42 次。 | AC-1101 每次成功领取才记账。首组 50、30、20，第二组 15、15、12。 | 两轮次数与预期相同，前 100 个编号与预览完全一致。无 P2 时两个 P1 交替，P3 获得 12 次。 | Python、模拟执行端，业务 Agent 0，模型 0 次 | 通过 | [tests/test_scheduler.py](../../tests/test_scheduler.py) `test_100_claims_with_continuous_backlog_and_restart`、[tests/test_scheduler.py](../../tests/test_scheduler.py) `test_multiple_products_share_one_tier` | 无 |
| T-010-09 能力、绑定、暂停和空领 | B 仅支持 image 类型，A 通用。将 P3 限为暂缓、video 或绑定 A，B 与 A 交替各领 14 次。再单独验证满载、暂停和离线。 | AC-1101 B 无合格 P3 时不推进 A 的混合轮次。空领和刷新不扣机会。 | B 的 14 项均为 fictionwick。A 领 10 个 fictionwick 和 4 个 image。空领和满载未改状态。离线预览无顺位，原因含「在线」。 | Python、模拟执行端，业务 Agent 0，模型 0 次 | 通过 | [tests/test_scheduler.py](../../tests/test_scheduler.py) `test_capability_filter_does_not_consume_shared_turns`、[tests/test_scheduler.py](../../tests/test_scheduler.py) `test_empty_and_full_claims_are_side_effect_free` | 无 |
| T-010-10 等待提权和优先卡 | 同产品低优先级任务分别等待 299、300、899、900 秒，期间加入普通和持卡任务。另设提权 3 秒、保护 10 秒，每秒新加一项持卡任务。核查恢复或重试时间。 | AC-1102 只改变有效优先级。未保护时优先卡有效，满保护时间后久等任务按入队先后。恢复或重试重新计时。 | 299 秒时新普通项领先，300 秒老项升到 2，原值仍 1。899 秒卡领先，900 秒老项先领。短窗口前 9 次为卡，第 10 次普通项先领。恢复、重试计时断言通过。 | Python、模拟时钟，业务 Agent 0，模型 0 次 | 通过 | [tests/test_scheduler.py](../../tests/test_scheduler.py) `test_aging_and_protection_boundaries`、[tests/test_scheduler.py](../../tests/test_scheduler.py) `test_normal_job_survives_continuous_paid_arrivals`、[tests/test_task_groups.py](../../tests/test_task_groups.py) `test_queued_edits_and_releases_reset_only_the_expected_clocks` | 无 |
| T-010-11 权限、冲突、审计和生效时间 | 管理员按 revision=0 把提权间隔 300 改为 200，再以旧版本改为 100、以新版本把 P3 权重改成 0。调度员尝试改策略和设卡。另在运行一项时互换 image 和 fictionwick 的等级，再领取。 | AC-1103 管理员修改可追踪，冲突及无效配置均被拒绝。下次领取采用新等级，运行中任务不变。 | 审计显示 300→200、版本 0→1。两次错误配置为 400，重启仍为 1。调度员越权 403，管理员可设卡。另一次领取选中新 P1 的 image，原运行项快照不变。 | Flask、SQLite、GroupTests 补充实验，业务 Agent 0，模型 0 次 | 通过 | [tests/test_dispatch.py](../../tests/test_dispatch.py) `test_policy_concurrency_audit_and_restart`、[tests/test_dispatch.py](../../tests/test_dispatch.py) `test_operator_and_template_user`、[app/dispatch.py](../../app/dispatch.py) `update` | 无 |

## 边界及回查

两份启动文件仅检查参数。命令行启动和端口冲突用替身，不拉起业务服务。六套库用临时目录。隔离性直接抽查账号、任务、令牌和变更记录，其他数据依照环境分库，未逐一复演全部业务。补充实验借用 EnvironmentTest 和 GroupTests 夹具，分别对演示三端发送开发节点心跳、创建 100 项并单项取消、互换产品等级再领取。没有物理隔离测试、真实 GPU 吞吐、付费或外部门户验证。[后续人工核对步骤](../../docs/acceptance/F-010.md)。

## 关联回归

下列三个关联断言由 T-012 跟踪，单列在 T-010 场景统计以外。第 1 轮为 2.5.2 新断言已加入、暂缓汇总尚未修正的工作树，定向回归 91 项中 3 项失败，耗时 39.322 秒。第 2 轮为 2.5.2 暂缓汇总修正后，三项均通过，未通过清单为空。复跑命令为

```sh
/Library/Frameworks/Python.framework/Versions/3.13/bin/python3 -B -m unittest tests.test_layout tests.test_render tests.test_access tests.test_api tests.test_media tests.test_demo_seed tests.test_demo_views tests.test_audit tests.test_environments tests.test_task_groups tests.test_scheduler tests.test_dispatch
```

| 案例 | 每一轮的用户输入（原文） | 预期（对应 AC） | 实际回答（原文要点） | 调用的 Agent 与工具、模型调用次数 | 结论 | 证据文件 | 失败归属任务及理由 |
|---|---|---|---|---|---|---|---|
| 第 1 轮 `test_T012_AC1301_all_held_and_status_precedence` | 图册的封面和插图全暂缓 | AC-1301 状态 held，queued 计 0 | 状态 queued | Python，业务 Agent 0，模型 0 次 | 失败 | [test_task_groups.py](../../tests/test_task_groups.py) | T-012，全暂缓被计作排队 |
| 第 1 轮 `test_T012_AC1303_resume_and_retry_never_dispatch_held_siblings` | 图册只恢复封面 | AC-1303 queued 计 1 | queued 计 2 | Python，业务 Agent 0，模型 0 次 | 失败 | [test_task_groups.py](../../tests/test_task_groups.py) | T-012，恢复时重复计算仍在暂缓的项 |
| 第 1 轮 `test_independent_claim_progress_failure_and_retry` | 旅行套图中雪山失败、河谷成功、森林暂缓 | AC-1301 状态 held | 状态 queued | Python，业务 Agent 0，模型 0 次 | 失败 | [test_task_groups.py](../../tests/test_task_groups.py) | T-012，失败、成功和暂缓混合时误报排队 |
| 第 2 轮 `test_T012_AC1301_all_held_and_status_precedence` | 图册的封面和插图全暂缓 | AC-1301 状态 held，queued 计 0 | 状态 held，暂缓计 2、排队计 0 | Python，业务 Agent 0，模型 0 次 | 通过 | [test_task_groups.py](../../tests/test_task_groups.py) | 原失败已修复 |
| 第 2 轮 `test_T012_AC1303_resume_and_retry_never_dispatch_held_siblings` | 图册只恢复封面 | AC-1303 queued 计 1 | queued 计 1，插图未被提前领取 | Python，业务 Agent 0，模型 0 次 | 通过 | [test_task_groups.py](../../tests/test_task_groups.py) | 原失败已修复 |
| 第 2 轮 `test_independent_claim_progress_failure_and_retry` | 旅行套图中雪山失败、河谷成功、森林暂缓 | AC-1301 状态 held | 状态 held，后续重试成功 | Python，业务 Agent 0，模型 0 次 | 通过 | [test_task_groups.py](../../tests/test_task_groups.py) | 原失败已修复 |
