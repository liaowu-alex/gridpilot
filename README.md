**简体中文** · [English](README.en.md)

# GridPilot

<picture><img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&amp;logoColor=white" alt="Python 3.11+"></picture>
<picture><img src="https://img.shields.io/badge/Flask-3.1-20232A?logo=flask&amp;logoColor=white" alt="Flask 3.1"></picture>
<picture><img src="https://img.shields.io/badge/SQLite-local-035A8B?logo=sqlite&amp;logoColor=white" alt="SQLite"></picture>
<picture><img src="https://img.shields.io/badge/Worker-API-4053D7" alt="Worker API"></picture>

**GridPilot 是一个跨工具、跨产品的服务器任务调度与产出评测平台。** 多个产品共用一批服务器时，你可以在同一个工作区查看谁在排队、哪台机器能接单，以及每次执行的结果是否符合要求。

比如，语音转写还在排队，视频转码又来了加急单，另一台服务器只会解析文档。GridPilot 先按任务类型和并发空位筛选，再按产品权重、加急资格和等待时间安排顺序。工具由服务器上的执行端调用，返回的结果按各自的标准验收。

<picture><img src="https://cdn.jsdelivr.net/gh/liaowu-alex/gridpilot@2cc13ad257d99bc6904b201a48450b2e007996ae/docs/screenshots/overview.png" alt="运行总览，展示在线服务器、排队任务、GPU 利用率与任务状态分布" width="100%"></picture>

[接入自己的工具](docs/WORKER-API.md) · [调度规则](docs/SCHEDULER.md) · [产出评测](docs/QUALITY.md) · [Agent 回归测试](docs/EVALS.md) · [使用指南](GUIDE.md)

## 在本机启动测试模式

测试模式使用预置任务和虚拟节点，截图中的负载和任务记录来自这套测试数据。只需 Python 3.11 或更高版本，无需 GPU 或模型。

在 macOS 或 Linux 上运行以下命令。

```sh
git clone https://github.com/liaowu-alex/gridpilot.git
cd gridpilot
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r requirements.txt
python3 run.py --mode test
```

在浏览器打开 `http://127.0.0.1:7311/`，新建测试库的管理员账号是 `ops_admin`。在登录页展开「在哪里查看测试账号？」可找到本机生成的初始密码文件。已有工作区沿用原账号和密码。

## 视频模板与人像资产

在「新建任务」里选择一条视频模板和一张人像。真实环境的执行节点领取任务时，会收到分别指向这两份素材的受保护链接。你只需要选择文件，无需手填网址。到[资产库](GUIDE.md#资产库)可以按模板查看近 7 天或全部时间的调用量、执行成功率、成片和评测结论。

想先跑通一条任务，可以[用 CPU 合成画中画视频](docs/WORKER-API.md#按任务领取视频和人像)。已有模型工作流时，按[ComfyUI 配置](WORKER.md#把视频模板和人像接到工作流)将两份素材映射到输入节点。测试模式使用虚拟节点，不向外发送素材。

<picture><img src="docs/screenshots/asset-library.png" alt="视频模板详情，展示原片、调用量、执行成功率和每一轮的评测状态" width="100%"></picture>

## 工具管理与任务工具

以「文本统计」为例。运维员把工具登记为 `text.count`，在服务器上把这个 Key 对应到本地的 [`count_text` 函数](text_worker.py)，再给节点勾选「文本统计」。工具详情可以核对哪些服务器已绑定、哪些执行端上报了这个 Key，以及当前使用的评测标准。

<picture><img src="https://cdn.jsdelivr.net/gh/liaowu-alex/gridpilot@2cc13ad257d99bc6904b201a48450b2e007996ae/docs/screenshots/tools.png" alt="工具管理，查看文本统计和图像工具的任务 Key、绑定服务器、参数预设和评测版本" width="100%"></picture>

在「任务工具 · Tools」中新建一份常用配置，选择「文本统计」，系统自动填入只读 Key 和默认 JSON。修改参数只影响这份配置。截图里的文本统计工具按[接入指南](docs/WORKER-API.md)添加，初始测试库自带七个图像与视频工具。

<picture><img src="https://cdn.jsdelivr.net/gh/liaowu-alex/gridpilot@2cc13ad257d99bc6904b201a48450b2e007996ae/docs/screenshots/template-tool.png" alt="选择文本统计，自动填入 text.count 和默认输入" width="100%"></picture>

## 从提交到验收

### 1. 展开主任务，逐项查看进度

在「任务中心」搜索 `T-10482`，展开「冬日旅行海报套图」。**任务名称、任务 ID、任务 Key** 各占一列。ID `T-10482` 用来追踪这张海报的进度和结果，Key `txt2img` 用来匹配文生图执行端和评测标准。点击 ID 或 Key 就能复制，搜索 Key 可以找出同类任务。

这组海报同时用到文生图和放大工具，主任务行显示「2 种 Key」。展开后可以逐项核对每个子任务用的是 `txt2img` 还是 `upscale`。

<picture><img src="https://cdn.jsdelivr.net/gh/liaowu-alex/gridpilot@2cc13ad257d99bc6904b201a48450b2e007996ae/docs/screenshots/tasks.png" alt="任务中心展开冬日旅行海报套图，分列显示各子任务的名称、任务 ID、任务 Key 和进度" width="100%"></picture>

### 2. 看懂加急任务为什么还在排队

默认策略把 P1、P2、P3 三档产品的启动机会按 **5 ∶ 3 ∶ 2** 分配，前提是三档都有当前节点能执行的任务。权重按启动次数计算，实际占用服务器的时间取决于任务时长。

优先卡只在所属产品内生效。同一产品内，默认等待满 15 分钟的任务会进入等待保护，排在新到的优先卡任务之前。管理员可以调整权重和等待窗口。[查看调度算法](docs/SCHEDULER.md)

<picture><img src="https://cdn.jsdelivr.net/gh/liaowu-alex/gridpilot@2cc13ad257d99bc6904b201a48450b2e007996ae/docs/screenshots/queue.png" alt="调度队列，展示产品权重、优先卡、等待提权和等待保护" width="100%"></picture>

### 3. 看哪台服务器有空位

先看服务器是否在线、支持哪些任务类型，还有几个并发空位。任务一直在等时，检查是否暂停派发、绑定了其他节点，或缺少能处理这种任务的执行端。

<picture><img src="https://cdn.jsdelivr.net/gh/liaowu-alex/gridpilot@2cc13ad257d99bc6904b201a48450b2e007996ae/docs/screenshots/servers.png" alt="服务器管理，展示 GPU 型号、利用率、运行任务数和最近心跳" width="100%"></picture>

### 4. 区分「执行成功」和「产出合格」

在「评测中心 → 评测记录」搜索 `T-10373`。这张海报已经生成，但宽度只有 960 像素，低于要求的 1,024 像素。评测中心保留当时的标准版本、自动检查结果和人工意见，每次重试单独记录。

<picture><img src="https://cdn.jsdelivr.net/gh/liaowu-alex/gridpilot@2cc13ad257d99bc6904b201a48450b2e007996ae/docs/screenshots/quality-records.png" alt="评测中心按海报筛选，区分执行失败、待复核、未达标与合格" width="100%"></picture>

同样的检查也适用于结构化数据。[CPU 文本统计用例](tests/test_cpu_worker.py)要求返回字符数和非空行数。即使工具正常结束，少报一个字符也会被标记为未达标。

### 5. 改完提示词，检查旧功能有没有受影响

报销助手补全费用时，把已经确认的日期从 5 月 3 日改成了 5 月 5 日。在「回归测试」运行一组用例后，点「原有退步」查看变动字段和调用路径。

<picture><img src="https://cdn.jsdelivr.net/gh/liaowu-alex/gridpilot@2cc13ad257d99bc6904b201a48450b2e007996ae/docs/screenshots/regression.png" alt="回归测试，两版通过数相同，候选版因改动受保护日期而被阻断" width="100%"></picture>

评测自己的 Skill、工具或多 Agent 流程时，先[采集运行轨迹](docs/CAPTURE.md)，再[导入两版记录](docs/EVALS.md)，对照输入、调用顺序和最终输出。

### 6. 按岗位授权，保留变更记录

从管理员、调度员、模板设计师、测试员、运维员、观察员六个岗位开始，再按成员调整。例如，给模板设计师单独开放「服务器查看」，就能看负载，同时保留对节点配置和令牌管理的限制。管理员可以查到谁在何时调整了权限、为什么改和变更结果。

<picture><img src="https://cdn.jsdelivr.net/gh/liaowu-alex/gridpilot@2cc13ad257d99bc6904b201a48450b2e007996ae/docs/screenshots/roles.png" alt="角色权限，展示六个岗位在任务、参数预设、评测、回归与服务器上的默认授权" width="100%"></picture>

## 让服务器执行自己的工具

1. 运行 `python3 run.py --mode live --env dev`，打开 [本地开发工作区](http://127.0.0.1:7312/) 并创建管理员。在「工具管理」登记名称、Key、调用方式、默认输入和输出样例。
2. 在「服务器管理」勾选该工具并签发节点令牌。按 [Worker API](docs/WORKER-API.md) 启动 [CPU 文本执行端](text_worker.py)、[CPU 视频执行端](video_worker.py) 或 [ComfyUI 执行端](WORKER.md)。实际程序和工作流由执行端在本机配置。
3. 在工具详情中建立并试评[评测标准](docs/QUALITY.md)，通过任务工具提交任务。按任务 ID 查进度和验收结果，按 Key 查同类调用。

**升级已有工作区时**，旧版仅用于统计的素材关联不会自动交付。若要使用这些文件，请复制为新任务并重新确认所选素材。首次注册或编辑工具后，新建任务工具和新提交的任务都需要使用已登记且启用的 Key。请先检查旧工具和节点绑定，详见[升级说明](GUIDE.md#工具管理与旧工作区)。

默认服务只监听本机，使用 Flask 开发服务器和 SQLite，适合本地试用与小规模验证。不要将开发服务器直接暴露到公网。跨机接入请使用 HTTPS，妥善保管节点令牌。[环境与权限说明](GUIDE.md#选择环境)

## 测试与文档

```sh
python3 -m unittest discover -s tests -v
node --test tests/media_sync.cjs
```

建议安装 Node.js 22 或更新版本，以覆盖页面渲染和同步播放测试。启动管理台只需要 Python 和项目依赖。

[使用指南](GUIDE.md) · [验收手册](docs/acceptance/README.md) · [数据迁移](docs/MIGRATION.md) · [项目来源与示例素材](NOTICE.md)
