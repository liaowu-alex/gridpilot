# T-006 正式与测试工作区的账号登录 实现记录

- **测试文档**　[T-006.md](T-006.md)
- **怎么补**　后续复验向上追加变化和证据，保留本次结果。
- **对不上的地方**　按下表逐项登记。首次补录之前的过程无法由本轮复跑还原。

---

## 第 1 次补录　2026-12-26，2.5.2 工作副本

2026-12-26　2.5.2 事后补录。按当前需求整理已有用例与本轮复跑证据。未改测试代码，不追认开发前写过测试文档。 2.4 起采用账号密码登录。历史 AC-602 的身份选择与旧 AC-603 的预览以当前 PRD 为准，仅保留拒绝旧入口的测试。 [原验收记录](../../.sdd/test-reports/T-006.md) 只作历史参考。

### 配置

| 项 | 实际值 | 在哪 |
|---|---|---|
| 环境 | Python 3.13.4、Flask 3.1.3、SQLite 3.49.1、Node v24.14.0 | 项目根目录，临时库或内存夹具 |
| 单环境默认 | 无参数 live/prod 7310，--mode test 为 demo/test 7311 | run.py、app/__init__.py |
| 密码 | 设置时 10 至 160 字符，数据库仅存摘要，初始本地测试凭据文件限制属主访问 | app/__init__.py、app/demo_views.py |
| 环境 | live 和 demo 各有 dev、test、prod，账号与会话按环境隔离 | app/__init__.py、app/store.py |
| 模型调用 | 0 次。温度、远程超时、模型重试均不适用 | 本地自动化 |

### 功能里的规则

- **访客与初始化**　login、setup、demo、csrf、ok → 工作区和账号是否存在。username、email、password、confirm → 首次创建、凭据长度、防伪，确认项由前端比较。
- **会话与升级**　username 或 email、password → 本环境有效成员、凭据、限流。role、member、旧预览 URL → 不接受代登录。id、permissions、active → 核对来源环境及已有记录。

### 代码里的程序规则，和测试文档对照

| 代码实际做的 | 测试文档里有没有 | 处理 |
|---|---|---|
| login、setup、demo、csrf、ok。空正式库允许创建管理员。访客不下发业务数据。 | 有，访客与初始化 | 一致 |
| username、email、password、confirm。创建首个管理员。重复初始化或本地测试初始化 403。 | 有，访客与初始化 | 一致 |
| username 或 email、password。按实际权限登录。错误或停用 403，达到限制 429。 | 有，会话与升级 | 一致 |
| role、member、旧预览 URL。旧链接回入口。旧身份接口 403。 | 有，会话与升级 | 一致 |
| id、permissions、active。保留已有值。拒绝跨环境沿用。 | 有，会话与升级 | 一致 |

### 复跑结果

在项目根目录执行 `/Library/Frameworks/Python.framework/Versions/3.13/bin/python3 -B -m unittest discover -s tests -v`。首次全量 191 项中 4 项失败，涉及并行开发中的 T-012 暂缓汇总与筛选。变更后全量重跑 191/191 通过，耗时 41.791 秒，无跳过。首轮和复跑的区别见[集成记录](../../.sdd/test-reports/test-T-004.md)。

相关模块包含 `test_demo_views.py` 5 项、`test_demo_seed.py` 6 项、`test_api.py` 12 项、`test_environments.py` 8 项、`test_render.py` 2 项、`test_access.py` 12 项。不同任务引用相同测试，不重复计入全量。

| 用例 | 关联 | 本轮自动检查结果 | 证据（tests/ 下） |
|---|---|---|---|
| 006-01 | AC-601 | 通过。启动参数与表单正确，退出恢复访客态，重复创建被拒。 | test_environments.py::test_cli_defaults_overrides_and_invalid_combinations，test_api.py::test_setup_csrf_and_logout、test_login_accepts_username_or_email_in_live_workspace，test_render.py::test_empty_views |
| 006-02 | AC-602 | 通过。四个登录均匹配预设，状态不含凭据，跨环境访问被隔离。 | test_demo_views.py::test_password_login_for_seeded_identities，test_environments.py::test_distinct_stores_accounts_sessions_and_demo_passwords、test_foreign_cookie_csrf_and_cross_port_origin_are_refused |
| 006-03 | AC-603 | 通过。旧会话和角色参数均不能登录，表单没有身份选择。 | test_demo_views.py::test_previews_and_role_selection_are_retired_in_both_modes，test_render.py::test_demo_views |
| 006-04 | AC-603 | 通过。旧成员和权限保留，同名不接管，正式库未植入测试账号。 | test_demo_seed.py::test_migration_preserves_individual_grants_and_existing_passwords、test_reopening_preserves_identity_custom_role_and_disabled_state、test_live_workspace_has_no_demo_members、test_old_demo_conflicts_never_adopt_existing_accounts、test_removing_the_initial_file_does_not_regenerate_or_reset_passwords |

自动化范围内未发现待用户决定的规则差异。未复验真实账号输入、登录动画和现场迁移。缺少开发前档案，无法比对历史原始测试快照。
