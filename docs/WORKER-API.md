# 把自己的工具接入 GridPilot

[简体中文](../README.md) · [English](../README.en.md) · [ComfyUI 执行端](../WORKER.md)

GridPilot 负责排队、分配和验收。运行在服务器上的执行端（Worker）负责领取任务、调用你已有的程序并交回结果。提交后，系统为每项任务分配任务 ID（`id`）。任务 Key（`key`）标识工具类型，用于匹配节点能力和评测标准。多个任务可以共用同一个 Key。

下面用一个 CPU 文本统计工具走完这条路径。接入转写、转码或文档解析时，换成自己的任务类型、处理函数和输出标准即可。随附的 `worker.py` 专门处理 ComfyUI 工作流。

## 1. 约定任务与结果

| 约定 | 文本统计工具 |
| --- | --- |
| 任务 Key | `text.count` |
| 输入参数 | `{"text":"你好\n\nAI"}` |
| 输出结果 | `{"nonempty_lines":2,"characters":6}` |

这里的字符数包含两个换行符。对这条固定输入，在评测中心为 `text.count` 设置两条输出规则，分别检查 `nonempty_lines` 等于 2、`characters` 等于 6。实际业务请按输入约束设置[评测标准](QUALITY.md)，避免对所有文本套用这两个固定值。

## 2. 登记执行端

1. 用 `python3 run.py --mode live --env dev` 启动开发工作区。在本机打开 `http://127.0.0.1:7312/`，首次使用时创建管理员。测试模式只用本地预置数据，不接受执行端连接。
2. 在「服务器管理」登记节点，填写实际地址、并发上限和支持的任务类型。纯 CPU 节点可以在 GPU 型号填 `CPU only`，显存填 `0`。在「任务 Key 与权重」填 `text.count`。留空表示允许所有类型。
3. 进入节点详情，记下节点编号，签发该节点的独立令牌。将令牌存放在执行端的安全配置中。不同节点和环境的令牌不可混用。
4. 在评测中心发布标准。在「任务中心 → 新建任务」选择「自定义任务」，填入任务 Key `text.count` 和上面的 JSON 输入。节点令牌只用于执行端通信，提交任务需要工作区账号具备调度权限。

## 3. 让执行端领取并回报

以下请求均为 POST，使用 `Content-Type: application/json` 和 `Authorization: Bearer <节点令牌>`。示例中的 `s1` 替换为本环境的节点编号。跨机通信使用 HTTPS。

| 接口 | 请求与处理 |
| --- | --- |
| `/api/worker/heartbeat` | 发送 `{"id":"s1"}`。执行中也要持续上报。建议间隔 15 秒，可附带 `cpu`、`memory` 和 `usage` 使用率。 |
| `/api/worker/claim` | 有空位时发送 `{"id":"s1"}`。响应的 `result` 为空对象时稍后再试。领到任务后保存 `result.id`、`result.attempt`、`result.key` 和 `result.input`。 |
| `/api/worker/report` | 带上节点编号、任务编号和原始轮次。执行时报告 `running`，结束时报告 `success` 或 `failed`，进度 0 到 100 只能递增或保持不变。 |

只允许调用执行端明确注册的工具，先校验输入。不要把任务参数直接当作命令执行。以下是单次成功回报的内容，任务编号和轮次取自本次领取结果。

```json
{
  "id": "s1",
  "task": "T-10001",
  "attempt": 1,
  "status": "success",
  "progress": 100,
  "output": {"nonempty_lines": 2, "characters": 6}
}
```

节点心跳中断 90 秒后，管理台在下次检查时将节点标为离线，并将未完成任务标为失败。回报被拒时先核对任务是否已取消或重试，避免重复调用工具。

## 4. 验证任务分配和验收

装好项目依赖后，在仓库根目录运行[离线集成测试](../tests/test_cpu_worker.py)。

```sh
python3 -m unittest discover -s tests -p test_cpu_worker.py -v
```

测试在临时 SQLite 库里用 Flask 测试客户端调用上述接口，无需外部服务器。只支持 `pdf.extract` 的节点领不到文本任务。文本节点回报 6 个字符时两条规则都满足。刻意少报一个字符后，任务仍显示执行成功，评测结论变为未达标。

## English quick reference

Use a live development workspace on port 7312. Register a worker with the specific job types it can handle and issue a token for that node. Publish a standard for the same job type and submit a custom job from the dashboard.

Send JSON POST requests with the bearer token. Keep sending heartbeats while work runs. When a slot is free, claim a job, read the response's `result`, and dispatch its `key` to a registered handler. An empty object means no job is available. Validate the input and include the original task ID and attempt number in every report. See the [CPU integration test](../tests/test_cpu_worker.py) for a complete request sequence. It checks routing and verifies that a successful run can still fail output checks.
