# T-009 账号登录、授权迁移、持久变更记录和工作区视觉更新 集成验收报告

本轮按下表归并为 6 个案例，通过 6，失败 0，阻塞 0。未通过案例清单为空。结论限本次自动检查，人工验收待验证。

## 版本及方法

2026-12-26 在 GridPilot 2.5.2 管理源码事后补录。见[测试文档](../../docs/tests/T-009.md)、[实现记录](../../docs/tests/T-009-impl.md)及[原摘要](T-009.md)。沿用 2.4 的密码登录和持久化记录，按当前环境验证。旧演示身份切换不属于有效入口。没有用户对话输入，表内按请求字段或页面操作顺序还原测试输入，凭据值不记录。一次场景可对应多个测试方法。

在项目根目录运行以下回归命令。

```sh
/Library/Frameworks/Python.framework/Versions/3.13/bin/python3 -B -m unittest discover -s tests -p 'test*.py'
```

本次补录启动时的工作树共收集 189 项，47.805 秒，退出码 0。T-012 更新暂缓汇总后，再次运行同一命令，191 项全部通过（29.871 秒）。中间三项关联失败及复跑结果见[回归附表](../../.sdd/test-reports/test-T-010.md#关联回归)。补查操作者时，在 AuditTest.test_effective_grants_and_explicit_reason_survive_restart 的临时库内，清理前调用 history(q="admin", action="member.update", status="success")，断言共两条，actor 均为 admin。

布局验证另用 `/Library/Frameworks/Python.framework/Versions/3.13/bin/python3 -B tests/test_layout.py` 的同一 `preview()` 在 `127.0.0.1:7318` 临时提供页面。无头 Chrome 使用独立临时配置，以 `--dump-dom --virtual-time-budget=9000` 读取 `#summary`，默认和 `--force-prefers-reduced-motion` 两轮各 5 档通过。布局页使用测试数据，不连接工作区。初次使用的 8099 端口已占用。7318 首轮在退出时关闭方法有误，后续额外探针选择器也已更正。最终采集完整并关闭临时服务，退出码 0。

## 第 1 轮补录的逐例结果

| 案例 | 每一轮的用户输入（原文） | 预期（对应 AC） | 实际回答（原文要点） | 调用的 Agent 与工具、模型调用次数 | 结论 | 证据文件 | 失败归属任务及理由 |
|---|---|---|---|---|---|---|---|
| T-009-01 同一账号登录与改密 | 以 admin 登录，退出后分别用 username、email 传大写邮箱及正确密码。另一会话也登录，当前会话在个人资料修改为 new@example.test 和新密码。 | AC-801 两种输入进入同一账号。改密后本会话保留，另一会话须用新密码重登。 | 两种邮箱字段均得到 admin。修改后当前邮箱已更新，另一会话 login 为真，新密码登录角色为 admin。 | Flask、SQLite，业务 Agent 0，模型 0 次 | 通过 | [tests/test_api.py](../../tests/test_api.py) `test_login_accepts_username_or_email_in_live_workspace`、[tests/test_api.py](../../tests/test_api.py) `test_profile_change_keeps_only_current_session` | 无 |
| T-009-02 保留个人授权 | 用保留林溪 servers.read 和陈果既有密码的演示样例升级并再次启动，核查真实空库成员。尝试旧的 /api/auth/demo。 | AC-801 原授权与密码保留，真实库无演示成员，免密选人被拒绝。 | 升级后保留原个人权限，旧口令仍能通过摘要校验。真实库未写入演示成员。旧入口返回 403。 | Flask、SQLite，业务 Agent 0，模型 0 次 | 通过 | [tests/test_demo_seed.py](../../tests/test_demo_seed.py) `test_migration_preserves_individual_grants_and_existing_passwords`、[tests/test_demo_seed.py](../../tests/test_demo_seed.py) `test_live_workspace_has_no_demo_members`、[tests/test_demo_views.py](../../tests/test_demo_views.py) `test_previews_and_role_selection_are_retired_in_both_modes` | 无 |
| T-009-03 授权追溯与重启 | 管理员把 Jules 从观察员默认授权改成 tasks.write，填写「本周代班 + 排队调度 / 仅限 1 周」，再停用。重开临时库搜索代班、jules、admin。最后一次限成功的 member.update。 | AC-802 显示真实增减权限和提交者，人工原因与系统摘要可区分。重启后仍可检索。 | 分别命中 1、3、2 条。admin 增加 tasks.write，移除项含 quality.read。停用前状态等于前次授权后状态。 | Flask、SQLite、补充查询，业务 Agent 0，模型 0 次 | 通过 | [tests/test_audit.py](../../tests/test_audit.py) `test_effective_grants_and_explicit_reason_survive_restart`、[app/audit.py](../../app/audit.py) | 无 |
| T-009-04 失败列表与脱敏 | 游客和仅有 events.read 的 reader 访问 /api/audit。管理员按 status=failed 分两页读取 2 条及 offset=2 后 3 条。复查测试凭据是否写入历史。 | AC-802 未授权者无法查阅。失败按时间倒序分页，无成功快照或私密字段值。 | 游客 401、reader 403。五次失败码依次 413、403、409、401、403，无前后业务状态。数据库脱敏断言通过。 | Flask、SQLite，业务 Agent 0，模型 0 次 | 通过 | [tests/test_audit.py](../../tests/test_audit.py) `test_admin_gate_failures_and_pagination`、[tests/test_audit.py](../../tests/test_audit.py) `test_private_values_are_excluded_from_sqlite_history` | 无 |
| T-009-05 写入失败整笔回滚 | 在临时库通过测试夹具阻断 member.create 成功记录。另将 A、B 暂停，单独取消 B 后以「终止重复派发」批量取消二者。 | AC-802 失败时没有新成员，A 保留原状态，能追查失败原因。 | 创建返回 409，仅留管理员。批量请求返回 400，A 仍为 queued，失败原因保留。 | Flask、SQLite 测试触发器，业务 Agent 0，模型 0 次 | 通过 | [tests/test_audit.py](../../tests/test_audit.py) `test_rollback_and_batch_snapshots_are_atomic` | 无 |
| T-009-06 登录、授权和变更详情 | 五档视口分别打开登录、成员筛选与授权抽屉。在变更详情显示「核对模板对应的节点负载。」重复 12 次和 servers.read 差异。启用减弱动效后重看登录。 | AC-803 表单与筛选项对齐。长原因完整可见，差异显示服务器查看权。减弱动效仍保留登录文字。 | 两轮五档均通过。偏好控件高 38 px，前三档同行底边差 0 px，后两档单列。差异显示「服务器 · 查看」。表单动画名从 enter-form 变为 none，按钮均为「登录」。 | Chrome、临时页面读数，业务 Agent 0，模型 0 次 | 通过 | [tests/layout.js](../../tests/layout.js)、[tests/test_layout.py](../../tests/test_layout.py) | 无 |

## 边界及回查

减弱动态使用 Chrome 进程参数，另在临时页面读取登录表单计算样式与按钮文本。未改系统偏好，未登录任何在用工作区。[后续人工核对步骤](../../docs/acceptance/F-009.md)。
