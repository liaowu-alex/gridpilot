# T-009 账号登录、授权迁移、持久变更记录和工作区视觉更新 实现记录

- **测试文档**　[T-009.md](T-009.md)
- **记录方式**　此处仅记录 2.5.2 事后核对，后续复验在最上方追加差异。[逐用例报告](../../.sdd/test-reports/test-T-009.md)

## 第 1 次补录（2026-12-26，2.5.2 管理源码工作树）

2026-12-26 的 GridPilot 2.5.2 事后补录。保留[历史摘要](../../.sdd/test-reports/T-009.md)原文，未将本轮结果倒填为开发前记录。沿用 2.4 的密码登录和持久化记录，按当前环境验证。旧本地测试身份切换不属于有效入口。

### 配置

| 项 | 实际值 | 在哪 |
|---|---|---|
| 运行环境 | Python 3.13.4、Flask 3.1.3、Node v24.14.0 | 本机解释器和 Node |
| 外部依赖 | 不调用业务 Agent、模型、GPU 或计费服务，模型温度和重试不适用 | 测试夹具及本地页面 |
| 登录 | 同一表单，用户名或邮箱加口令，改密使其他会话失效 | app/__init__.py、tests/test_api.py |
| 持久化 | SQLite audit_log，成功记录与业务同事务，响应 no-store | app/audit.py、tests/test_audit.py |
| 页面 | 1440、1024、768、390、320 px，普通和减少动态效果 | tests/layout.js、tests/test_layout.py |

### 功能里的规则

账号归属当前库，旧身份切换无效。变更记录只对管理员开放，能按关键词、动作和成功或失败筛选。保存提交者、目标、原因来源和安全的前后差异。拒绝操作不写业务结果。

### 代码里的程序规则，和测试文档对照

| 代码实际做的 | 测试文档对应项 | 处理 |
|---|---|---|
| 核对身份、旧密码与会话版本。两种邮箱字段均得到 admin。修改后当前邮箱已更新，另一会话 login 为真，新密码登录角色为 admin。 | T-009-01 / AC-801 | 一致 |
| 升级后核对个人授权，并用原口令验证保留的密码摘要。升级后保留原个人权限，旧口令仍能通过摘要校验。真实库未写入本地测试成员。旧入口返回 403。 | T-009-02 / AC-801 | 一致 |
| 核对权限展开、历史顺序和三次检索结果。分别命中 1、3、2 条。admin 增加 tasks.write，移除项含 quality.read。停用前状态等于前次授权后状态。 | T-009-03 / AC-802 | 一致 |
| 校验管理权、参数、分页、失败结果和敏感值排除。游客 401、reader 403。五次失败码依次 413、403、409、401、403，无前后业务状态。数据库脱敏断言通过。 | T-009-04 / AC-802 | 一致 |
| 检查事务回滚、批次完整性和错误记录。创建返回 409，仅留管理员。批量请求返回 400，A 仍为 queued，失败原因保留。 | T-009-05 / AC-802 | 一致 |
| 测量控件和卡片，核对长原因与授权差异。两轮五档均通过。偏好控件高 38 px，前三档同行底边差 0 px，后两档单列。差异显示「服务器 · 查看」。表单动画名从 enter-form 变为 none，按钮均为「登录」。 | T-009-06 / AC-803 | 一致 |

### 验证证据

在项目根目录运行以下回归命令。

```sh
/Library/Frameworks/Python.framework/Versions/3.13/bin/python3 -B -m unittest discover -s tests -p 'test*.py'
```

本次补录启动时的工作树共收集 189 项，47.805 秒，退出码 0。T-012 更新暂缓汇总后，再次运行同一命令，191 项全部通过（29.871 秒）。中间三项关联失败及复跑结果见[回归附表](../../.sdd/test-reports/test-T-010.md#关联回归)。补查操作者时，在 AuditTest.test_effective_grants_and_explicit_reason_survive_restart 的临时库内，清理前调用 history(q="admin", action="member.update", status="success")，断言共两条，actor 均为 admin。

布局验证另用 `/Library/Frameworks/Python.framework/Versions/3.13/bin/python3 -B tests/test_layout.py` 的同一 `preview()` 在 `127.0.0.1:7318` 临时提供页面。无头 Chrome 使用独立临时配置，以 `--dump-dom --virtual-time-budget=9000` 读取 `#summary`，默认和 `--force-prefers-reduced-motion` 两轮各 5 档通过。布局页使用测试数据，不连接工作区。初次使用的 8099 端口已占用。7318 首轮在退出时关闭方法有误，后续额外探针选择器也已更正。最终采集完整并关闭临时服务，退出码 0。

| 用例 | 测试或交付文件 | 本轮实际结果 |
|---|---|---|
| T-009-01 | [tests/test_api.py](../../tests/test_api.py) `test_login_accepts_username_or_email_in_live_workspace`、[tests/test_api.py](../../tests/test_api.py) `test_profile_change_keeps_only_current_session` | 两种邮箱字段均得到 admin。修改后当前邮箱已更新，另一会话 login 为真，新密码登录角色为 admin。 |
| T-009-02 | [tests/test_demo_seed.py](../../tests/test_demo_seed.py) `test_migration_preserves_individual_grants_and_existing_passwords`、[tests/test_demo_seed.py](../../tests/test_demo_seed.py) `test_live_workspace_has_no_demo_members`、[tests/test_demo_views.py](../../tests/test_demo_views.py) `test_previews_and_role_selection_are_retired_in_both_modes` | 升级后保留原个人权限，旧口令仍能通过摘要校验。真实库未写入本地测试成员。旧入口返回 403。 |
| T-009-03 | [tests/test_audit.py](../../tests/test_audit.py) `test_effective_grants_and_explicit_reason_survive_restart`、[app/audit.py](../../app/audit.py) | 分别命中 1、3、2 条。admin 增加 tasks.write，移除项含 quality.read。停用前状态等于前次授权后状态。 |
| T-009-04 | [tests/test_audit.py](../../tests/test_audit.py) `test_admin_gate_failures_and_pagination`、[tests/test_audit.py](../../tests/test_audit.py) `test_private_values_are_excluded_from_sqlite_history` | 游客 401、reader 403。五次失败码依次 413、403、409、401、403，无前后业务状态。数据库脱敏断言通过。 |
| T-009-05 | [tests/test_audit.py](../../tests/test_audit.py) `test_rollback_and_batch_snapshots_are_atomic` | 创建返回 409，仅留管理员。批量请求返回 400，A 仍为 queued，失败原因保留。 |
| T-009-06 | [tests/layout.js](../../tests/layout.js)、[tests/test_layout.py](../../tests/test_layout.py) | 两轮五档均通过。偏好控件高 38 px，前三档同行底边差 0 px，后两档单列。差异显示「服务器 · 查看」。表单动画名从 enter-form 变为 none，按钮均为「登录」。 |

减弱动态使用 Chrome 进程参数，另在临时页面读取登录表单计算样式与按钮文本。未改系统偏好，未登录任何在用工作区。当前记录对应补录时可读源码，未还原历史提交或声称比对过当年的测试文件。
