# 把自己的工具接入 GridPilot

[简体中文](../README.md) · [English](../README.en.md) · [ComfyUI 执行端](../WORKER.md)

GridPilot 负责排队、分配和验收。运行在服务器上的执行端（Worker）负责领取任务、调用你已有的程序并交回结果。提交后，系统为每项任务分配任务 ID（`id`）。任务 Key（`key`）标识工具类型，用于匹配节点能力和评测标准。多个任务可以共用同一个 Key。

要让节点收到视频模板和人像，可以直接看[视频合成步骤](#按任务领取视频和人像)。下面先用一个 CPU 文本统计工具走完基础流程。接入转写、转码或文档解析时，换成自己的任务类型、处理函数和输出标准即可。随附的 `worker.py` 专门处理 ComfyUI 工作流。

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
4. 管理员在节点详情中签发令牌，记下节点 ID。不同环境或节点的令牌不可混用。请勿把令牌写入工具或任务参数。
5. 打开「工具详情 → 新建评测标准」，用上面的固定样例检查输出。将两项检查改为「等于」，分别填写 2 和 6，注意对应字段名称。试评通过后发布。日常处理不同文本时，请改用适当的类型和范围规则。
6. 在「任务工具」点「新建任务工具」，选择「文本统计」，Key 和默认输入会自动填入。保存后在「任务中心」提交一次，确认没有勾选「暂缓派发」。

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

## 按任务领取视频和人像

同一位用户可以把一段短片配上两张不同的图片，交给同一台机器处理。分辨这两次请求需要知道三件事。

| 标识 | 示例 | 作用 |
| --- | --- | --- |
| 任务 Key | `video.overlay` | 选择本机处理程序 |
| 任务 ID 和轮次 | `T-10001` 第 1 次 | 确定本次执行，重试时轮次递增 |
| 资产 ID 与类型 | `video` 和 `portrait` 各指向一份资产 | 选择这次执行所用的具体文件 |

任务 ID 就能定位这次选择。即使视频原先由另一条任务生成，复用时也要选定库中的具体文件。链接中 `#` 后的片段不会传到服务器，时间戳也无法确定素材归属。

### 先用 CPU 生成一段画中画视频

随附的 [video_worker.py](../video_worker.py) 把人像位置的图片叠加到视频一角，可直接验证取材、处理和回传。它使用 OpenCV 合成静音视频，不需要 GPU 或生成模型。

1. **进入开发库**。安装[项目依赖](../GUIDE.md#先在本机试一遍)，运行 `python3 run.py --mode live --env dev`。在[开发工作区](http://127.0.0.1:7312/)用管理员账号登录。测试模式的端口 7311 不接受真实节点。
2. **登记工具和节点**。在「工具管理」注册自定义 Worker，Key 填 `video.overlay`，默认输入填 `{"corner":"bottom-right"}`，输出样例可填 `{"files":["result.mp4"],"width":1280,"height":720,"frames":120}`。在「服务器管理」登记一台并发为 1 的 CPU 节点，明确勾选这个工具并签发令牌。即使旧节点此前允许所有工具，也需要明确绑定这个 Key。
3. **准备输入**。在「资产库」分别上传一条短视频和一张已获授权的图片。初次测试可使用仓库里的 [result.mp4](../demo-media/result.mp4) 与 [original.png](../demo-media/original.png)，后者用作人像位置的测试图片。每份文件最多 32 MiB。此示例支持不超过 30 秒、帧率 1 至 60、单边至少 32 像素且总像素数不超过 1920 × 1080 的短片。
4. **提交任务**。在「新建任务」选择 `video.overlay`，分别选中视频模板和人像，记下任务 ID。输入可用 `{}`，也可设置 `corner` 为 `top-left`、`top-right`、`bottom-left` 或 `bottom-right`。不填素材路径和令牌。
5. **启动执行端**。在同一台机器的另一个终端进入项目目录，激活虚拟环境。OpenCV 需要支持 H.264 编码。若当前已安装支持该编码的 OpenCV 和 NumPy，可跳过安装命令。以下命令适用于 Bash 或 Zsh，节点令牌只在本次子进程中使用。

```sh
python3 -m pip install opencv-python-headless numpy
(
  export GCBD_URL=http://127.0.0.1:7312
  export GCBD_NODE_ID='替换为节点ID'
  printf '输入节点令牌并按回车 '
  read -rs GCBD_WORKER_TOKEN || exit 1
  printf '\n'
  export GCBD_WORKER_TOKEN
  python3 video_worker.py --once
)
```

6. **核对结果**。在「评测中心」按任务 ID 打开这一轮，播放回传的 MP4。核对背景来自所选模板，角落图片来自所选人像。可换一组图片再次提交并对照两条输出。评测页按资产权限引用原始图片和视频模板，不重复上传。成片会包含选定的图片，有评测查看权限的成员可以看到成片。

用上述两份仓库样例在本机直接运行合成函数，输出可解码的 1280 × 720 静音 MP4，共 120 帧。此结果验证了 CPU 合成，模型推理需要另配工作流。

想在临时数据库里自动核对两组素材，可安装上述依赖后运行下面的[本地 HTTP 测试](../tests/test_delivery.py)。它使用随机本机端口、临时节点和测试图案，不会连接已有服务器。

```sh
GCBD_VIDEO_INTEGRATION=1 python3 -B -m unittest discover -s tests -p 'test_delivery.py' -v
```

### 自己实现素材下载

**声明输入**。心跳和领取均发送以下 JSON。每个工具声明它实际需要的全部类型，顺序不限。只接受视频的工具填 `["video"]`。普通文本工具不需要这个字段。每次心跳都应保留声明。

```json
{
  "id": "s1",
  "keys": ["video.overlay"],
  "asset_inputs": {"video.overlay": ["video", "portrait"]}
}
```

**读取分配结果**。下面只列出 `POST /api/worker/claim` 返回的 `result` 关键字段。示例 ID、大小和轮次仅供说明。实际以响应为准。

```json
{
  "id": "T-10001",
  "attempt": 1,
  "key": "video.overlay",
  "input": {"corner": "bottom-right"},
  "assets": {
    "video": {
      "id": "asset-71d061899b36420cb0c88c6869cf9917",
      "url": "/api/worker/assets/T-10001/1/video",
      "mime": "video/mp4",
      "size": 1020494
    },
    "portrait": {
      "id": "asset-bcb0c89ae430459890ee227402617e08",
      "url": "/api/worker/assets/T-10001/1/portrait",
      "mime": "image/png",
      "size": 677800
    }
  }
}
```

**按类型取文件**。向同一管理台发送两次 GET，请求头沿用 `Authorization: Bearer <节点令牌>`。检查每个相对路径与本轮的任务 ID、轮次、类型一致，只允许同源请求，拒绝重定向。核对内容类型、长度和可解码性。缺少文件时停止处理并按原轮次报告失败。不要回退到上一次的素材。

**回传成片**。用 `POST /api/worker/report` 提交 `success`，在 `output.files` 中列出实际文件名。再将 MP4 作为 multipart 表单的 `file` 发送到 `POST /api/worker/media/output`，同时提交节点 `id`、执行项 `task`、轮次 `attempt`。文件名须匹配该轮报告，单份不超过 32 MiB。上传与执行状态分开核验，回传失败时按本轮记录核对缺失项。

下载地址只在对应节点有权限且本轮仍在运行时有效。取消、结束或重试后，原地址不能再次读取文件。已下载的副本需要执行端自行清理。没有合适的节点时任务会等待，请检查工具绑定及心跳和领取的素材声明。旧版只做统计的关联需要复制为新任务并重新确认。

## English quick reference

Run `python3 run.py --mode live --env dev`. In the local development workspace on port 7312, register a custom Worker tool called `text.count`, using the input and output in the first table. Bind it to a CPU node and issue a token. Publish a standard for this Key, save a preset by selecting the tool and submit a job.

Set `GCBD_URL` to `http://127.0.0.1:7312`, `GCBD_NODE_ID` to that node's ID and `GCBD_WORKER_TOKEN` to its token in a private shell. Run `python3 text_worker.py --once`. The bundled worker advertises `keys: ["text.count"]` and calls a local Python function. Reported Keys can narrow a node's configured capabilities. An empty list means no jobs. Workers that omit the field rely on the configured bindings.

Send JSON POST requests with the bearer token. Keep sending heartbeats while work runs. When a slot is free, claim a job, read the response's `result`, and dispatch its `key` to a registered handler. An empty object means no job is available. Validate the input and include the original task ID and attempt number in every report. See the [CPU integration test](../tests/test_cpu_worker.py) for a complete request sequence. It checks routing and verifies that a successful run can still fail output checks.

### Check video and portrait delivery on a CPU

In the live development workspace, register `video.overlay` as a custom worker tool, use `{"corner":"bottom-right"}` as the default input, explicitly bind the tool to a CPU node and issue a node token. Add a short clip and an authorized image to the asset library. You can use [this clip](../demo-media/result.mp4) and [this test image](../demo-media/original.png). Select both when creating a job. No URLs go into the input JSON.

Use an OpenCV build with H.264 encoding support. If needed, install the optional worker dependencies with `python3 -m pip install opencv-python-headless numpy`. Set the three environment variables above for this node and run `python3 video_worker.py --once`. Open the attempt in the evaluation center. Check the background and inset image in the returned silent MP4. For this example, use a clip up to 30 seconds and 1920 × 1080 pixels at 1–60 fps, with a 32 MiB limit per file. This example uses OpenCV for compositing. It does not run a generative model.

Custom workers send the same `keys` and `asset_inputs` on heartbeat and claim. Fetch `result.assets.video.url` and `result.assets.portrait.url` from the configured control plane using the worker bearer token. Verify each path against the job ID, attempt and role, reject redirects and validate the returned type and size. Only the assigned worker can fetch these inputs during that attempt. Report success with `output.files`, then upload the matching file to `/api/worker/media/output` with fields `id`, `task`, `attempt` and `file`. The review page references the library originals only for reviewers with asset access. The finished clip itself may show the portrait to anyone with evaluation access.
