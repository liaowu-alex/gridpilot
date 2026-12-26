# T-005 登录态、角色授权、模块数据和成员生命周期 实现记录

- **测试文档**　[T-005.md](T-005.md)
- **怎么补**　后续复验向上追加变化和证据，保留本次结果。
- **对不上的地方**　按下表逐项登记。首次补录之前的过程无法由本轮复跑还原。

---

## 第 1 次补录　2026-12-26，2.5.2 工作副本

2026-12-26　2.5.2 事后补录。按当前需求整理已有用例与本轮复跑证据。未改测试代码，不追认开发前写过测试文档。 [原验收记录](../../.sdd/test-reports/T-005.md) 只作历史参考。

### 配置

| 项 | 实际值 | 在哪 |
|---|---|---|
| 环境 | Python 3.13.4、Flask 3.1.3、SQLite 3.49.1、Node v24.14.0 | 项目根目录，临时库或内存夹具 |
| 预设与依赖 | 六种预设。业务写权限依赖读权限，lab.import 依赖 lab.run | app/access.py |
| 平台权限 | members.manage、tokens.manage 仅限管理员 | app/access.py、app/__init__.py |
| 登录失败 | 同来源与身份连续 5 次失败后限流，按末次失败起 60 秒清理 | app/__init__.py |
| 模型调用 | 0 次。温度、远程超时、模型重试均不适用 | 本地自动化 |

### 功能里的规则

- **用户与授权投影**　id、role、permissions、active → 管理员、合法范围、依赖补齐。me、servers、metrics、users → 逐请求核对有效权限，不依赖前端隐藏。
- **管理操作**　member.password、id、password → 权限与凭据长度，不记录原文。server.delete、token.issue、lab.run、媒体 → 各自读写权限独立。

### 代码里的程序规则，和测试文档对照

| 代码实际做的 | 测试文档里有没有 | 处理 |
|---|---|---|
| id、role、permissions、active。改变有效授权并使旧会话失效。拒绝越权或无效角色。 | 有，用户与授权投影 | 一致 |
| me、servers、metrics、users。只返授权字段。无权时移除明细或返回空列表。 | 有，用户与授权投影 | 一致 |
| member.password、id、password。更新凭据并使旧会话失效。拒绝无权操作。 | 有，管理操作 | 一致 |
| server.delete、token.issue、lab.run、媒体。仅执行授权动作。拒绝访问或写入，不能靠直接路径绕过。 | 有，管理操作 | 一致 |

### 复跑结果

在项目根目录执行 `/Library/Frameworks/Python.framework/Versions/3.13/bin/python3 -B -m unittest discover -s tests -v`。首次全量 191 项中 4 项失败，涉及并行开发中的 T-012 暂缓汇总与筛选。变更后全量重跑 191/191 通过，耗时 41.791 秒，无跳过。首轮和复跑的区别见[集成记录](../../.sdd/test-reports/test-T-004.md)。

相关模块包含 `test_access.py` 12 项、`test_api.py` 12 项、`test_render.py` 2 项、`test_media.py` 9 项。不同任务引用相同测试，不重复计入全量。

| 用例 | 关联 | 本轮自动检查结果 | 证据（tests/ 下） |
|---|---|---|---|
| 005-01 | AC-501 | 通过。设计师能建模板，测试员可发布和运行，越权操作被拒。 | test_access.py::test_designer_tester_and_custom_access、test_publishing_and_reviewing_are_independent_of_task_access |
| 005-02 | AC-502 | 通过。单节点可见，custom 为真，未连带授予操作能力。 | test_access.py::test_designer_tester_and_custom_access、test_server_maintenance_does_not_grant_token_management |
| 005-03 | AC-502 | 通过。旧会话失效，权限依赖、启停与旧库校验通过。 | test_access.py::test_dependency_closure_reactivation_and_role_reset、test_member_password_invalidates_sessions_and_is_never_logged、test_old_database_upgrade_preserves_records_and_ids，test_api.py::test_roles_and_membership_changes_invalidate_sessions |
| 005-04 | AC-503 | 通过。页面生成、状态过滤与上传下载拒绝符合相应岗位。 | test_render.py::test_demo_views、test_empty_views，test_access.py::test_demo_presets_mask_state_metrics_alerts_and_records、test_designer_tester_and_custom_access，test_media.py::test_real_round_permissions_ranges_review_and_restart |

自动化范围内未发现待用户决定的规则差异。未复验真实浏览器焦点、像素和用户体验。缺少开发前档案，无法比对历史原始测试快照。
