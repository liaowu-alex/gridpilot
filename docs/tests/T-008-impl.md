# T-008 成员管理、前后端权限联调与设计验收 实现记录

- **测试文档**　[T-008.md](T-008.md)
- **记录方式**　此处仅记录 2.5.2 事后核对，后续复验在最上方追加差异。[逐用例报告](../../.sdd/test-reports/test-T-008.md)

## 第 1 次补录（2026-12-26，2.5.2 管理源码工作树）

2026-12-26 的 GridPilot 2.5.2 事后补录。保留[历史摘要](../../.sdd/test-reports/T-008.md)原文，未将本轮结果倒填为开发前记录。T-008 原 AC-602 的体验身份切换已由 2.4 账号登录取代。本次按现行 AC-601 至 AC-603 和 REQ-008 核对，包括拒绝旧免密入口。界面使用现版「登录和权限」及「卡片与评测」。

### 配置

| 项 | 实际值 | 在哪 |
|---|---|---|
| 运行环境 | Python 3.13.4、Flask 3.1.3、Node v24.14.0 | 本机解释器和 Node |
| 外部依赖 | 不调用业务 Agent、模型、GPU 或计费服务，模型温度和重试不适用 | 测试夹具及本地页面 |
| 访问边界 | 6 个岗位，管理员另含 members.manage、tokens.manage | app/access.py |
| 会话 | 校验 user、version、password_login，成员变更递增版本 | app/__init__.py |
| 前端检查 | 每轮空库与本地测试库分别运行 Node，单次上限 12 秒 | tests/test_render.py、tests/render.cjs |

### 功能里的规则

权限按依赖补齐，岗位默认和个人授权分开处理。只读服务器不附带操作或令牌能力。网页按有效权限绘制导航，接口单独做授权和响应字段过滤。2.4 起统一走密码登录。

### 代码里的程序规则，和测试文档对照

| 代码实际做的 | 测试文档对应项 | 处理 |
|---|---|---|
| 按 templates.write、quality.publish、lab.run 和 servers.write 分别鉴权。模板创建、标准发布、示例和导入成功。设计师下载回归包为 403。两份 servers 均为空，server.update 均为 403。 | T-008-01 / AC-501 | 一致 |
| 校验成员身份和版本，servers.read 不展开为写权限。设计师重登可见 1 个节点，删除和签发均为 403。旧会话返回 login，旧密码及停用登录均为 403。 | T-008-02 / AC-502 | 一致 |
| 分别检查 quality.review、quality.read 和 servers.read。上传依次 403、200，测试员复核为 pass，server 为空。旧会话取件 401、重登后 403。Node 对六角色和单项授权核对导航与搜索。 | T-008-03 / AC-503 | 一致 |
| 检查空库、令牌及密码长度，密码不记录。默认 live/prod 7310。缺令牌 403、短密码 400、有效注册 200、重复注册 403。退出后 login 为真且无 users，重登身份为 admin。 | T-008-04 / AC-601 | 一致 |
| 检查目标库凭据和当前账号状态。本地测试四个账号分别映射管理员、设计师、测试员和运维员，仅管理员可见成员。环境测试确认各库密钥、Cookie 名和账号分离。 | T-008-05 / AC-602 | 一致 |
| 禁止旧入口选身份，升级核对库属性。旧操作均 403，本地测试旧链接 302 到根路径，真实库旧地址 404。授权、成员编号及原任务保留，真实库未预置测试账号。 | T-008-06 / AC-603 | 一致 |
| 测量溢出和控件勾选状态。五档均 PASS，前三档设置和模板底边差 0 px，后两档单列。管理自动选中查看，取消查看后管理清空。 | T-008-07 / AC-701 | 一致 |
| 程序核对岗位集合和复选框，不查文档视觉偏好。规范含六种角色、授权确认、登录失败反馈及底部对齐规则。角色集合与前端一致，普通岗位无成员及令牌授权复选框。 | T-008-08 / AC-702 | 一致 |

### 验证证据

在项目根目录运行以下回归命令。

```sh
/Library/Frameworks/Python.framework/Versions/3.13/bin/python3 -B -m unittest discover -s tests -p 'test*.py'
```

本次补录启动时的工作树共收集 189 项，47.805 秒，退出码 0。T-012 更新暂缓汇总后，再次运行同一命令，191 项全部通过（29.871 秒）。中间三项关联失败及复跑结果见[回归附表](../../.sdd/test-reports/test-T-010.md#关联回归)。

布局验证另用 `/Library/Frameworks/Python.framework/Versions/3.13/bin/python3 -B tests/test_layout.py` 的同一 `preview()` 在 `127.0.0.1:7318` 临时提供页面。无头 Chrome 使用独立临时配置，以 `--dump-dom --virtual-time-budget=9000` 读取 `#summary`，默认和 `--force-prefers-reduced-motion` 两轮各 5 档通过。布局页使用测试数据，不连接工作区。

| 用例 | 测试或交付文件 | 本轮实际结果 |
|---|---|---|
| T-008-01 | [tests/test_access.py](../../tests/test_access.py) `test_designer_tester_and_custom_access` | 模板创建、标准发布、示例和导入成功。设计师下载回归包为 403。两份 servers 均为空，server.update 均为 403。 |
| T-008-02 | [tests/test_access.py](../../tests/test_access.py) `test_designer_tester_and_custom_access`、[tests/test_access.py](../../tests/test_access.py) `test_member_password_invalidates_sessions_and_is_never_logged`、[tests/test_access.py](../../tests/test_access.py) `test_dependency_closure_reactivation_and_role_reset` | 设计师重登可见 1 个节点，删除和签发均为 403。旧会话返回 login，旧密码及停用登录均为 403。 |
| T-008-03 | [tests/test_access.py](../../tests/test_access.py) `test_publishing_and_reviewing_are_independent_of_task_access`、[tests/render.cjs](../../tests/render.cjs) | 上传依次 403、200，测试员复核为 pass，server 为空。旧会话取件 401、重登后 403。Node 对六角色和单项授权核对导航与搜索。 |
| T-008-04 | [tests/test_api.py](../../tests/test_api.py) `test_setup_csrf_and_logout`、[tests/test_environments.py](../../tests/test_environments.py) `test_cli_defaults_overrides_and_invalid_combinations` | 默认 live/prod 7310。缺令牌 403、短密码 400、有效注册 200、重复注册 403。退出后 login 为真且无 users，重登身份为 admin。 |
| T-008-05 | [tests/test_demo_views.py](../../tests/test_demo_views.py) `test_password_login_for_seeded_identities`、[tests/test_environments.py](../../tests/test_environments.py) `test_distinct_stores_accounts_sessions_and_demo_passwords` | 本地测试四个账号分别映射管理员、设计师、测试员和运维员，仅管理员可见成员。环境测试确认各库密钥、Cookie 名和账号分离。 |
| T-008-06 | [tests/test_demo_views.py](../../tests/test_demo_views.py) `test_previews_and_role_selection_are_retired_in_both_modes`、[tests/test_demo_seed.py](../../tests/test_demo_seed.py)、[tests/test_access.py](../../tests/test_access.py) `test_old_database_upgrade_preserves_records_and_ids` | 旧操作均 403，本地测试旧链接 302 到根路径，真实库旧地址 404。授权、成员编号及原任务保留，真实库未预置测试账号。 |
| T-008-07 | [tests/layout.js](../../tests/layout.js)、[tests/test_layout.py](../../tests/test_layout.py) | 五档均 PASS，前三档设置和模板底边差 0 px，后两档单列。管理自动选中查看，取消查看后管理清空。 |
| T-008-08 | [Design.doc](../../Design.doc)、[tests/render.cjs](../../tests/render.cjs)、[tests/test_render.py](../../tests/test_render.py) | 规范含六种角色、授权确认、登录失败反馈及底部对齐规则。角色集合与前端一致，普通岗位无成员及令牌授权复选框。 |

人工体验、外部系统和现用数据库不在此次自动检查范围内。当前记录对应补录时可读源码，未还原历史提交或声称比对过当年的测试文件。
