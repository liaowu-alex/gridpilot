# T-012 主任务汇总、筛选、派发独立复验

2026-12-26，GridPilot 2.5.2，变更基线 gp252fix。**自动复验通过。8 组用例全部通过，失败 0，阻塞 0，未通过清单为空。** 3 条 AC 均有对应断言。原 4 个失败及 BUG-013 的两项补充复现均已转为通过。原生浏览器保存、截图和用户确认不计入自动结论。

## 环境和执行记录

- 在 gridpilot 项目目录使用 Python 3.13.4、Node v24.14.0。Python 路径为 `/Library/Frameworks/Python.framework/Versions/3.13/bin/python3`。使用内存工作区、隔离 SQLite、Flask 测试客户端、Node VM。无常驻服务、远程实例或付费模型参与 T-012。
- 核对 [REQ-013](../../docs/PRD.md#L127)、[UI-03](../../docs/tech-spec.md#L337)、[主任务状态](../../docs/ui-style.md#L28) 和 [T-012 用例](../../docs/tests/T-012.md)。T-011 为 passed。原复现输入和期望保留。技术规则及文件指纹见[实现记录](../../docs/tests/T-012-impl.md)。
- 修复后先按原测试运行 `python3 -B -m unittest -v tests.test_task_groups tests.test_render`，15/15 通过，1.236 秒。按授权补充计数、全选及批量读回后再次执行，16/16 通过，2.264 秒。
- 再运行 `python3 -B -m unittest discover -s tests -p 'test*.py' -v`，192/192 通过，36.451 秒，退出 0，无跳过。包含旧版组查询、任务展开、权限、队列和节点流程。未另行手动走查其他功能。
- `ruff check --no-cache tests/test_task_groups.py` 和 `node --check tests/render.cjs` 通过。复验时 `tests/test_task_groups.py` 与 `tests/render.cjs` 的 SHA-256 前 12 位分别为 `2e3d3c9532f9`、`20488b3635cb`。

### 追加文件验证

- 以上 192 项全量结果来自文件验证加入前。本次补充 1 项独立测试，包含 3 个名称变体。首次调试时虚拟文档缺少读取页面元信息的 querySelector，未到达导出。补齐空元信息后，文件单测 1/1 通过。最后运行 `python3 -B -m unittest tests.test_task_groups tests.test_render`，17/17 通过，3.217 秒，退出 0。此轮仅运行定向测试。
- `ruff check --no-cache tests/test_render.py` 与 `node --check tests/export_csv.cjs` 通过。两个文件的 SHA-256 前 12 位为 `0645d87eec77` 和 `f29c5654661e`。临时目录随测试释放。

### BUG-013 补充复现

交叉检查后新增两个独立断言。复现命令为 `python3 -B -m unittest tests.test_render.RenderTests.test_demo_views tests.test_task_groups.GroupTests.test_T012_AC1301_trend_excludes_held_without_rewriting_history`。两项分别执行，各自失败。前端仅捕获确认窗口的参数，未提交批量写入。趋势采样只读写测试内存对象。

### BUG-013 独立复验

复现脚本的两个文件指纹均未改变。先运行上一节两项失败用例，2/2 通过，0.370 秒。再运行 `python3 -B -m unittest -v tests.test_task_groups tests.test_render`，18/18 通过，2.426 秒，退出 0，无跳过。覆盖 T-012-01 至 T-012-08。Ruff 检查两份 Python 测试及 monitor.py，Node 语法检查 render.cjs、views.js、control.js，均通过。此轮只跑定向，完整回归由主代理单独记录。

## 逐例证据

无对话输入，输入列为实际测试数据与程序操作。T-012-03 使用真实列表、筛选、CSV 行生成和全选处理函数，模拟 DOM 选择器、页面刷新和保存器。T-012-06 单独运行真实保存器，以内存锚点接收文件。虚拟工作节点只验证领取与上报，不生成图像。每行模型调用次数均为零。

| 案例与轮次 | 每轮输入 | 预期和 AC | 实际输出要点 | 调用及模型次数 | 结论 | 证据 | 失败归属及理由 |
|---|---|---|---|---|---|---|---|
| T-012-01 修复前 | 图册下封面、插图均设 held | AC-1301 主任务 held | 主任务 queued | Python，0 | 失败 | [汇总断言](../../tests/test_task_groups.py#L52) | T-012 汇总混入暂停项 |
| T-012-02 修复前 | 雪山失败、河谷成功、森林暂缓 | AC-1301 主任务 held | 主任务 queued | Python，0 | 失败 | [混合状态](../../tests/test_task_groups.py#L153) | T-012 原始 queued 参与汇总 |
| T-012-03 修复前 | 排队中加 pausewick | AC-1302 列表与 CSV 均为空 | CSV 空，列表仍有 G-81001 | Node VM，0 | 失败 | [组合筛选](../../tests/render.cjs#L122) | T-012 主状态替代了子项状态 |
| T-012-04 修复前 | 两项暂停，仅恢复封面 | AC-1303 queued 为 1 | queued 为 2 | Python，0 | 失败 | [领取与计数](../../tests/test_task_groups.py#L117) | T-012 暂停项重复进入排队数 |
| T-012-01 复验 gp252fix | 创建全暂停图册。前端分别计数全暂停和仅封面排队的两项 | AC-1301 暂停独计 | 主任务 held，held 2、queued 0，总数 2。混合时客户端各 1 | Python、Node VM，0 | 通过 | [后端](../../tests/test_task_groups.py#L52)、[前端](../../tests/render.cjs#L70) | — |
| T-012-02 复验 gp252fix | 从六种状态依次去掉最高优先状态。重跑雪山、河谷、森林混合案例 | AC-1301 状态顺序及计数互斥 | 依次 running、queued、held、failed、cancelled、success。混合案例显示 held，解除暂停并完成后显示 failed | Python，0 | 通过 | [互斥计数](../../tests/test_task_groups.py#L64)、[混合重试](../../tests/test_task_groups.py#L153) | — |
| T-012-03 复验 gp252fix | G-81001 下 T-81001 排队、image、节点 A、4。T-81002 暂停、pausewick、节点 B、1。逐一测试名称、编号、负责人及组合筛选 | AC-1302 全部条件同项命中，保留上下文，只选择和导出命中项 | 11 组中 5 组无命中，6 组命中。排队加 pausewick 的列表和 CSV 均为空。暂停加 pausewick 命中插图，展开显示封面和插图，仅插图被选中和导出，取消全选归零。仅搜主名导出两项 | Node VM，0 | 通过 | [筛选与全选断言](../../tests/render.cjs#L76)、[全部输入](../../tests/render.cjs#L114) | — |
| T-012-04 复验 gp252fix | 暂停两项，恢复封面→领取→失败→重试→完成，再恢复并完成插图 | AC-1303 不派发暂缓项，重试保留编号与关系 | 可领数 0→1。封面第 2 轮仍属原组，插图未恢复时空领。完成后主任务 success，进度 100%。混合案例重试进度 66%，旧轮次上报被拒 | 内存调度与节点上报，0 | 通过 | [领取顺序](../../tests/test_task_groups.py#L117)、[进度与轮次](../../tests/test_task_groups.py#L178) | — |
| T-012-05 新增复验 gp252fix | 批量图册下两项依次批量暂停、恢复、取消、重试。每次读取 /api/state 和 /api/tasks/主编号 | AC-1303 列表与详情一致，轮次和编号可追溯 | 四轮主状态为 held、queued、cancelled、queued，每轮相应计数均为 2，进度 0，最后轮次为 2。子项原始暂停标识和所属编号正确 | Flask 测试客户端、临时 SQLite，0 | 通过 | [批量读回](../../tests/test_task_groups.py#L380) | — |
| T-012-06 文件补验 gp252fix | 海边画册的封面、插图和追加的封底均暂停。展开并按 T-10003 筛选。封底名称依次用 `封底`、`封底,"海风"`、`=封底,"海风"` | AC-1302 只有命中项进入 CSV，保留父编号、中文和状态。特殊字段可安全读回 | 3 份实际 Blob 经临时文件读回，每份仅表头和 T-10003 一条记录，G-10001、海边画册、已暂停均一致。UTF-8 BOM、CRLF、逗号及双引号转义正确，等号前有保护单引号 | Node Blob、Python csv，0 | 通过 | [导出](../../tests/export_csv.cjs)、[写入并严格解析](../../tests/test_render.py#L76) | — |
| T-012-07 BUG-013 修复前 | 排队筛选选中 T-90001、T-90002，第一项转运行后重绘。另从第一页翻页，或在重绘前发起批量取消 | AC-1302、AC-1303 失效项退出选择。换页清空，批量只确认有效编号，全失效不确认 | 重绘和换页仍保留两项。取消确认仍接收两项，全失效时仍收到 T-90001 | Node VM，0 | 失败 | [刷新、翻页和批量](../../tests/render.cjs#L136) | T-012 未对已选编号重新核对可见性 |
| T-012-08 BUG-013 修复前 | 先存一条排队 3 的历史点，随后全暂停、仅恢复封面、领取封面，各采样一次 | AC-1301 新采样的排队、运行数依次为 (0,0)、(1,0)、(0,1)，历史不变 | 新采样为 (3,0)、(3,0)、(2,1)，历史原样 | Python 内存调度，0 | 失败 | [采样断言](../../tests/test_task_groups.py#L84) | T-012 趋势按原始 queued 计数 |
| T-012-07 BUG-013 独立复验 | 筛选排队并选中 T-90001、T-90002，轮询时前者转为运行。另测翻到第 2 页、新状态尚未重绘时触发取消，以及唯一选中项失效 | AC-1302、AC-1303 只保留本页可见且匹配的勾选项，禁止空确认 | 轮询重绘后仅剩 T-90002，提示已选 1 项。翻页后无勾选且批量栏消失。重绘前触发取消只带 T-90002。全部失效时已选 0 项，未调用确认窗口 | Node VM，0 | 通过 | [刷新、翻页和批量](../../tests/render.cjs#L135) | — |
| T-012-08 BUG-013 独立复验 | 保留排队为 3 的历史点，随后全暂停、仅恢复封面、再领取封面，间隔 60 秒采样 | AC-1301 仅未暂停的排队任务进入新采样，已有记录不重算 | 新采样的排队、运行数依次为 (0,0)、(1,0)、(0,1)。历史点仍为 (3,0)，每次采样前后任务记录完全相同 | Python 内存调度，0 | 通过 | [趋势采样](../../tests/test_task_groups.py#L84) | — |

## 浏览器复核记录

据主代理实测，Safari 在临时库创建海边画册的封面、插图，追加封底后刷新，主行显示「3 已暂停」。复制粘贴主编号 G-10001 和子编号 T-10003 均正确。按 T-10003 筛选展开，封面、插图、封底按序显示，仅封底可选。导出唤起 Safari 的下载权限窗口，主代理取消，未改本机授权。该浏览器操作未作为自动测试计数。

## 复查边界

[验收手册](../../docs/acceptance/F-012.md)记录实际断言、复查入口和注意事项。主行沿用 `.tree-toggle`、`.tree-progress`，子项沿用 `.tree-child-name`，已暂停沿用紫色。列表按提交顺序展开。文件字节已在临时目录核对，未验证 Safari 下载目录写入或用户主观体验。无待用户决定的断言差异。
