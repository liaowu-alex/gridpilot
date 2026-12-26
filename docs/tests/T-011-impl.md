# T-011 任务中心按层级展开子任务，统一新建入口 实现记录

- **测试文档**　[T-011.md](T-011.md)
- **记录方式**　此处仅记录 2.5.2 事后核对，后续复验在最上方追加差异。[逐用例报告](../../.sdd/test-reports/test-T-011.md)

## 第 1 次补录（2026-12-26，2.5.2 管理源码工作树）

2026-12-26 的 GridPilot 2.5.2 事后补录。保留[历史摘要](../../.sdd/test-reports/T-011.md)原文，未将本轮结果倒填为开发前记录。2.5.1 起以顶层列表和行内展开为准。2.5 的顶部主任务预览和分类标签已经移除。多条件联合筛选与导出归 T-012。

### 配置

| 项 | 实际值 | 在哪 |
|---|---|---|
| 运行环境 | Python 3.13.4、Flask 3.1.3、Node v24.14.0 | 本机解释器和 Node |
| 外部依赖 | 不调用业务 Agent、模型、GPU 或计费服务，模型温度和重试不适用 | 测试夹具及本地页面 |
| 样例 | 冬日旅行海报套图 G-10001，4 个子项，独立项 T-10481 | tests/test_layout.py、tests/layout.js |
| 视图 | 空库和本地测试两组，按顶层行分页，主任务不能勾选为执行项 | tests/test_render.py、tests/render.cjs |
| 表单 | 单入口，默认独立，拆分时才携带 children，追加只交 parent_id 和单项参数 | tests/layout.js、app/ops.py |

### 功能里的规则

顶层由主任务和无 parent_id 的任务组成。先分页再按 child_ids 顺序插入子项。展开不占分页名额，不改变可领取任务集合。编号点击与行点击分开，主行可展开，执行项打开详情。收起后清除隐藏选择。

### 代码里的程序规则，和测试文档对照

| 代码实际做的 | 测试文档对应项 | 处理 |
|---|---|---|
| 比较顶层数、缩进、相邻行位置、提交顺序和勾选集合。五档均通过。aria-expanded 从 false 到 true。子行位置、编号顺序和进度条与组内四项一致。重绘保留子行，收起清空所选并恢复原行数。 | T-011-01 / AC-1201 | 一致 |
| 比较点击目标与复制值、弹窗 id 及展开状态。复制替身收到 G-10001，提示「已复制 G-10001」，子行数仍为 0。独立项详情为 T-10481。子项详情编号等于首项，返回后主行保持展开。 | T-011-02 / AC-1201 | 一致 |
| 读取 FormData 并断言合法和非法清单的解析结果。五档表单中 children 依次缺失、存在、缺失。Node 读到第二项 width 为 42，两份错误样例均抛错。独立项创建后 parent_id 为空。 | T-011-03 / AC-1202 | 一致 |
| 检查表单、权限、编号合法性和追加后次序。追加弹窗无 splitTask，child_ids 顺序为第一张、第二张、放大。只读视图没有添加按钮，错误请求前后数据相同。 | T-011-04 / AC-1202 | 一致 |
| 比较展开前后分页值和命中后可见行数。页码文字和末条顶层编号不变。搜索先返回一条收起的主行，再点开显示全组。Node 另查主、子名称和编号。 | T-011-05 / AC-1203 | 一致 |
| 核对队列组成及模拟节点领取结果。Node 断言队列含子项、无主任务，行数与当前排队及运行数量一致。测试执行端取得雪山、河谷，第三次为空。 | T-011-06 / AC-1203 | 一致 |

### 验证证据

在项目根目录运行以下回归命令。

```sh
/Library/Frameworks/Python.framework/Versions/3.13/bin/python3 -B -m unittest discover -s tests -p 'test*.py'
```

本次补录启动时的工作树共收集 189 项，47.805 秒，退出码 0。T-012 更新暂缓汇总后，再次运行同一命令，191 项全部通过（29.871 秒）。中间三项关联失败及复跑结果见[回归附表](../../.sdd/test-reports/test-T-010.md#关联回归)。两轮均补查复制与独立项详情。在临时页面用捕获调用参数的函数代替 navigator.clipboard.writeText，点击 G-10001 的复制按钮后比对调用值、提示文字及子项数量，再点独立行读取弹窗编号。

布局验证另用 `/Library/Frameworks/Python.framework/Versions/3.13/bin/python3 -B tests/test_layout.py` 的同一 `preview()` 在 `127.0.0.1:7318` 临时提供页面。无头 Chrome 使用独立临时配置，以 `--dump-dom --virtual-time-budget=9000` 读取 `#summary`，默认和 `--force-prefers-reduced-motion` 两轮各 5 档通过。布局页使用测试数据，不连接工作区。初次使用的 8099 端口已占用。7318 首轮在退出时关闭方法有误，后续额外探针选择器也已更正。最终采集完整并关闭临时服务，退出码 0。

| 用例 | 测试或交付文件 | 本轮实际结果 |
|---|---|---|
| T-011-01 | [tests/layout.js](../../tests/layout.js)、[tests/render.cjs](../../tests/render.cjs) | 五档均通过。aria-expanded 从 false 到 true。子行位置、编号顺序和进度条与组内四项一致。重绘保留子行，收起清空所选并恢复原行数。 |
| T-011-02 | [tests/layout.js](../../tests/layout.js)、[tests/test_layout.py](../../tests/test_layout.py) | 复制替身收到 G-10001，提示「已复制 G-10001」，子行数仍为 0。独立项详情为 T-10481。子项详情编号等于首项，返回后主行保持展开。 |
| T-011-03 | [tests/layout.js](../../tests/layout.js)、[tests/render.cjs](../../tests/render.cjs)、[tests/test_task_groups.py](../../tests/test_task_groups.py) `test_attach_by_group_id_and_inherit_inputs` | 五档表单中 children 依次缺失、存在、缺失。Node 读到第二项 width 为 42，两份错误样例均抛错。独立项创建后 parent_id 为空。 |
| T-011-04 | [tests/layout.js](../../tests/layout.js)、[tests/render.cjs](../../tests/render.cjs)、[tests/test_task_groups.py](../../tests/test_task_groups.py) `test_validation_is_atomic_including_expanded_template_size`、[tests/test_task_groups.py](../../tests/test_task_groups.py) `test_attach_by_group_id_and_inherit_inputs` | 追加弹窗无 splitTask，child_ids 顺序为第一张、第二张、放大。只读视图没有添加按钮，错误请求前后数据相同。 |
| T-011-05 | [tests/layout.js](../../tests/layout.js)、[tests/render.cjs](../../tests/render.cjs) | 页码文字和末条顶层编号不变。搜索先返回一条收起的主行，再点开显示全组。Node 另查主、子名称和编号。 |
| T-011-06 | [tests/render.cjs](../../tests/render.cjs)、[tests/test_task_groups.py](../../tests/test_task_groups.py) `test_independent_claim_progress_failure_and_retry` | Node 断言队列含子项、无主任务，行数与当前排队及运行数量一致。测试执行端取得雪山、河谷，第三次为空。 |

浏览器对真实页面处理函数和测试样例进行自动检查，未写入系统剪贴板。表单字段和提交后的业务结果分别由浏览器与 Python 夹具核对，没有从浏览器向业务服务提交表单。当前记录对应补录时可读源码，未还原历史提交或声称比对过当年的测试文件。
