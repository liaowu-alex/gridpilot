# T-011 任务中心按层级展开子任务，统一新建入口 集成验收报告

本轮按下表归并为 6 个案例，通过 6，失败 0，阻塞 0。未通过案例清单为空。结论限本次自动检查，人工验收待验证。

## 版本及方法

2026-12-26 在 GridPilot 2.5.2 管理源码事后补录。见[测试文档](../../docs/tests/T-011.md)、[实现记录](../../docs/tests/T-011-impl.md)及[原摘要](T-011.md)。2.5.1 起以顶层列表和行内展开为准。2.5 的顶部主任务预览和分类标签已经移除。多条件联合筛选与导出归 T-012。没有用户对话输入，表内按请求字段或页面操作顺序还原测试输入，凭据值不记录。一次场景可对应多个测试方法。

在项目根目录运行以下回归命令。

```sh
/Library/Frameworks/Python.framework/Versions/3.13/bin/python3 -B -m unittest discover -s tests -p 'test*.py'
```

本次补录启动时的工作树共收集 189 项，47.805 秒，退出码 0。T-012 更新暂缓汇总后，再次运行同一命令，191 项全部通过（29.871 秒）。中间三项关联失败及复跑结果见[回归附表](../../.sdd/test-reports/test-T-010.md#关联回归)。两轮均补查复制与独立项详情。在临时页面用捕获调用参数的函数代替 navigator.clipboard.writeText，点击 G-10001 的复制按钮后比对调用值、提示文字及子项数量，再点独立行读取弹窗编号。

布局验证另用 `/Library/Frameworks/Python.framework/Versions/3.13/bin/python3 -B tests/test_layout.py` 的同一 `preview()` 在 `127.0.0.1:7318` 临时提供页面。无头 Chrome 使用独立临时配置，以 `--dump-dom --virtual-time-budget=9000` 读取 `#summary`，默认和 `--force-prefers-reduced-motion` 两轮各 5 档通过。布局页使用测试数据，不连接工作区。初次使用的 8099 端口已占用。7318 首轮在退出时关闭方法有误，后续额外探针选择器也已更正。最终采集完整并关闭临时服务，退出码 0。

## 第 1 轮补录的逐例结果

| 案例 | 每一轮的用户输入（原文） | 预期（对应 AC） | 实际回答（原文要点） | 调用的 Agent 与工具、模型调用次数 | 结论 | 证据文件 | 失败归属任务及理由 |
|---|---|---|---|---|---|---|---|
| T-011-01 顶层行和展开顺序 | 打开任务中心，点击「冬日旅行海报套图」的主任务行，等待重绘，勾选首项后点主行收起。 | AC-1201 初始仅见主任务和独立项。无顶部预览和旧标签。主行下按提交顺序缩进四项，各显示编号、状态和进度。刷新保留展开，收起清除子项选择。 | 五档均通过。aria-expanded 从 false 到 true。子行位置、编号顺序和进度条与组内四项一致。重绘保留子行，收起清空所选并恢复原行数。 | Chrome、Node，业务 Agent 0，模型 0 次 | 通过 | [tests/layout.js](../../tests/layout.js)、[tests/render.cjs](../../tests/render.cjs) | 无 |
| T-011-02 复制与详情分开 | 先点收起的 G-10001 的编号，再点独立项 T-10481 行。另展开主任务，点击首个子任务行，从详情返回主行。 | AC-1201 名称和编号各占一列。复制不改变展开状态，执行行打开对应详情，子项详情能回到原组。 | 复制替身收到 G-10001，提示「已复制 G-10001」，子行数仍为 0。独立项详情为 T-10481。子项详情编号等于首项，返回后主行保持展开。 | Chrome、复制替身，业务 Agent 0，模型 0 次 | 通过 | [tests/layout.js](../../tests/layout.js)、[tests/test_layout.py](../../tests/test_layout.py) | 无 |
| T-011-03 统一新建和拆分 | 打开「新建任务」，勾选「拆分为子任务」后再取消，比较每次表单字段。测试清单第 1 行「封面」，第 2 行「插图 \| {"width": 42}」。另试「插图 \| !」和空白。 | AC-1202 只有一个入口。默认独立，拆分时显示清单，取消后不再发送。合法参数可解析，异常内容拒绝。 | 五档表单中 children 依次缺失、存在、缺失。Node 读到第二项 width 为 42，两份错误样例均抛错。独立项创建后 parent_id 为空。 | Chrome、Node、Python，业务 Agent 0，模型 0 次 | 通过 | [tests/layout.js](../../tests/layout.js)、[tests/render.cjs](../../tests/render.cjs)、[tests/test_task_groups.py](../../tests/test_task_groups.py) `test_attach_by_group_id_and_inherit_inputs` | 无 |
| T-011-04 追加、权限和整组拒绝 | 在主行点「添加子任务」。向「海报组」追加「放大」。切换只读成员。另用测试夹具尝试嵌套子项和无效主编号。 | AC-1202 追加禁止再次拆分，排在现有子项末尾。只读账号无追加入口，无效请求不留残缺记录。 | 追加弹窗无 splitTask，child_ids 顺序为第一张、第二张、放大。只读视图没有添加按钮，错误请求前后数据相同。 | Chrome、Node、Python，业务 Agent 0，模型 0 次 | 通过 | [tests/layout.js](../../tests/layout.js)、[tests/render.cjs](../../tests/render.cjs)、[tests/test_task_groups.py](../../tests/test_task_groups.py) `test_validation_is_atomic_including_expanded_template_size`、[tests/test_task_groups.py](../../tests/test_task_groups.py) `test_attach_by_group_id_and_inherit_inputs` | 无 |
| T-011-05 顶层分页和子项搜索 | 记录当前页码和末行编号，展开、收起 G-10001。搜索子编号 T-10468，再手动展开。 | AC-1203 展开不挤走顶层项。按子编号检索初始只出现所属主行，展开可见完整四项。 | 页码文字和末条顶层编号不变。搜索先返回一条收起的主行，再点开显示全组。Node 另查主、子名称和编号。 | Chrome、Node，业务 Agent 0，模型 0 次 | 通过 | [tests/layout.js](../../tests/layout.js)、[tests/render.cjs](../../tests/render.cjs) | 无 |
| T-011-06 执行队列独立 | 在任务中心展开组后切到调度队列，清空搜索并核对可见执行项。用虚拟节点对「旅行套图」的两条可执行项和一条暂缓项发起三次领取。 | AC-1203 队列仅列执行项。主任务不占名额，领取依据执行条件。 | Node 断言队列含子项、无主任务，行数与当前排队及运行数量一致。模拟执行端取得雪山、河谷，第三次为空。 | Node、Python 模拟执行端，业务 Agent 0，模型 0 次 | 通过 | [tests/render.cjs](../../tests/render.cjs)、[tests/test_task_groups.py](../../tests/test_task_groups.py) `test_independent_claim_progress_failure_and_retry` | 无 |

## 边界及回查

浏览器对真实页面处理函数和测试样例进行自动检查，未写入系统剪贴板。表单字段和提交后的业务结果分别由浏览器与 Python 夹具核对，没有从浏览器向业务服务提交表单。[后续人工核对步骤](../../docs/acceptance/F-011.md)。
