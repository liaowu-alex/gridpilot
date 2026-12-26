[简体中文](README.md) · **English**

# GridPilot

<picture><img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&amp;logoColor=white" alt="Python 3.11 or newer"></picture>
<picture><img src="https://img.shields.io/badge/Flask-3.1-20232A?logo=flask&amp;logoColor=white" alt="Flask"></picture>
<picture><img src="https://img.shields.io/badge/SQLite-local-035A8B?logo=sqlite&amp;logoColor=white" alt="SQLite"></picture>
<picture><img src="https://img.shields.io/badge/Worker-API-4053D7" alt="Worker API"></picture>

**GridPilot schedules jobs across tools and products that share servers.** See what is waiting, which worker can take the next job, and whether each result meets the requirements for that tool.

An urgent video transcode arrives while speech transcription jobs are waiting. The only idle worker handles documents. GridPilot matches jobs to worker capabilities and free slots, then uses product weights, priority passes, and waiting time to decide what starts next. Your worker runs the tool and reports the result.

<picture><img src="https://cdn.jsdelivr.net/gh/liaowu-alex/gridpilot@2cc13ad257d99bc6904b201a48450b2e007996ae/docs/screenshots/overview.png" alt="Dashboard with online workers, running jobs, queue depth, and GPU utilization" width="100%"></picture>

[Connect your tools](docs/WORKER-API.md#english-quick-reference) · [Scheduling](docs/SCHEDULER.md) · [Output checks](docs/QUALITY.md) · [Agent regressions](docs/EVALS.md) · [Operator guide](GUIDE.md)

## Start in test mode

Test mode uses local fixtures and virtual workers. The screenshots show this test data in the Chinese interface. You can run the dashboard without a GPU or any models.

Install Python 3.11 or later, then run these commands on macOS or Linux.

```sh
git clone https://github.com/liaowu-alex/gridpilot.git
cd gridpilot
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r requirements.txt
python3 run.py --mode test
```

Open `http://127.0.0.1:7311/`. New test workspaces use `ops_admin` as the administrator. Expand **在哪里查看测试账号？** on the login screen to find the local file with your generated password. Existing workspaces keep their credentials.

## Video templates and portraits

Select a video template and a portrait when you create a job. In a live workspace, the worker that claims it gets a protected download path for each file. You can inspect the resulting clip and review decision in the [asset library](GUIDE.md#资产库), alongside usage and execution success rates for the last seven days or all time.

Try the [CPU picture-in-picture example](docs/WORKER-API.md#english-quick-reference) to verify both files reach the worker, or [map them to a ComfyUI workflow](WORKER.md#把视频模板和人像接到工作流). Local test mode uses virtual nodes and never sends files to a worker.

<picture><img src="docs/screenshots/asset-library.png" alt="Video template preview, usage, execution success rate and review status for each attempt" width="100%"></picture>

## Registered tools and reusable task settings

An operator registers `text.count`, maps that Key to the local [`count_text` function](text_worker.py) and enables it on a worker. The tool detail view lists bindings, worker reports and the current evaluation standard.

<picture><img src="https://cdn.jsdelivr.net/gh/liaowu-alex/gridpilot@2cc13ad257d99bc6904b201a48450b2e007996ae/docs/screenshots/tools.png" alt="Registered tools with Keys, worker bindings, presets and evaluation versions" width="100%"></picture>

Select a registered tool under **任务工具 · Tools** to save a reusable preset. GridPilot fills in its read-only Key and default input. Editing those parameters affects only that preset. The initial test workspace has seven media tools. The screenshots also show the [text counter added in the setup guide](docs/WORKER-API.md#english-quick-reference).

<picture><img src="https://cdn.jsdelivr.net/gh/liaowu-alex/gridpilot@2cc13ad257d99bc6904b201a48450b2e007996ae/docs/screenshots/template-tool.png" alt="Choosing the text counter fills in text.count and its default JSON input" width="100%"></picture>

## From submission to review

### 1. Trace a single job inside a batch

In **任务中心** (Tasks), search for `T-10482` and expand the winter travel campaign. **Task name, ID, and Key** appear in separate columns. The ID `T-10482` tracks one poster through execution and review. The Key `txt2img` matches it to a worker and an evaluation standard. Click either value to copy it, or search by Key to find other jobs that use the same tool.

This batch uses two tools. Expand the row marked **2 种 Key** to see which posters use `txt2img` and which use `upscale`.

<picture><img src="https://cdn.jsdelivr.net/gh/liaowu-alex/gridpilot@2cc13ad257d99bc6904b201a48450b2e007996ae/docs/screenshots/tasks.png" alt="Four poster jobs with separate columns for task name, ID, Key, and progress" width="100%"></picture>

### 2. See why a priority job is waiting

When all three tiers have eligible jobs, the scheduler distributes starts across P1, P2, and P3 at a target ratio of **5 to 3 to 2**. Server time depends on how long each job takes. A priority pass applies only within its product. After 15 minutes by default, waiting jobs in that product take precedence over new passes. Administrators can adjust both weights and thresholds. [Read the scheduling rules](docs/SCHEDULER.md).

<picture><img src="https://cdn.jsdelivr.net/gh/liaowu-alex/gridpilot@2cc13ad257d99bc6904b201a48450b2e007996ae/docs/screenshots/queue.png" alt="Dispatch queue with product weights, wait protection, and priority passes" width="100%"></picture>

### 3. Find an available worker

Check each server’s heartbeat, supported job types, and free slots. If a job is still waiting, check whether it is on hold or pinned to another worker.

<picture><img src="https://cdn.jsdelivr.net/gh/liaowu-alex/gridpilot@2cc13ad257d99bc6904b201a48450b2e007996ae/docs/screenshots/servers.png" alt="Server list showing GPU load, concurrency, and worker heartbeats" width="100%"></picture>

### 4. Check the output before delivery

Search for `T-10373` under **评测中心 → 评测记录** (Evaluation records). The job finished successfully, but the output is 960 pixels wide against a requirement of 1,024. Each attempt keeps its standard version, automated checks, and reviewer notes.

<picture><img src="https://cdn.jsdelivr.net/gh/liaowu-alex/gridpilot@2cc13ad257d99bc6904b201a48450b2e007996ae/docs/screenshots/quality-records.png" alt="Evaluation records for poster jobs, including execution failures, pending reviews, and quality outcomes" width="100%"></picture>

The same checks work for structured output. In the [CPU text counter test](tests/test_cpu_worker.py), a worker reports the character count and the number of nonempty lines. An off-by-one count fails the quality check even when execution succeeds.

### 5. Detect regressions after a prompt change

An expense assistant now fills in missing fees, but it also changes a confirmed date from May 3 to May 5. Under **回归测试 → 原有退步** (Regressions), inspect the field that changed and trace the calls that led to it.

<picture><img src="https://cdn.jsdelivr.net/gh/liaowu-alex/gridpilot@2cc13ad257d99bc6904b201a48450b2e007996ae/docs/screenshots/regression.png" alt="The same overall pass rate hides a newly failing date-preservation check" width="100%"></picture>

For your own skills, tools, or multi-agent workflows, [capture execution traces](docs/CAPTURE.md) and [import a comparison bundle](docs/EVALS.md) to inspect routing decisions, calls, and final outputs.

### 6. Give each teammate the access they need

Start with six roles and adjust permissions per member. A template designer can inspect server load without being able to change node settings or issue tokens. Administrators can review who changed a permission, why, and what happened.

<picture><img src="https://cdn.jsdelivr.net/gh/liaowu-alex/gridpilot@2cc13ad257d99bc6904b201a48450b2e007996ae/docs/screenshots/roles.png" alt="Default permissions for administrators, dispatchers, template designers, testers, operators, and viewers" width="100%"></picture>

## Connect a tool running on your server

1. Run `python3 run.py --mode live --env dev`. Open the [local development workspace](http://127.0.0.1:7312/), create an administrator and register a tool with a name, Key, worker type, default input and example output.
2. Bind the tool to a node and issue a node token. Start the [text counter](text_worker.py), [CPU video worker](video_worker.py) or [ComfyUI worker](WORKER.md) using the [Worker API](docs/WORKER-API.md#english-quick-reference). Each worker keeps its executable mapping locally.
3. Publish an [evaluation standard](docs/QUALITY.md), submit a job from the preset and use its ID to inspect the result. Search by Key to see related jobs.

**Upgrading an existing workspace?** Jobs created with tracking-only asset links cannot send those files to a worker. Copy the job and confirm the assets before submitting it again. After the first tool registration or edit, new presets and jobs must use a registered, enabled Key. Check existing bindings first. Newly registered or adopted tools require explicit node bindings.

Local test mode keeps its own data. Live development, test, and production workspaces each have a separate database. The bundled Flask development server uses SQLite and listens on loopback. Keep it off the public internet. Use HTTPS between machines and keep `instance/` private.

## Run the checks

```sh
python3 -m unittest discover -s tests -v
node --test tests/media_sync.cjs
```

Use Node.js 22 or later for the UI and playback tests. The dashboard itself requires only Python and its dependencies.

[Operator guide](GUIDE.md) · [Acceptance tests](docs/acceptance/README.md) · [Migration](docs/MIGRATION.md) · [Project and media credits](NOTICE.md)
