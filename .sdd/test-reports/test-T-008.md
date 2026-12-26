# T-008 成员管理、前后端权限联调与设计验收 集成验收报告

本轮按下表归并为 8 个案例，通过 8，失败 0，阻塞 0。未通过案例清单为空。结论限本次自动检查，人工验收待验证。

## 版本及方法

2026-12-26 在 GridPilot 2.5.2 管理源码事后补录。见[测试文档](../../docs/tests/T-008.md)、[实现记录](../../docs/tests/T-008-impl.md)及[原摘要](T-008.md)。T-008 原 AC-602 的体验身份切换已由 2.4 账号登录取代。本次按现行 AC-601 至 AC-603 和 REQ-008 核对，包括拒绝旧免密入口。界面使用现版「登录和权限」及「卡片与评测」。没有用户对话输入，表内按请求字段或页面操作顺序还原测试输入，凭据值不记录。一次场景可对应多个测试方法。

在项目根目录运行以下回归命令。

```sh
/Library/Frameworks/Python.framework/Versions/3.13/bin/python3 -B -m unittest discover -s tests -p 'test*.py'
```

本次补录启动时的工作树共收集 189 项，47.805 秒，退出码 0。T-012 更新暂缓汇总后，再次运行同一命令，191 项全部通过（29.871 秒）。中间三项关联失败及复跑结果见[回归附表](../../.sdd/test-reports/test-T-010.md#关联回归)。

布局验证另用 `/Library/Frameworks/Python.framework/Versions/3.13/bin/python3 -B tests/test_layout.py` 的同一 `preview()` 在 `127.0.0.1:7318` 临时提供页面。无头 Chrome 使用独立临时配置，以 `--dump-dom --virtual-time-budget=9000` 读取 `#summary`，默认和 `--force-prefers-reduced-motion` 两轮各 5 档通过。布局页使用测试数据，不连接工作区。

## 第 1 轮补录的逐例结果

| 案例 | 每一轮的用户输入（原文） | 预期（对应 AC） | 实际回答（原文要点） | 调用的 Agent 与工具、模型调用次数 | 结论 | 证据文件 | 失败归属任务及理由 |
|---|---|---|---|---|---|---|---|
| T-008-01 岗位分工 | designer 提交模板「测试模板」类型 test。tester 发布「试验」标准、运行本地示例并导入结果。设计师尝试下载该次回归包，双方分别尝试停用同一节点。 | AC-501 设计师可维护模板，测试员可发布及运行回归。两人默认都没有服务器管理权。 | 模板创建、标准发布、示例和导入成功。设计师下载回归包为 403。两份 servers 均为空，server.update 均为 403。 | Flask、临时 SQLite，业务 Agent 0，模型 0 次 | 通过 | [tests/test_access.py](../../tests/test_access.py) `test_designer_tester_and_custom_access` | 无 |
| T-008-02 单人授权与撤销 | 管理员将 designer 授权改为 templates.write 和 servers.read，重登后尝试删除节点、签发令牌。另为 person 重设密码，停用 custom。 | AC-502 只能查看服务器，改权、重置密码或停用使原会话失效。 | 设计师重登可见 1 个节点，删除和签发均为 403。旧会话返回 login，旧密码及停用登录均为 403。 | Flask、临时 SQLite，业务 Agent 0，模型 0 次 | 通过 | [tests/test_access.py](../../tests/test_access.py) `test_designer_tester_and_custom_access`、[tests/test_access.py](../../tests/test_access.py) `test_member_password_invalidates_sessions_and_is_never_logged`、[tests/test_access.py](../../tests/test_access.py) `test_dependency_closure_reactivation_and_role_reset` | 无 |
| T-008-03 上传、读取与搜索 | 发布者 author 和测试员 inspector 分别上传「审核样例」原图。测试员以「已核对」提交通过后，管理员仅留 templates.read。用旧会话和重登会话重读素材，并搜索服务器。 | AC-503 仅获准账号可上传与复核。降权后不能经直链或搜索取得隐藏资源。 | 上传依次 403、200，测试员复核为 pass，server 为空。旧会话取件 401、重登后 403。Node 对六角色和单项授权核对导航与搜索。 | Flask、Node，业务 Agent 0，模型 0 次 | 通过 | [tests/test_access.py](../../tests/test_access.py) `test_publishing_and_reviewing_are_independent_of_task_access`、[tests/render.cjs](../../tests/render.cjs) | 无 |
| T-008-04 初始化与注销 | 无参数解析 run.py，在临时空库读 /api/state，依次提交无防伪令牌、短密码和有效管理员注册，再退出并重新登录。 | AC-601 默认真实生产，仅首次能创建管理员，游客无法获得成员列表。 | 默认 live/prod 7310。缺令牌 403、短密码 400、有效注册 200、重复注册 403。退出后 login 为真且无 users，重登身份为 admin。 | Flask、模拟 CLI 启动，业务 Agent 0，模型 0 次 | 通过 | [tests/test_api.py](../../tests/test_api.py) `test_setup_csrf_and_logout`、[tests/test_environments.py](../../tests/test_environments.py) `test_cli_defaults_overrides_and_invalid_combinations` | 无 |
| T-008-05 双模式登录 | 在演示临时库使用 Alex、林溪、陈果、周屿各自的邮箱和初始密码登录再退出，并测试真实库单独登录。 | AC-602 账号决定当前身份，两种模式各自隔离。 | 演示四个账号分别映射管理员、设计师、测试员和运维员，仅管理员可见成员。环境测试确认各库密钥、Cookie 名和账号分离。 | Flask、临时 SQLite，业务 Agent 0，模型 0 次 | 通过 | [tests/test_demo_views.py](../../tests/test_demo_views.py) `test_password_login_for_seeded_identities`、[tests/test_environments.py](../../tests/test_environments.py) `test_distinct_stores_accounts_sessions_and_demo_passwords` | 无 |
| T-008-06 旧入口与升级 | 向 /api/auth/demo 分别传 role=admin 和 member=2，访问 /demo/2/。重开带个人授权的旧演示库和旧真实库。 | AC-603 旧链接无法免密进入，成员、原管理员及单独授权保留，真实库无演示成员。 | 旧操作均 403，演示旧链接 302 到根路径，真实库旧地址 404。授权、成员编号及原任务保留，真实库未预置演示账号。 | Flask、临时 SQLite，业务 Agent 0，模型 0 次 | 通过 | [tests/test_demo_views.py](../../tests/test_demo_views.py) `test_previews_and_role_selection_are_retired_in_both_modes`、[tests/test_demo_seed.py](../../tests/test_demo_seed.py)、[tests/test_access.py](../../tests/test_access.py) `test_old_database_upgrade_preserves_records_and_ids` | 无 |
| T-008-07 授权抽屉和同行对齐 | 在 1440、1024、768、390、320 五档打开成员管理、角色权限和授权抽屉，选择 designer，勾选服务器管理后移除查看权限。 | AC-701 宽屏等高，窄屏可操作。授权选项联动。 | 五档均 PASS，前三档设置和模板底边差 0 px，后两档单列。管理自动选中查看，取消查看后管理清空。 | Chrome，业务 Agent 0，模型 0 次 | 通过 | [tests/layout.js](../../tests/layout.js)、[tests/test_layout.py](../../tests/test_layout.py) | 无 |
| T-008-08 规范与角色矩阵 | 读取 Design.doc 的六角色表和登录反馈，用 Node 对照空库、演示库的角色矩阵和管理入口。 | AC-702 设计规范和交付测试覆盖角色、登录、布局与操作反馈。 | 规范含六种角色、授权确认、登录失败反馈及底部对齐规则。角色集合与前端一致，普通岗位无成员及令牌授权复选框。 | textutil、Node，业务 Agent 0，模型 0 次 | 通过 | [Design.doc](../../Design.doc)、[tests/render.cjs](../../tests/render.cjs)、[tests/test_render.py](../../tests/test_render.py) | 无 |

## 边界及回查

使用真实本地接口、临时 SQLite 和隔离界面样例。未启动业务实例，未使用真实 GPU 或接入外部模型。[后续人工核对步骤](../../docs/acceptance/F-008.md)。
