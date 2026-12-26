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
2. 在「工具管理」点「注册工具」。名称填「文本统计」，Key 填 `text.count`，选择「自定义 Worker」。把上表中的 JSON 分别填入默认输入和输出样例。填写变更原因，保存。
3. 在「服务器管理」登记节点，填写地址、并发上限和区域。纯 CPU 节点的 GPU 型号填 `CPU only`，显存填 `0`。在「绑定工具」勾选「文本统计」。新工具必须有明确的节点绑定。
4. 管理员在节点详情中签发令牌，记下节点 ID。不同环境或节点的令牌不可混用。请勿把令牌写入工具或模板。
5. 打开「工具详情 → 新建评测标准」，用上面的固定样例检查输出。将两项检查改为「等于」，分别填写 2 和 6，注意对应字段名称。试评通过后发布。日常处理不同文本时，请改用适当的类型和范围规则。
6. 在「新建模板」选择「文本统计」，Key 和默认输入会自动填入。保存模板，在「任务中心」用它提交一次，确认没有勾选「暂缓派发」。

### 用随附的 CPU 执行端处理一次

打开另一个 Bash 或 Zsh 终端，进入同一项目目录。下面按同机开发环境编写。替换节点 ID，等提示出现再输入令牌。脚本在子进程内使用凭据。

```sh
(
  export GCBD_URL=http://127.0.0.1:7312
  export GCBD_NODE_ID='替换为节点ID'
  printf '输入节点令牌并按回车 '
  read -rs GCBD_WORKER_TOKEN || exit 1
  printf '\n'
  export GCBD_WORKER_TOKEN
  python3 text_worker.py --once
)
```

[执行端示例](../text_worker.py)把 `text.count` 映射到本地 `count_text`，只接受一个字符串参数 `text`。`--once` 尝试领取一次，未领取时直接退出。省略它可持续轮询。若未领到任务，请检查派发状态、服务器绑定和上报的 Key。执行成功后，在评测中心按任务 ID 查看输出与两项判定。

## 3. 让执行端领取并回报

以下请求均为 POST，使用 `Content-Type: application/json` 和 `Authorization: Bearer <节点令牌>`。示例中的 `s1` 替换为本环境的节点编号。跨机通信使用 HTTPS。

| 接口 | 请求与处理 |
| --- | --- |
| `/api/worker/heartbeat` | 发送 `{"id":"s1","keys":["text.count"]}`。执行中也要持续上报。建议间隔 15 秒，可附带 `cpu`、`memory` 和 `usage` 使用率。 |
| `/api/worker/claim` | 有空位时发送 `{"id":"s1","keys":["text.count"]}`。响应的 `result` 为空对象时稍后再试。领到任务后保存 `result.id`、`result.attempt`、`result.key` 和 `result.input`。 |
| `/api/worker/report` | 带上节点编号、任务编号和原始轮次。执行时报告 `running`，结束时报告 `success` 或 `failed`，进度 0 到 100 只能递增或保持不变。 |

心跳里的 `keys` 声明当前实际支持的工具，传空列表表示暂时不接单，省略时按旧版节点配置匹配。领取请求中的 `keys` 只能进一步缩小本次范围。两处都最多允许 256 个互不重复的 Key。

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

Run `python3 run.py --mode live --env dev`. In the local development workspace on port 7312, register a custom Worker tool called `text.count`, using the input and output in the first table. Bind it to a CPU node and issue a token. Publish a standard for this Key, create a template by selecting the tool and submit a job.

Set `GCBD_URL` to `http://127.0.0.1:7312`, `GCBD_NODE_ID` to that node's ID and `GCBD_WORKER_TOKEN` to its token in a private shell. Run `python3 text_worker.py --once`. The bundled worker advertises `keys: ["text.count"]` and calls a local Python function. Reported Keys can narrow a node's configured capabilities. An empty list means no jobs. Workers that omit the field rely on the configured bindings.

Send JSON POST requests with the bearer token. Keep sending heartbeats while work runs. When a slot is free, claim a job, read the response's `result`, and dispatch its `key` to a registered handler. An empty object means no job is available. Validate the input and include the original task ID and attempt number in every report. See the [CPU integration test](../tests/test_cpu_worker.py) for a complete request sequence. It checks routing and verifies that a successful run can still fail output checks.
