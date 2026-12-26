[简体中文](README.md) · **English**

# GridPilot

<picture><img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&amp;logoColor=white" alt="Python 3.11 or newer"></picture>
<picture><img src="https://img.shields.io/badge/Flask-3.1-20232A?logo=flask&amp;logoColor=white" alt="Flask"></picture>
<picture><img src="https://img.shields.io/badge/SQLite-local-035A8B?logo=sqlite&amp;logoColor=white" alt="SQLite"></picture>
<picture><img src="https://img.shields.io/badge/ComfyUI-worker-4053D7" alt="ComfyUI worker"></picture>

**Schedule GPU jobs and review what they produce.** GridPilot gives small teams a shared workspace for ComfyUI image and video workflows. See which worker can take a job, why it is waiting, and whether the result meets your requirements.

A team submits four posters for one campaign. Three have started, one is waiting, and one of the finished files is the wrong size. GridPilot lets you trace the delay to a queue position or worker, then check the delivered file against the standard that applied when the job ran.

<picture><img src="https://cdn.jsdelivr.net/gh/liaowu-alex/gridpilot@2741a26d11bd337511afb695bc55653cfe983fc3/docs/screenshots/overview.png" alt="Dashboard with online workers, running jobs, queue depth, and GPU utilization" width="100%"></picture>

[Operator guide](GUIDE.md) · [ComfyUI worker](WORKER.md) · [Scheduling](docs/SCHEDULER.md) · [Output checks](docs/QUALITY.md) · [Agent regressions](docs/EVALS.md)

## Try it locally

The demo runs without a GPU, model downloads, or ComfyUI. Screenshots show the Chinese interface with simulated workloads. The detailed operator guides are in Chinese.

Install Python 3.11 or later. On macOS or Linux, run

```sh
git clone https://github.com/liaowu-alex/gridpilot.git
cd gridpilot
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r requirements.txt
python3 run.py --mode demo
```

Open [the demo workspace](http://127.0.0.1:7311/) and sign in as `Alex`. The first launch generates a password in `instance/demo-accounts.txt`. Keep that file private.

## From submission to review

### 1. Trace a single job inside a batch

Open **任务中心** (Tasks) and search for `T-10482`. Expand the winter travel campaign to see all four posters. The parent tracks overall progress. Each child has a separate ID, worker assignment, retry history, and quality result.

<picture><img src="https://cdn.jsdelivr.net/gh/liaowu-alex/gridpilot@2741a26d11bd337511afb695bc55653cfe983fc3/docs/screenshots/tasks.png" alt="An expanded poster batch with four jobs at different stages" width="100%"></picture>

### 2. See why a priority job is waiting

When all three tiers have eligible jobs, the default scheduler distributes starts across P1, P2, and P3 at a target ratio of **5 to 3 to 2**. GPU time varies with the workload. A priority pass only affects the queue inside its product. After 15 minutes by default, waiting jobs in that product take precedence over new passes. Administrators can adjust both the weights and the waiting thresholds. [Read the scheduling rules](docs/SCHEDULER.md).

<picture><img src="https://cdn.jsdelivr.net/gh/liaowu-alex/gridpilot@2741a26d11bd337511afb695bc55653cfe983fc3/docs/screenshots/queue.png" alt="Dispatch queue with product weights, wait protection, and priority passes" width="100%"></picture>

### 3. Find an available worker

Filter servers by status, region, or GPU model. Check the last heartbeat and available slots, then confirm the worker supports the workflow. A job can also be on hold or pinned to another node.

<picture><img src="https://cdn.jsdelivr.net/gh/liaowu-alex/gridpilot@2741a26d11bd337511afb695bc55653cfe983fc3/docs/screenshots/servers.png" alt="Server list showing GPU load, concurrency, and worker heartbeats" width="100%"></picture>

### 4. Check the output before delivery

Open [the poster example](http://127.0.0.1:7311/admin/evaluations?task=T-10373&attempt=1). The job finished successfully, but the output is 960 pixels wide against a requirement of 1,024. Each attempt keeps its standard version, automated checks, and reviewer notes.

<picture><img src="https://cdn.jsdelivr.net/gh/liaowu-alex/gridpilot@2741a26d11bd337511afb695bc55653cfe983fc3/docs/screenshots/quality-records.png" alt="Evaluation records for poster jobs, including execution failures, pending reviews, and quality outcomes" width="100%"></picture>

For image-to-video work, you can [review two outputs from one source image](docs/acceptance/F-013.md). Play, pause, and seek together, or step through matching frame rates one frame at a time. Each video keeps its own verdict.

### 5. Detect regressions after a prompt change

Open **回归测试** (Regression tests) and run the built-in example. Both versions pass **six of seven cases**. The candidate fixes a missing fee but changes a previously confirmed date from May 3 to May 5. The report flags the regression and shows the exact field that changed.

<picture><img src="https://cdn.jsdelivr.net/gh/liaowu-alex/gridpilot@2741a26d11bd337511afb695bc55653cfe983fc3/docs/screenshots/regression.png" alt="The same overall pass rate hides a newly failing date-preservation check" width="100%"></picture>

The example runs locally without calling a model. For your own skills, tools, or multi-agent workflows, [capture execution traces](docs/CAPTURE.md) and [import a comparison bundle](docs/EVALS.md) to inspect routing decisions, calls, and final outputs.

### 6. Give each teammate the access they need

Start with six roles and adjust permissions per member. A template designer can inspect server load without being able to change node settings or issue tokens. Administrators can review who changed a permission, why, and what happened.

<picture><img src="https://cdn.jsdelivr.net/gh/liaowu-alex/gridpilot@2741a26d11bd337511afb695bc55653cfe983fc3/docs/screenshots/roles.png" alt="Default permissions for administrators, dispatchers, template designers, testers, operators, and viewers" width="100%"></picture>

## Connect a ComfyUI worker

1. Run `python3 run.py --mode live --env dev`. Open [the development workspace](http://127.0.0.1:7312/) and create its first administrator.
2. Test a workflow in ComfyUI, export its API JSON, and follow the [worker setup guide](WORKER.md) to map inputs, register the node, and start `worker.py`.
3. Create an [evaluation standard](docs/QUALITY.md) for your tool. The worker pulls eligible jobs and reports progress. To preview outputs, enable media upload or attach files manually.

Demo and live workspaces keep separate accounts and data. Development, test, and production each have their own database. The included Flask server listens on loopback and uses SQLite. Keep it off the public internet, keep `instance/` private, and remove sensitive data from inputs, media, and traces before sharing them.

## Run the checks

```sh
python3 -m unittest discover -s tests -v
node --test tests/media_sync.cjs
```

Use Node.js 22 or later for the UI and playback tests. The demo itself requires only Python and its dependencies.

[Operator guide](GUIDE.md) · [Acceptance tests](docs/acceptance/README.md) · [Migration](docs/MIGRATION.md) · [Project and demo credits](NOTICE.md)
