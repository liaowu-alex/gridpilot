# GridPilot 2.5.3 · 多环境工作区、任务调度与回归评测

status: Implementation · 依据需求制定，待用户体验验收
specification: []

## 一、用户要完成什么

| [需求与验收](PRD.md) | 入口与结果 |
|---|---|
| REQ-001 · AC-101、AC-102、AC-103 | 在任务或评测详情对照同轮原图、成片和标准，留下复核意见 |
| REQ-002 · AC-201、AC-202、AC-203 | 重放独立轨迹，定位 Skill 层级、表行和产出偏差 |
| REQ-003 · AC-301、AC-302、AC-303 | 从[评测中心](http://127.0.0.1:7311/admin/evaluations)进入[回归测试](http://127.0.0.1:7311/admin/regression)，运行、查阅和导出版本化证据 |
| REQ-004 · AC-401、AC-402、AC-403 | 对照基线和候选，识别 Agent 交接、工具调用及最终保留字段的变化 |
| REQ-005 · AC-501、AC-502、AC-503 | 管理员按岗位或成员授权，服务端按有效权限返回数据、核对操作 |
| REQ-006 · AC-601、AC-602、AC-603 | 正式与测试账号分别登录，按环境隔离数据库及会话 |
| REQ-007 · AC-701、AC-702 | 登录、权限与卡片规范见[设计文档](../Design.doc)及[验收手册](acceptance/README.md) |
| REQ-008 · AC-801、AC-802、AC-803 | 用户名或邮箱登录，管理员核查改动原因、状态及前后差异 |
| REQ-009 · AC-901、AC-902、AC-903 | 顶栏切换开发、测试和生产环境，旧数据库按原模式升级 |
| REQ-010 · AC-1001、AC-1002、AC-1003 | 主任务汇总各项进度，可按编号查主任务、子任务和独立任务 |
| REQ-011 · AC-1101、AC-1102、AC-1103 | 在调度队列查看顺位、保护窗口和等级份额，管理员可调整策略 |
| REQ-012 · AC-1201、AC-1202、AC-1203 | 任务中心以主任务和独立任务分页，原地展开子项，从同一入口创建任务 |
| REQ-013 · AC-1301、AC-1302、AC-1303 | 暂缓独立计数，列表与导出共用执行项筛选，恢复后重新计时 |
| REQ-014 · AC-1401 至 AC-1403 | 复核同一原图生成的两段视频，分别记录结论 |
| REQ-015 · AC-1501 至 AC-1505 | 登记工具、绑定节点、从参数预设派发并按 Key 评测 |
| REQ-016 · AC-1601 至 AC-1605 | 查看视频模板和人像，按资产核对调用量、执行稳定性和成片 |

## 二、系统组成与交互方式

### 系统组成

原生 JS 渲染登录、授权、业务管理和评测界面，布局及原型入口见[界面约定](ui-style.md)。Flask 负责权限、素材和报告。纯 Python 评分器供网页与 CLI 共用。被测 Agent 由上游运行，本站只解析观测记录。自带示例只运行预置 Python 例程。

岗位预设来自 `app/access.py`。下表列出各岗位的基础授权，操作所需的依赖项会自动补齐。个人调整后以 `me.permissions` 为准。

| 岗位 | 预设权限（未展开依赖） | 服务器 |
|---|---|---|
| 管理员 `admin` | 全部业务权限及 `members.manage`、`tokens.manage` | 查看、管理和令牌 |
| 调度员 `operator` | `tasks.write`、`quality.review`、`lab.run`、`alerts.ack`、`assets.read` | 无 |
| 模板设计师 `designer` | `templates.write`、`assets.write` | 无 |
| 测试员 `tester` | `quality.review`、`quality.publish`、`lab.import`、`assets.read` | 无 |
| 运维员 `ops` | `servers.write`、`tools.write`、`tasks.read`、`alerts.ack` | 查看和管理 |
| 观察员 `viewer` | `tasks.read`、`templates.read`、`quality.read`、`lab.read` | 无 |

执行端独立使用节点凭据，仅可领取匹配任务、读取自己正在执行的任务素材，并按所属任务和轮次上报。成员权限不授予执行端身份。

| 相接 | 同步通道与数据 |
|---|---|
| 浏览器 ↔ Flask | API-001 元数据、API-002 文件与范围读取、API-003 复核、API-004 运行、API-005 历史、API-006 环境、API-007 任务、API-008 调度、API-009 工具、API-010 资产 |
| 执行端 → Flask | FLOW-002 心跳、领取和上报，API-011 取用素材及可选的 API-002 节点推送，独立校验节点凭据 |
| Flask ↔ SQLite | 各环境分别保存账号、节点、工作区快照、变更记录、评测、媒体及回归报告 |
| Flask 或 CLI → FLOW-001 | 本地传入数据集和观测，返回逐例报告，示例读取随包说明和路由表 |

网页 POST 沿用会话与 `X-CSRF-Token`，节点请求使用 Bearer 令牌。下列评测与回归接口除上传、文件读取和 JSON 附件下载外均使用 JSON，成功响应为 200 和 `{"ok":true,"result":…}`，失败见第五节。网页操作见[验收手册](acceptance/README.md)。

### API-001 查同轮素材 · REQ-001

| 项 | 约定 |
|---|---|
| 触发与入口 | [示例直达](http://127.0.0.1:7311/admin/evaluations?task=T-10446&attempt=1)按 task 和 attempt 定位记录。网页 GET `/api/evaluations/<record_id>` 查详情，再为成功轮次 GET `/api/evaluations/<record_id>/media`。record_id 为评测记录 ID |
| 规则与状态 | 需要 `quality.read`。核对工作区和记录轮次。引用资产库的人像或模板原片另需 `assets.read`。仅本地测试库指定 img2vid 预置项（T-10446 的第 1 轮）绑定样片并标为测试素材 |
| 响应与外部 | 无外部服务。无资料时返回 `{"ok":true,"result":{"input":null,"output":null}}`，有资料时对应侧含 `name`、`mime`、`size`（字节）、`source`（demo、worker、upload、asset）及同源 `url`。401 要求登录 |

| 技术验收点 | 场景与预期 | 关联 |
|---|---|---|
| API-001-TC1 | 预置项可见同首帧原图和静音视频。正式记录缺侧显示原因，刷新不串轮 | AC-101、103 / D-001 |

### API-002 上传与播放 · REQ-001

| 项 | 约定 |
|---|---|
| 触发与入口 | 浏览器 POST 或 GET、HEAD `/api/evaluations/<record_id>/media/<side>`，side 为 input 或 output。上传用 multipart，文件字段为 `file`。节点 POST `/api/worker/media/<side>`，另带节点 `id`、`task`、`attempt` |
| 规则与状态 | 浏览器读取需 `quality.read`，上传需 `quality.review`。节点仅在显式启用后解析指定根目录下的常规文件，拒绝绝对路径、越界和符号链接逃逸。服务端检查归属、轮次、扩展名、声明类型、大小和容器结构。节点提交的产出文件名须与本轮 files 中某项的文件名相符。仅执行成功、未人工复核且该侧为空时允许关联，不可替换 |
| 响应与外部 | 上传返回单侧元数据，错轮、格式无效或过大拒绝写入。浏览器原生解码，GET 每次鉴权，整文件 200，单段如 `Range: bytes=0-9` 返回 206、Content-Range 与十字节，越界 416。加载或解码失败提示核对源文件 |

| 技术验收点 | 场景与预期 | 关联 |
|---|---|---|
| API-002-TC1 | 未登录读取、默认观察员写入、节点越界取件或错轮推送均不能取得或更改文件 | AC-102 / D-001 |
| API-002-TC2 | 上传后重读，两侧独立，图片可放大、视频可暂停跳转，窄屏输入在先 | AC-101、AC-102、AC-103 |

### API-003 提交复核 · REQ-001

| 项 | 约定 |
|---|---|
| 触发与入口 | 同屏查看标准和素材后 POST `/api/action/quality.review`，如 `{"id":"E1","passed":false,"note":"首帧不符"}` |
| 规则与状态 | 提交待复核项需 `quality.review`，`passed` 为布尔值，`note` 必填且最多 1500 字符。网页在通过前检查加载状态，服务端对 img2vid 人工通过强制核对同轮图和视频。缺侧可退回，提交后不能再补传。需要人工验收的标准必须填写人工复核依据 |
| 响应与外部 | 返回更新后的评测摘要，记录复核人、时间、意见和结论。并发旧提交返回 400，刷新显示已保存结论。无外部调用 |

| 技术验收点 | 场景与预期 | 关联 |
|---|---|---|
| API-003-TC1 | 两人对同一待复核项提交，仅首次生效，任务执行状态不变 | AC-103 |

### FLOW-001 执行与比较 · REQ-002、004

- 触发与入口由网页或离线 CLI 调用 `app/regression.py` 中的 `validate_dataset(data)` 和 `run(dataset, baseline, candidate)`。三项均为解析后的 JSON 数据，返回 Report。示例由 `app/scenarios.py` 的 `demo_bundle()` 提供同构输入。
- 规则由程序判定。白名单例程读随包 SKILL.md、CSV，依输入分支，记录各次实际调用及结果。对外部观测只做校验。按用例关联，检查版本、重复 ID、父节点先于子节点、环、深度和规模。按节点类型、名称和同名出现次序匹配，再检查调用顺序及父引用，单独核对节点类型、名称、表路径和行、交接内容、节点输出与最终规则。报告标明位置、期望和实际。完整轨迹中的漏调或多调判偏差，证据不可得单列。
- 状态与约定为两侧分别评分后比较，按目标、保护两组分别计新修复、原有退步、持续失败、持续通过和证据不足。关键退步独立阻断。实际输入不符会使该例不可比，缺整侧、模型或配置不同会使整组不可比。提示词版本与摘要冲突会提示核查。详见[数据协议](regression-schema.md)。无外部服务，结构错误直接返回原因，无持久副作用。

| 技术验收点 | 场景与预期 | 关联 |
|---|---|---|
| FLOW-001-TC1 | 单 Skill 与三层调用覆盖边界两侧，替换表行、错父、重复、越权、错中间值均可定位，正确终值不能抵消 | AC-201、202、401 |
| FLOW-001-TC2 | 非法父链或未知版本拒绝，缺一侧报证据不足。同输入重复评分结论一致 | AC-203、403 |
| FLOW-001-TC3 | 只补费用的目标修复，同时日期或收件人保护项退步，显示各自原因并阻断 | AC-402 / D-002 |

### API-004 导入与运行 · REQ-002～004

| 项 | 约定 |
|---|---|
| 触发与入口 | `/admin/regression` 或 `/#lab` 发起 POST `/api/lab/run`。持有 `lab.run` 的成员发送 `{"demo":true}` 运行 v1 对 v2 的示例，或发送 `{"demo":true,"variant":"fee_only"}` 运行同基线与 v3 的对照。导入 Bundle 对象需 `lab.import`，文件内容作为 JSON 请求体 |
| 规则与状态 | 请求体上限 4 MiB，紧凑包上限 2 MiB。运行 FLOW-001 后，检查归档正文不超过 16 MiB，写入事务中复核身份和有效权限。同一数据集 ID 和版本拒绝不同内容，重复执行追加新记录 |
| 响应与外部 | 返回归档对象（含 Report 与原始 Bundle）。结构错误或版本冲突 400，越权 403，均不写入。业务失败或证据不足正常留档。无模型调用 |

| 技术验收点 | 场景与预期 | 关联 |
|---|---|---|
| API-004-TC1 | 默认观察员不能运行，默认调度员不能导入对照包，测试员可导入。非法包不入库，重复运行留两份记录 | AC-203、301～303 / D-002 |

### API-005 历史与导出 · REQ-003、004

| 项 | 约定 |
|---|---|
| 触发与入口 | 打开回归页 GET `/api/lab?offset=0`，选择记录 GET `/api/lab/<ref>`，ref 为运行 ID。GET `/api/lab/example` 生成未保存示例 |
| 规则与状态 | 读取历史、预览和下载均需 `lab.read`。默认打开最新记录，无历史时展示示例。网页「导出报告」保存当前归档对象，「提示词与配置 → 导出对照包」只保存 bundle。在详情 URL 追加 `?download=report` 或 `?download=bundle`，服务器返回原始 JSON 附件。已存记录直接读库，未入库示例按需重新生成 |
| 响应与外部 | 列表返回 `items` 与 `more`，按写入倒序每页最多 50 条。详情返回归档对象，失效 ID 返回 400。示例返回 id=example、source=preview 和归档正文，不写历史 |

| 技术验收点 | 场景与预期 | 关联 |
|---|---|---|
| API-005-TC1 | 重启后按 ID 读回旧报告，导出与历史一致，生产合格率未变化 | AC-301、AC-302、AC-303、402～403 |

### API-006 环境和登录态 · REQ-009

| 模式 | 开发 dev | 测试 test | 生产 prod |
|---|---|---|---|
| live | 7312 · `dev.sqlite3` | 7313 · `test.sqlite3` | **默认** 7310 · `live.sqlite3` |
| demo | 7314 · `demo-dev.sqlite3` | **默认** 7311 · `demo.sqlite3` | 7315 · `demo-prod.sqlite3` |
| 本地测试初始凭据 | `demo-dev-accounts.txt` | `demo-accounts.txt` | `demo-prod-accounts.txt` |

- 文件相对项目 `instance/`。`run.py` 在启动时从 `WORKSPACES` 选择环境，监听 `127.0.0.1`。`--all` 为当前模式的三个服务先预留端口，再打开数据库。任一端口冲突时释放已预留端口，启动中止。单环境可用 `--env` 或 `--environment` 指定，`--port` 只变更监听端口。`--import-dir` 仅用于单个真实环境的空工作区。
- 页面 `data-environment` 标识当前环境。登录后的 `GET /api/state` 返回 `environment` 和同模式的 `environments` 数组，各项为 `id`、`label`、`port`。顶栏链接使用当前协议、主机、目标端口和当前页面的哈希。其他环境按默认端口生成链接，不检查服务是否启动。切换环境通过浏览器导航完成。
- 每个库的 `config` 保存 `mode`、`environment` 和会话签名密钥。启动和新建连接时检查归属。仅旧版 `live` 库可补写 `prod`，旧版 `demo` 库可补写 `test`。旧测试库中未修改的预置任务可补齐主子关系和产品信息，保留本地新建任务与已有账号。运行时不按请求字段选择库。
- 六个会话 Cookie 分别以工作区名区分，名称为 `gridpilot_` 加数据库文件主名，短横线改为下划线。同一主机的浏览器可能跨端口发送 Cookie，当前服务只读取自身名称并验证自身签名和账号版本。网页 POST 检查会话防伪令牌及请求提供的 `Origin`。执行端令牌仅在目标库校验，测试模式禁止真实节点接入。

### API-007 创建和按编号查询任务 · REQ-010

具备 `tasks.write` 的成员向 `POST /api/action/task.create` 提交任务。普通模式继续支持单条任务。下面的 JSON 使用公共参数创建一个主任务和两个暂停的子任务，第二项用独立输入替换全部公共输入。

```json
{
  "name": "海边画册",
  "key": "txt2img",
  "product": "default",
  "held": true,
  "input": {"prompt": "海上日出"},
  "children": [
    {"name": "封面"},
    {"name": "插图", "input": {"prompt": "灯塔下的小船"}}
  ]
}
```

| 调用 | 输入与返回 |
|---|---|
| 创建主任务 | `children` 为 1 至 100 个对象。返回 `result.id` 为新主任务的 `G-…` 编号，`result.child_ids` 按提交顺序列出各项的 `T-…` 编号。返回体含下述主任务汇总字段 |
| 添加子任务 | 同一创建接口发送 `{"parent_id":"G-10001","name":"封底","key":"txt2img","held":true}`，编号替换为本环境已存在的主任务编号。返回新增执行项。需自行指定类型或模板，原创建请求的公共参数不作为后续默认值 |
| 创建独立任务 | 省略 `children` 和 `parent_id`，返回单条执行项。旧数据缺少 `parent_id` 时按独立任务处理 |
| `GET /api/tasks/<task_id>` | 需要 `tasks.read`。传实际主任务编号返回摘要，传子任务或独立任务编号返回执行项。先查现有任务，避免旧版导入编号冲突。成功返回 `{"ok":true,"result":…}`，未登录 401、权限不足 403、未找到 404 |
| `GET /api/state` | 有 `tasks.read` 时，`groups` 返回主任务汇总，`tasks` 返回执行项。按权限投影输入、模板、节点、输出和评测版本 |

子项必须有自己的 `name`，可覆盖同次请求中的 `key`、`template`、`input`、`product`、`priority`、`server`、`held`、`priority_card`、`asset_ids`。禁止嵌套主任务、在子项内另传父编号或同时提交 `parent_id` 与 `children`。请求体上限 512 KiB，单项 JSON 输入不超过 256 KiB，同次创建展开模板后输入合计不超过 512 KiB。校验全组后事务写入，失败时不留半组。主任务编号与已有任务、组编号避重。

`task.update`、`task.cancel`、`task.retry` 和 `task.batch` 作用于执行项。追加时可关联已有主任务，更新时不能改挂。指定节点同时要求 `servers.read`。管理员才能传 `priority_card`，包括批量和嵌套子项。子项覆盖公共产品编号时，不继承其他产品的优先卡，需由管理员在该项明确授权。主任务汇总、状态优先次序和字段见第三节。

### UI-02 任务中心的展开列表 · REQ-012

2.5.1 沿用 API-007 和工作区现有数据格式。列表展示和展开状态由网页处理，主任务继续只负责汇总，调度队列仍以可执行的任务为单位。

1. **组织列表。** 用 `tasks` 中的编号索引执行项。主任务摘要与没有 `parent_id` 的独立任务组成顶层列表。首次进入只显示顶层行，移除顶部主任务预览及分类标签。
2. **搜索和分页。** 搜索匹配子任务时保留所属主任务。分页总数和每页条数只统计命中的顶层任务。按当前页取出顶层行后，再将展开组的全部子项按 `child_ids` 顺序插到主任务行下方。搜索命中子项不会自动展开，也不会裁掉同组其他子项。
3. **行操作。** 点击主任务行切换展开和收起，点击子任务或独立任务行打开任务详情。任务名称和编号分列，编号复制与「添加子任务」独立处理，避免同时触发行点击。
4. **创建。** 「新建任务」默认按独立任务提交。勾选「拆分为子任务」时显示清单，随 `task.create` 发送 `children`。从主任务行追加时发送该组的 `parent_id`。沿用 `tasks.write` 和字段级权限检查。

| 技术验收点 | 场景与预期 | 关联 |
|---|---|---|
| UI-02-TC1 | 反复展开收起，逐项核对提交顺序、缩进、编号、状态与进度。复制编号不改变展开状态，执行项可打开详情 | AC-1201 |
| UI-02-TC2 | 同一新建表单分别提交独立任务和子任务清单。从原主任务行追加，检查新增项的父编号 | AC-1202 |
| UI-02-TC3 | 按子编号搜索保留主行，点击后展示所有同组子项。页尾展开不移动其他顶层任务，队列顺位与展开无关 | AC-1203 |

### API-008 调度策略与预览 · REQ-011

- 有 `tasks.read` 时，`GET /api/state` 同时提供 `scheduler`、`schedule_revision` 和 `queue_preview`。无服务器查看权限时，阻塞原因仅提示暂停或等待可用资源。内部轮转计数不返回浏览器。
- 管理员提交 `POST /api/action/scheduler.update`，请求为 `{"revision":0,"config":…}`。用当前 `schedule_revision` 和完整策略替换示例值，表单必填变更原因。成功返回 `result.revision` 和 `result.config`。版本过期、内容未改、删掉仍被任一任务引用的产品或范围无效均返回 400。更新在工作区事务中写入变更记录，下一次领取使用新策略。
- 每条预览包括 `id`、`product`、`product_name`、`tier`、`weight`、`priority_card`、`rank`、`wait_seconds`、`effective_priority`、`protected`、`next_boost_at`、`reason` 和 `blocked`。顺位从 1 起，暂停或没有匹配节点时为空。下一次提权或进入保护的时刻以 Unix 秒表示，已保护或暂停时为空。
- 预览冻结时间，使用在线且启用节点的能力并集，假设槽位陆续释放，自动分配任务取最高适用类型权重。每个产品先排序一次，在记账副本上逐项模拟，预览本身不推进轮次。本地测试状态请求可另行推进虚拟执行，预置样例按固定等待时间展示，调整或重试后按实时计时。

### FLOW-002 领取、上报与重试 · REQ-010、REQ-011

1. 真实节点以本环境的令牌调用 `POST /api/worker/heartbeat`、`/api/worker/claim` 和 `/api/worker/report`。虚拟节点通过 `monitor.simulate` 调用同一领取逻辑，仅处理可模拟的执行项。详见[执行端协议](../WORKER.md)。
2. `ops._worker` 检查节点在线、启用和并发，`scheduler.pick` 过滤暂停、绑定和类型不符的执行项。对每个可领取等级组合独立做平滑加权轮询，同级竞争中选最久未被派发的产品。在该产品内按保护、优先卡、普通顺序选任务。独占机会不消耗同级竞争的轮转次数。
3. 受保护任务按本轮入队时间先后执行。其余同类任务先比较有效优先级，再比较节点的类型权重和入队时间。每等一个提权间隔升一级，最高 4 级。优先卡不会改变等级或产品的份额。切换产品时若未明确重新授卡，清除原产品的卡。
4. 成功领取后在同一事务内更新轮转计数、固定评测标准版本、记录节点并进入 `running`。空领无记账。只按成功领取次数分配机会，不按耗时或 GPU 秒结算。不会抢占执行中任务，参考顺位不保证开工时间。
5. 上报必须匹配执行项编号、节点和当前轮次，拒绝进度倒退。失败或取消的执行项可重试，保留主任务关系和编号，轮次加一。恢复派发和重试都会重置 `queued_at`。详见[公式、边界与测试结果](SCHEDULER.md)。

| 技术验收点 | 场景与预期 | 关联 |
|---|---|---|
| API-006-TC1 | 同时运行两种模式，验证六套数据库、会话与三份本地测试密码分离，旧库拒绝跨环境打开 | AC-901～903 |
| API-007-TC1 | 创建、追加、按编号查询、单项重试和跨权限读取。错误子项使整组回滚 | AC-1001～1003 |
| API-008-TC1 | 核对预览前后轮次、策略冲突、越权更新和审计差异 | AC-1103 |
| FLOW-002-TC1 | 连续积压时 100 次领取按 50、30、20 分配。保护窗口到达后新卡不能超过先入队的受保护任务 | AC-1101～1102 |

### 操作流程与调用时序

```mermaid
flowchart TD
  A[评测中心] --> B[评测详情]
  B --> C{素材齐备}
  C -->|否| D[提示缺失或补传]
  D --> B
  C -->|是| E[核对标准并复核]
  A --> F[回归页]
  F --> G[选择本地测试或导入观测]
  G --> H{数据有效}
  H -->|否| I[指出错误并修正]
  I --> G
  H -->|是| J[逐例比较并查看阻断原因]
  J --> K[历史与导出]
```

```mermaid
sequenceDiagram
  actor U as 复核人
  participant W as 网页
  participant F as Flask
  participant S as SQLite
  participant R as 本地评分器
  U->>W: 查看同轮产出
  W->>F: API-001 / API-002 同步读取
  F->>S: 检查权限与记录
  F-->>W: 返回元数据和授权片段或缺失提示
  opt 提交复核
    W->>F: API-003
    F->>S: 条件写入
    F-->>W: 结论或冲突提示
  end
  U->>W: 发起回归
  W->>F: API-004 同步提交
  F->>R: FLOW-001
  alt 数据无效
    R-->>F: 校验原因
    F-->>W: 提示修正
  else 完成评分
    R-->>F: 各例结论及差异
    F->>S: 追加报告
    F-->>W: 展示报告
    W->>F: API-005 重读
    F->>S: 查历史
    F-->>W: 报告供导出
  end
```

## 三、数据与类型

| 实体 | 内容和约束 | 归属与生命周期 |
|---|---|---|
| 主任务 | `id`、`name`、`owner`、`created`。读取时派生 `updated`、`child_ids`、`total`、`counts`、`progress`、`status` | `workspace.data.groups` 仅存主任务基础信息。更新时间取子项最大值，总进度按各子项当前进度的算术平均值向下取整。暂缓排队项单计为 `held`，状态按 `running`、`queued`、`held`、`failed`、`cancelled`、`success` 取第一个非空分类 |
| 执行项 | 独立任务和子任务均有编号和轮次。子项通过 `parent_id` 关联主任务。`product` 为产品编号，`priority_card` 为布尔值，`priority` 为 1 至 4 的整数 | `workspace.data.tasks` 保存输入快照和当前执行状态。旧任务缺省使用 `default`、无卡、以创建时间作为入队时间。主任务不单独领取或生成评测 |
| 调度策略 | `products` 为产品编号、名称和等级的列表，`weights` 默认为 `{"P1":5,"P2":3,"P3":2}`。`aging_seconds` 默认为 300，`protection_seconds` 默认为 900 | `workspace.data.scheduler` 保存策略，`schedule_revision` 初始为 0，`_schedule_credit` 保存轮转账目。权重、产品集合或等级变化时重置计数。取值范围见[调度规则](SCHEDULER.md) |
| Media | 评测 ID 字符串、轮次正整数、侧枚举共同组成主键。保存 MIME、文件名、来源和 BLOB，按内容计算字节数。原图收 PNG、JPEG、WebP，img2vid 产出收 MP4、WebM，其他产出也收上述图片。每份最多 32 MiB | media 独立表，随工作区保存。质量状态仍由 quality 管理 |
| Bundle | dataset、baseline、candidate 三部分。数据集有版本、唯一用例 ID、分组、关键标识、输入、顺序步骤与父引用、节点和最终规则 | 纯数据，`lab_versions(name, version, fingerprint)` 保存数据集 ID、版本和按键排序的紧凑 JSON 的 SHA-256 |
| 观测 | 两侧各自记录用例 ID、实际输入、提示词版本及摘要、模型和配置标识、顺序节点、父引用、输出。缺项不得用预期补齐 | 示例或运行器产生，评分器只读 |
| Report | `dataset`、`baseline`、`candidate` 元数据，`cases`、`summary`、`recommendation`、`reasons`、`warnings` | 评分器返回值。网页归档在 `report` 下，CLI 将运行信息直接加到报告顶层 |
| 网页归档 | `head` 含 id、actor、at、source（demo 或 import）、name、version、verdict。正文字段为 report、bundle、prompts（导入时为 null）、dataset_hash | `lab_runs(id, head, body)` 逐次追加。详情合并摘要和正文。重置本地测试会清空该库的 media、lab_versions 和 lab_runs |

## 四、提示词与输出约束

模型调用不适用。提示词变更是被测条件，注明测试数据的来源。外部轨迹来自接入方，报告无法证明未记录的行为或单独确认变更因果。

## 五、失败与恢复

单侧播放失败不影响另一侧和已有意见。节点推送失败保留任务结果。单例业务偏差照常归档，结构无效或写库失败整次回滚。网页错误沿用 `{"ok":false,"error":"请重新登录"}`，401 重新登录，403 核查权限，400 修正输入，413 减小文件，登录遇 429 时按 `Retry-After` 提示等待。数据库沿用现有等待上限。断开不保证取消服务端提交，先重查记录再决定是否重试，写请求不自动重发。复核意见会进入操作日志，勿填写密钥，导入包先脱敏。

## 六、本地组织与运行

沿用项目 `specification: []`，仅采用 `specification/core/{security,naming,env-policy}.md`。原 Flask 应用增量扩展，不加 clean-architecture 或 Agent 编排依赖。分层沿用项目模块职责，无另选后端规范。

- `app/__init__.py` 组装，`app/media.py` 用 `register(app,account,AccessDenied)` 接入，`worker.py` 可选推送。`demo-media/original.png` 与 `demo-media/result.mp4` 仅供预置项。
- `app/lab.py` 管权限与归档，`app/regression.py` 管评分，`app/scenarios.py` 管本地示例。`app/static/quality.js` 和 `app/static/lab.js` 分别展示产出和回归报告。`app/static/media-ui.js` 处理上传和播放，`app/static/evidence.css` 定义布局。测试放 `tests/`。
- `run.py` 管理环境和端口，`app/store.py` 管理数据库归属和事务，`app/ops.py` 校验任务并处理领取，`app/task_groups.py` 汇总主任务，`app/scheduler.py` 负责排序和轮转，`app/dispatch.py` 投影预览及保存策略。`app/static/dispatch.js` 和 `dispatch.css` 提供环境、主子任务和调度交互。
- 项目根目录用 Python 3.11+、Flask >=3.1.3,<4 与内置 SQLite。`DEMO` 默认关闭，接口和数据库映射见 API-006。无新增外部服务、密钥或费用。现有 ComfyUI 执行端为可选项，配置见 [WORKER](../WORKER.md)。

| 验证方式 | 操作 |
|---|---|
| 启动 | `python3 run.py --mode live --all` 或 `启动工作区.command` 启动真实三环境。`python3 run.py --mode test --all` 或 `启动测试.command` 启动测试模式的三个环境。独立副本可用 `python3 run.py --env dev --port 8099` 单独启动开发环境 |
| 离线回归 | `python3 regress.py --demo` 预期退出 1（示例含关键退步）。`python3 regress.py --export-demo bundle.json` 导出新文件，`python3 regress.py bundle.json` 重放。CLI 不写网页历史。详见[回归指南](EVALS.md) |
| 体检 | 使用对应本地测试环境的管理员账号和密码登录，访问 `/#tasks`、`/#queue` 和 `/#quality`，核对环境、主子关系、调度规则、回归入口和预置素材 |
| 操作 | 浏览器复核和导出，Flask 测试客户端核查权限与 Range，离线 CLI 对比示例与错误包 |
| 证据 | 留界面、状态码、导出 JSON 与测试退出码，重启核对报告 ID |
| 清理 | 停止临时进程，仅清理隔离测试库，保留脱敏证据 |
| 回归命令 | `python3 -m unittest discover -s tests -v`，预期退出 0，包含 2.1 兼容检查 |

无新增开发前置服务。实现选择和待验事项见[决策记录](decisions.md)。

## 2.3 访问控制与视图

### AUTH-01 登录与隔离 · REQ-006

- 单环境启动时，正式服务默认监听 `127.0.0.1:7310`，本地测试默认监听 `127.0.0.1:7311`。完整环境清单见 API-006。未登录时，`GET /api/state` 只返回登录、初始化、模式和防伪令牌等信息，不返回业务记录。`GET /api/auth/status` 用于检查登录状态，已登录时返回成员 ID、角色与权限。
- 正式库没有账号时，`POST /api/auth/setup` 接收 `username`、`email`、`password` 并创建首个管理员。界面检查两次密码一致后提交。已有账号时 `POST /api/auth/login` 使用用户名或邮箱和密码。账号停用或凭据错误返回 403。相同来源和用户名连续失败达到限制时返回 429。
- 两种服务都通过 `POST /api/auth/login` 验证用户名或邮箱和密码。`POST /api/auth/logout` 注销。`POST /api/auth/demo` 拒绝旧的身份选择。本地测试 `/demo/<id>/` 重定向至根路径，旧会话需重新登录。
- 预置本地测试成员首次分配独立随机密码，数据库仅保存密码哈希，初始凭据只写入对应环境的属主可读写文件。三个真实环境均由用户创建首位管理员。

### ACL-01 权限依赖与数据范围 · REQ-005

- 服务端从账号记录解析每次请求的有效权限。业务操作依赖同模块查看权限。调度任务还依赖 `templates.read`，导入回归还依赖 `lab.run`。评测发布和复核可分别授予，操作日志用 `events.read`。成员和节点令牌管理仅管理员可用。
- `GET /api/state` 按模块过滤列表和监控指标。任务字段中的节点、输入与模板、产出与评测版本分别依赖 `servers.read`、`templates.read`、`quality.read`。评测详情独立使用 `quality.read`，其中的节点标识仍需服务器查看权限。素材和报告按各自模块鉴权。操作日志隐藏无权查看的详情。
- 创建任务可自动分配。指定或变更节点同时要求 `tasks.write` 与 `servers.read`。调整优先级或暂停时省略 `server` 会保留原绑定。告警除自身权限外还需相应来源的查看权限。

### ACL-02 成员变更 · REQ-005

管理员状态包括 `policy.roles`、`policy.requires` 和各成员的有效权限。网页通过 `POST /api/action/<action>` 提交下列操作。

| action | 字段与效果 |
|---|---|
| `member.create` | 接收用户名、邮箱、初始密码、角色和可选的 `permissions`。角色默认 `viewer` |
| `member.update` | 按 `id` 调整 `role`、`permissions` 或布尔值 `active`。仅变更启停状态保留原授权 |
| `member.password` | 按 `id` 为其他成员重置 `password` |
| `account.update` | 成员提供当前密码 `current`、邮箱及可选的新密码，更新自己的资料 |

`accounts.permissions` 为 NULL 时跟随岗位预设，空数组表示未分配业务权限。自定义列表替代预设，服务端补齐依赖。管理员不可单独裁剪其权限，也不能在成员管理中修改自己。修改他人角色、授权、账号状态或重置密码会递增账号版本，使旧会话失效。更新自己的个人资料时同步刷新当前会话版本。

### UI-01 页面与验收 · REQ-007

- `auth-ui.js` 渲染首次初始化及账号密码登录。`permissions.js` 根据有效权限生成工作入口、权限明细和授权表单。卡片按行等高，操作区底部对齐，窄屏按内容换行。详见[设计文档](../Design.doc)。
- 验证使用 Flask 临时正式与测试数据库、Node 视图测试、实际工作区浏览器预览和压缩包独立重放。

## 2.4 变更记录 · REQ-008

- 管理员从 `/#audit` 或 `/admin/audit` 打开。`GET /api/audit` 接收 q、status、action、limit、offset，默认 30 条，上限 100 条，网页每页 20 条。返回 items、total 和 more，未登录返回 401，其他岗位返回 403。
- 浏览器通过 `X-Change-Reason` 提交经 encodeURIComponent 处理的原因，最多 200 字。关键配置表单必填。人工复核从意见取值。无填写或触发脱敏过滤时记录系统摘要，详情标明来源。
- 同一 SQLite 事务内读取授权、节点、任务或标准的必要前值和后值并写入 `audit_log`。操作回滚后单独保存失败摘要。账号凭据、输入内容、原始文件、完整轨迹和服务器地址不作为差异存档。更新输入参数时保留变更的字段名。
- 自 2.4 起覆盖管理员创建、人工业务写入、关联素材、回归归档与恢复测试数据。仅查看、登录退出、当前浏览器偏好、自动采样和节点请求不计入。当前版本没有设置自动清理期限。日志与业务数据一起备份，不提供防篡改保证。

## UI-03 状态、筛选和导出 · REQ-013

API-007 持久层仍将暂缓记录为 queued 且 held 为真。只在读取汇总、显示、筛选和导出时转成 held，不改历史数据和领取协议。counts.queued 排除暂缓，仍可能受节点可用性限制。六类数量之和须等于 total。失败项与暂缓项并存时汇总为暂缓，失败数仍可见。

对每条执行项计算完整匹配条件，主任务文本只参与搜索。列表按具有匹配项的顶层任务分页，展开时显示全部子项，CSV 按同一匹配结果跨页输出。组级状态只作概览，不代替执行项筛选。恢复和重试通过原有 API 重新计时。回归覆盖全暂缓、混合状态、组合条件跨子项、恢复与重试。

### UI-03 补充边界

翻页、筛选、收起、状态刷新及发起批量操作时，选中编号须仍在当前页可见且匹配的执行项内。仅余部分匹配时只对有效项展示确认，全部失效时中止。服务端保留原来的整批校验。主任务、导航、总览和新趋势采样的排队数均排除暂停。历史趋势点不追溯修改。

## 同源视频匹配与复核 · REQ-014

GET /api/evaluations/<id>/media 保持 result.input 和 result.output，顶层 comparison 为 null 或仅含配对评测 id 与 output 元数据。只在当前工作区、当前主任务下检查不同子任务的最新轮次，要求同一工具、同一标准版本且执行成功。按 SQLite 中绑定的原图原始字节比较，排除同名不同图、未绑定视频或存在多个相符候选的情况。配对结果不复制文件、不写库。另一个详情仍经 quality.read 权限投影。所有视频继续使用受保护的分段读取。

同一时间轴以秒为单位，从两片公共区间开始同步。可用同帧率时按帧定位。切换复核对象只切换表单，播放节点不重新挂载。提交调用一次 quality.review，记录编号来自选中对象。后端按原有权限和版本检查，单条保存，单条审计。

## API-009 工具登记与派发 · REQ-015

工具随工作区快照保存在各环境的 SQLite 库中。工具 ID 标识登记记录，任务 Key 标识可重复调用的工具，任务 ID 标识单次任务。管理台只保存配置，执行端维护可调用程序和工作流的映射。

| 接口 | 约定 |
|---|---|
| `GET /api/state` | 按 `tools.read` 返回 `tools`。条目包含 `id`、`key`、`name`、`kind`、`description`、`input`、`output`、`enabled` 和 `legacy`。工作区以 `tools_managed` 标明是否启用登记校验 |
| `POST /api/action/tool.create` | 需要 `tools.write`。新 Key 区分大小写，仅限英文字母、数字、点、短横线和下划线，最长 128 个字符。调用方式为 `worker` 或 `comfyui`。默认输入和输出示例均为 JSON 对象 |
| `POST /api/action/tool.update` | 按工具 ID 修改配置或切换启用状态。保留原 Key。创建和修改沿用配置变更记录及原因 |
| `POST /api/worker/heartbeat` | 可附 `keys` 数组，列出本机可执行的 Key，最多 256 项且不能重复。节点记录为 `reported_keys`。空数组表示没有可用工具，省略时按旧协议处理 |
| `POST /api/worker/claim` | 可附 `keys` 进一步缩小本次领取范围。保持节点鉴权、并发和排队顺序检查 |

- **API-009-TC1** 升级时从旧模板和节点能力提取 Key，不从历史任务采集参数。仅从节点获得的条目需同时具备服务器查看权限才能看见。首次注册工具或保存旧条目后，新模板、新任务和新增节点绑定均须使用已登记且启用的工具。未编辑的旧条目仍按原有方式匹配节点。
- **API-009-TC2** 模板存一份可编辑的默认输入，提交时再存一份任务输入。模板 Key 与提交 Key 必须一致。工具的调用方式只用于说明如何接入，服务端不根据模板内容启动程序。
- **API-009-TC3** 对新登记的工具，调度预览与领取都要求节点显式绑定该 Key。执行端声明的可用 Key 只能缩小范围。普通执行端按本地处理函数表调用，ComfyUI 执行端按 `workflows` 查找工作流并校验参数。见[接入说明](WORKER-API.md)和[工作流配置](../WORKER.md)。
- **API-009-TC4** 领取时按 Key 固定评测版本。上报时核对节点、任务 ID 和轮次，按[已发布规则](QUALITY.md)判断结果。实际输出与登记时的示例分别保存。
- **API-009-TC5** `tools.write` 依赖 `tools.read`。模板设计师可读取可选工具，查看节点仍需 `servers.read`，绑定工具另需 `servers.write`。停用阻止新调用和重试，不删除队列、运行记录或旧评测。

## API-010 资产登记与轮次统计 · REQ-016

旧版参数预设仍使用 `templates`、`template` 和 `templates.*`，界面称为「任务工具（Tools）」。服务器绑定和任务 Key 仍由「工具管理」维护。视频模板和人像各有独立的资产 ID。

| 接口 | 约定 |
|---|---|
| `POST /api/assets` | 以 multipart 提交 `file`、`kind`、`name` 和 `description`，使用会话、CSRF 令牌和变更原因。视频模板为 `video`，人像为 `portrait` |
| `GET /api/state` | 根据权限返回 `assets`。条目包含资产 ID、分类、名称、说明、启用状态、文件信息、预览地址与统计数据。文件字节不随状态轮询 |
| `GET /api/assets/<id>/file` | 根据当前工作区和 `assets.read` 校验访问。视频支持分段读取 |
| `POST /api/action/asset.update` | 提交 `id` 和要更新的 `name`、`description` 或 `enabled`。替换原文件需另建资产，以保留历史 |
| `POST /api/action/task.create` | 可附 `asset_ids` 数组，可选一个视频模板和一个人像。关联属于实际执行项，父级汇总不另算调用 |

- **API-010-TC1** 上传验证文件类型、内容和大小，单份上限 32 MiB。视频限 MP4 或 WebM，人像限 PNG、JPEG 或 WebP。资产按所在工作区保存，停用后保留文件、记录和关联。
- **API-010-TC2** 服务端校验引用的权限、分类、数量、存在性和可用状态。已停用资产不能用于新任务或重试。重新启用后重试保留关联。资产 ID 用于管理台追踪。执行端按 API-011 单独读取所选文件，工具原有的 `input` 保持不变。
- **API-010-TC3** 每个资产按任务 ID 与轮次去重。调用量为成功、失败、执行中和启动后取消的次数之和。执行稳定性为成功次数除以成功与失败次数之和。运行中按开始时间，已结束按结束时间计算近 7 天的窗口。每条资产分别统计，跨资产求和可能重复计算同时关联两类资产的任务。
- **API-010-TC4** `stats.all` 与 `stats.week` 分别汇总全部与近 7 天的 `calls`、`success`、`failed`、`running`、`cancelled`。评测结论不改变执行统计。成片沿用对应评测 ID 和轮次的受保护媒体接口。无评测或文件时展示缺失状态。
- **API-010-TC5** `assets.write` 依赖 `assets.read`。资产读取不授予任务或评测权限。历史记录只接受明确的资产 ID 关联，禁止按文件名、任务名或工具 Key 推断。仅在本地测试工作区将预置短片「晨谷热气球」与明确标记为测试数据的 `T-10446` 关联。

## API-011 执行端按轮次领取素材 · REQ-017

| 操作 | 约定 |
|---|---|
| `GET /api/state` | 具有 `tasks.write` 和 `assets.read` 的成员可通过 `asset_modes` 查到在线、已启用且明确绑定工具的节点所声明的输入组合。各节点的类型单独匹配。 |
| `POST /api/worker/heartbeat` 和 `POST /api/worker/claim` | 示例请求为 `{"id":"s1","keys":["video.overlay"],"asset_inputs":{"video.overlay":["video","portrait"]}}`。同一 Key 所需的素材类型不可重复。 |
| 领取结果 | `result.assets` 按素材类型分别给出资产 `id`、下载路径 `url`、媒体类型 `mime` 和字节数 `size`。节点无需用户会话。 |
| `GET /api/worker/assets/<task>/<attempt>/<kind>` | 按执行项和轮次在当前工作区查出指定类型的文件。成功后返回文件字节。示例为 `/api/worker/assets/T-10001/1/video`。 |
| `POST /api/worker/media/output` | 任务成功后按 API-002 上传对应成片。与取得输入素材的接口分开。 |
| `GET /api/evaluations/<record_id>/media` | 成功轮次返回本轮成片。有 `assets.read` 的评测查看成员还可获取 `input` 对应的人像、`template_video` 对应的视频模板，来源为 `asset`。原件沿用工作区资产地址。对素材任务给出合格结论需同时具备 `quality.review` 和 `assets.read`。 |

- **API-011-TC1** 提交使用 `asset_ids`。服务端按当前工作区资产的 `kind` 解析 `video` 与 `portrait`，不依赖数组顺序、文件名或工具 Key。主任务只汇总，领取和回传均使用实际执行项 ID。旧版仅统计的关联需复制成新任务并重新确认，不能直接发送。
- **API-011-TC2** 执行端在心跳和领取请求中通过 `keys` 和 `asset_inputs` 声明每个工具所需的素材。带素材任务必须匹配同一节点的显式绑定、已上报类型和本次领取能力。缺少类型、多报类型或无法处理素材时不可领取。
- **API-011-TC3** 下载使用管理台同源相对路径和 `Authorization: Bearer <节点令牌>`。服务端核对本工作区、任务归属、执行状态、轮次和类型。任务结束、取消或重试后，旧地址失效。节点不能用这个凭据读取成员预览接口。
- **API-011-TC4** 两类执行端分别核对所需素材、类型和长度，下载失败时不提交模型调用。ComfyUI 从受信任的本地配置读取 `asset_bindings`，每次执行使用独立临时文件，不能由任务参数指定文件路径或远程网址。
- **API-011-TC5** 执行端先报告任务状态与输出文件名，再以同一执行项 ID 和轮次提交成片。沿用 API-002 的文件名和权限检查。未回传文件时保留缺失状态，不用原片代替。

完整请求示例和本地 CPU 验证见[执行端接口](WORKER-API.md#按任务领取视频和人像)。
