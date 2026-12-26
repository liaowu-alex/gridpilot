"""Deterministic, local-only sample workspace. All time fields are Unix seconds."""

import math
import random

from . import scheduler, tools


def empty():
    return {
        k: []
        for k in ("servers", "tasks", "groups", "templates", "tools", "events", "metrics")
    }


# Keys match worker capabilities. Inputs contain no references to external assets.
_WORKFLOWS = (
    (
        "txt2img",
        "高清文生图",
        "生成适合海报与封面的方形图片。",
        {
            "prompt": "清晨的白桦林，柔和的自然光",
            "width": 1024,
            "height": 1024,
            "steps": 9,
        },
    ),
    (
        "img2vid",
        "首帧转视频",
        "从静帧延展镜头运动，生成短片。",
        {"source": "first-frame.png", "motion": "slow pan", "fps": 24, "seconds": 5},
    ),
    (
        "upscale",
        "超分辨率放大",
        "放大原图并保留边缘与材质纹理。",
        {"source": "poster.png", "scale": 4, "tile_size": 512},
    ),
    (
        "inpaint",
        "局部重绘",
        "按遮罩修复指定区域，其余画面保持不变。",
        {"source": "scene.png", "mask": "mask.png", "strength": 0.52},
    ),
    (
        "segment",
        "主体分割",
        "分离商品主体与背景，导出透明底素材。",
        {"source": "product.png", "feather": 2, "alpha": True},
    ),
    (
        "style",
        "画风迁移",
        "按参考图调整色彩与笔触，保留原始构图。",
        {"source": "layout.png", "reference": "palette.png", "strength": 0.65},
    ),
    (
        "interpolate",
        "视频补帧",
        "插入过渡帧，改善慢动作画面的连贯性。",
        {"source": "clip.mp4", "source_fps": 24, "target_fps": 48},
    ),
)

# City, code, GPU, VRAM, concurrency, CPU, RAM, GPU load, supported workflow indices.
# There is room on a general worker so a newly submitted demo can start at once.
_NODES = (
    ("上海", "SH-01", "RTX 4090", 24, 3, 34, 58, 78, ()),
    ("北京", "BJ-01", "RTX 5090", 32, 3, 52, 72, 88, (1, 6, 0)),
    ("杭州", "HZ-01", "RTX 4090", 24, 2, 28, 52, 65, (2, 3, 0)),
    ("深圳", "SZ-01", "A100", 80, 4, 47, 66, 82, (1, 5, 6)),
    ("上海", "SH-02", "RTX 3090", 24, 2, 38, 61, 73, (4, 0, 3)),
    ("北京", "BJ-02", "RTX 4090", 24, 2, 21, 34, 43, (0, 5)),
    ("杭州", "HZ-02", "RTX 5090", 32, 2, 41, 68, 86, (2, 1, 5)),
    ("深圳", "SZ-02", "RTX 4090", 24, 2, 36, 54, 67, (0, 6, 3)),
    ("上海", "SH-03", "RTX 3090", 24, 2, 32, 47, 57, ()),
    ("北京", "BJ-03", "RTX 3090", 24, 2, 0, 0, 0, (2, 4)),
    ("杭州", "HZ-03", "RTX 4090", 24, 2, 0, 0, 0, (1, 6)),
    ("深圳", "SZ-03", "A100", 80, 4, 0, 0, 0, ()),
)
_PROJECTS = (
    "冬日市集",
    "蓝调海岸",
    "山城夜雨",
    "昆虫图鉴",
    "高原星轨",
    "山野露营",
    "新年礼盒",
    "青瓷器物",
    "手冲咖啡",
    "春日茶园",
    "深海来信",
    "古城漫游",
    "白桦林",
    "雨后车站",
    "夏日气泡水",
    "浮岛探险",
    "峡谷徒步",
    "黑胶唱片",
    "猫咪咖啡馆",
    "云端城市",
    "夜跑计划",
    "月球邮局",
    "街角花房",
    "光影实验室",
    "风车小镇",
    "河畔音乐节",
    "极地日记",
    "日落公路",
)
_SUFFIX = (
    "主题海报",
    "运镜短片",
    "封面放大",
    "背景修复",
    "素材抠图",
    "水彩转绘",
    "慢镜头补帧",
)
TEST_ADMIN = "ops_admin"
_OWNERS = (TEST_ADMIN, "林一", "陈墨", "小禾")
_ERRORS = (
    "显存不足，请减小输出尺寸后重试",
    "未找到输入素材，请核对文件名",
    "处理超时，建议检查节点负载",
    "模型加载失败，请检查工作节点配置",
)

# Only the original fixtures have these IDs. A retried or user-created task
# has its own queue history and must not be adopted on upgrade.
_GROUPS = (
    ("G-10001", "冬日旅行海报套图", "image", (10482, 10476, 10468, 10459)),
    ("G-10002", "蓝调海岸短片", "pausewick", (10479, 10475, 10450)),
    ("G-10003", "深海来信封面", "fictionwick", (10454, 10456)),
    ("G-10004", "高原星轨宣传片", "fictionwick", (10458, 10451, 10445)),
)

# Title, workflow, priority and waiting time in the static queue snapshot.
_QUEUE = (
    ("雪原旅行海报", 0, 3, 7),
    ("香氛瓶身抠图", 4, 2, 13),
    ("街舞短片补帧", 6, 1, 19),
    ("海边日落转场", 1, 3, 25),
    ("新年橱窗设计", 5, 2, 360),
    ("产品细节放大", 2, 2, 960),
)


def upgrade_demo(state):
    """Add scheduling metadata only to untouched samples in a pre-2.5 demo."""
    if "scheduler" in state or state.get("groups") or not state.get("tasks"):
        return False
    original_ids = {f"T-{i}" for i in range(10269, 10483)}
    samples = {
        t["id"]: t
        for t in state["tasks"]
        if t.get("id") in original_ids
        and t.get("simulated")
        and not t.get("_virtual")
        and t.get("attempt") == 1
        and {"key", "owner", "created", "status"} <= t.keys()
        and (t["status"] != "cancelled" or t.get("message") == "提交人已取消")
        and "product" not in t
        and "parent_id" not in t
    }
    if not samples:
        return False

    state["scheduler"] = scheduler.demo_config()
    groups = state.setdefault("groups", [])
    for ident, name, product, numbers in _GROUPS:
        children = [samples[f"T-{i}"] for i in numbers if f"T-{i}" in samples]
        if len(children) < 2:
            continue
        first = min(children, key=lambda t: t["created"])
        groups.append(
            {
                "id": ident,
                "name": name,
                "owner": first["owner"],
                "created": first["created"],
            }
        )
        for task in children:
            task.update(parent_id=ident, product=product)

    products = {
        "txt2img": "image",
        "upscale": "image",
        "img2vid": "fictionwick",
        "style": "fictionwick",
        "interpolate": "pausewick",
    }
    for ident, task in samples.items():
        task.setdefault("product", products.get(task["key"], scheduler.DEFAULT_PRODUCT))
        task.setdefault("priority_card", ident in ("T-10482", "T-10475"))
        task.setdefault("queued_at", task["created"])
    # A demo opened days later should still show a mix of short waits, aging
    # and protection. Editing or retrying a sample moves it onto the real clock.
    for i, (_, _, _, wait) in enumerate(_QUEUE):
        task = samples.get(f"T-{10482 - i}")
        if task and task["status"] == "queued":
            task["_demo_wait"] = wait
    return True


def _metrics(now, nodes):
    """A synthetic 48-hour trace ending at the same readings as the overview."""
    tail = [
        round(sum(n[k] for n in nodes) / len(nodes)) for k in ("usage", "cpu", "memory")
    ]
    result = []
    rng = random.Random(418)
    for step in range(576, -1, -1):
        hours = step / 12
        # Smooth changes at multiple time scales keep short windows readable.
        load = (
            0.56 * math.sin(hours * math.pi / 3.5)
            + 0.49 * math.sin(hours * math.pi / 1.65 + 0.6)
            + 0.24 * math.sin(hours * math.pi / 0.57)
            + 0.13 * math.sin(hours * math.pi / 0.31)
        )
        values = (
            58 + 24 * load,
            34 + 12 * load + 6 * math.sin(hours * 3.6),
            51 + 13 * load + 5 * math.sin(hours * 2.8 + 1),
        )
        weight = min(1, step / 5)
        gpu, cpu, memory = [
            min(99, max(1, round(end + (v + rng.uniform(-2, 2) - end) * weight)))
            for v, end in zip(values, tail)
        ]
        result.append(
            {
                "at": now - step * 300,
                "gpu": gpu,
                "cpu": cpu,
                "memory": memory,
                "running": round(16 + (6 * load - 4) * weight),
                "queued": max(0, round(6 + (5 * load - 2) * weight)),
            }
        )
    return result


def demo(now: int):
    state = empty()
    state["acks"] = {}
    rng = random.Random(7310)
    templates, servers, tasks = (state[k] for k in ("templates", "servers", "tasks"))
    for i, (key, name, description, data) in enumerate(_WORKFLOWS, 1):
        templates.append(
            dict(
                id=f"p{i}",
                key=key,
                name=name,
                description=description,
                input=data.copy(),
                enabled=True,
                created=now - 86400 * (25 + i),
                updated=now - 3600 * (2 + 3 * i),
            )
        )

    for i, (region, code, gpu, vram, slots, cpu, memory, usage, keys) in enumerate(
        _NODES, 1
    ):
        age = {10: 618, 11: 2332, 12: 8700}.get(i, i + 2)
        servers.append(
            dict(
                id=f"s{i}",
                name=f"GPU-{code}",
                host=f"10.24.0.{10 + i}:8188",
                region=region,
                gpu=gpu,
                vram=vram,
                slots=slots,
                cpu=cpu,
                memory=memory,
                usage=usage,
                heartbeat=now - age,
                enabled=i != 12,
                online=i <= 9,
                simulated=True,
                created=now - 86400 * (40 + i),
                capabilities=[
                    {"name": templates[n]["key"], "priority": 6 - j}
                    for j, n in enumerate(keys)
                ],
            )
        )

    def event(at, actor, action, target, detail, level="info"):
        events = state["events"]
        events.append(
            dict(
                id=f"E-{2000 + len(events)}",
                at=at,
                actor=actor,
                action=action,
                target=target,
                detail=detail,
                level=level,
            )
        )

    def add(title, workflow, node, status, age, progress, priority, duration=0):
        template = templates[workflow]
        owner = rng.choice(_OWNERS)
        task_id = f"T-{10482 - len(tasks)}"
        if task_id == "T-10446" and template["key"] == "img2vid":
            title = "晨谷热气球 · 运镜短片"
        worker = servers[node - 1] if node else None
        finished = now - age if status in ("success", "failed", "cancelled") else None
        start = now - age - duration if worker else None
        created = start - rng.randint(5, 48) if worker else now - age
        payload = template["input"].copy()
        if workflow == 0:
            payload["prompt"] = f"{title}，留白构图，自然光"
        payload["seed"] = rng.randrange(1000, 100000)
        result = {}
        message = ""
        if status == "success":
            result = {
                "file": task_id + (".mp4" if workflow in (1, 6) else ".png"),
                "duration_seconds": duration,
                "simulated": True,
            }
        elif status == "failed":
            message = rng.choice(_ERRORS)
        elif status == "cancelled":
            message = "提交人已取消"
        task = dict(
            id=task_id,
            name=title,
            key=template["key"],
            template=template["id"],
            server=worker["id"] if worker else None,
            priority=priority,
            status=status,
            progress=progress,
            created=created,
            started=start,
            finished=finished,
            updated=now - age,
            attempt=1,
            input=payload,
            output=result,
            message=message,
            owner=owner,
            simulated=True,
        )
        tasks.append(task)
        event(created, owner, "创建任务", task_id, title)
        if start is not None:
            event(start, worker["name"], "领取任务", task_id, title)
        if finished is not None:
            action, level = {
                "success": ("任务完成", "success"),
                "failed": ("任务失败", "error"),
                "cancelled": ("取消任务", "info"),
            }[status]
            event(
                finished,
                worker["name"] if worker else owner,
                action,
                task_id,
                message or title,
                level,
            )

    # Six jobs are waiting and sixteen are assigned to eligible nodes.
    for title, workflow, priority, age in _QUEUE:
        add(title, workflow, None, "queued", age, 0, priority)
    for i, (title, workflow, node, progress) in enumerate(
        (
            ("山野旅行海报", 0, 1, 68),
            ("海岛航拍延展", 1, 2, 42),
            ("城市街景超分", 2, 3, 87),
            ("极光延时摄影", 1, 4, 31),
            ("陶瓷茶具抠图", 4, 5, 56),
            ("封面水彩转绘", 5, 6, 73),
            ("灯光秀开场片", 1, 7, 93),
            ("滑板动作补帧", 6, 8, 26),
            ("山谷晨雾概念图", 0, 9, 64),
            ("冬日玻璃窗修复", 3, 1, 18),
            ("公路电影补帧", 6, 2, 72),
            ("人物背景替换", 3, 3, 53),
            ("国风建筑转绘", 5, 4, 46),
            ("家居棚拍主图", 0, 5, 81),
            ("海报高清放大", 2, 7, 52),
            ("咖啡店夜景", 0, 8, 89),
        )
    ):
        add(
            title,
            workflow,
            node,
            "running",
            i + 1,
            progress,
            4 if i == 1 else 2 + int(i % 3 == 0),
            36 + 29 * i,
        )

    # A distinct title for every completed job. Shuffle once, independently of wall clock.
    combinations = [
        (project + suffix, j)
        for project in _PROJECTS
        for j, suffix in enumerate(_SUFFIX)
    ]
    rng.shuffle(combinations)
    for i, (title, workflow) in enumerate(combinations[:192]):
        age = 172 + 444 * i + rng.randint(0, 100)
        failure = i in (0, 6, 33, 47, 69, 88, 131, 148, 174)
        cancelled = i in (21, 111)
        compatible = [
            n
            for n, node in enumerate(servers[:9], 1)
            if not node["capabilities"]
            or any(
                cap["name"] == templates[workflow]["key"]
                for cap in node["capabilities"]
            )
        ]
        status = "failed" if failure else "cancelled" if cancelled else "success"
        add(
            title,
            workflow,
            None if cancelled else rng.choice(compatible),
            status,
            age,
            rng.randint(8, 72) if failure else 0 if cancelled else 100,
            rng.choice((1, 2, 2, 3)),
            rng.randint(21, 300),
        )
        if failure and i > 6:
            alert = f"fail:{tasks[-1]['id']}:1"
            acknowledged_at = now - age + 180
            state["acks"][alert] = {"actor": TEST_ADMIN, "at": acknowledged_at}
            event(
                acknowledged_at, TEST_ADMIN, "确认告警", alert, title + " · 已确认失败原因"
            )

    for i in (9, 10):
        node = servers[i]
        event(
            node["heartbeat"] + 90,
            "监控服务",
            "节点离线",
            node["id"],
            node["name"] + " 心跳超时，暂停分配任务",
            "warning",
        )
    event(now - 8700, TEST_ADMIN, "进入维护", "s12", "GPU-SZ-03 暂停接单")
    tasks.sort(key=lambda t: t["created"], reverse=True)
    upgrade_demo(state)
    for group in state["groups"]:
        event(
            group["created"], group["owner"], "创建主任务", group["id"], group["name"]
        )
    state["events"].sort(key=lambda r: r["at"], reverse=True)
    from . import assets

    tools.initialize(state, demo=True)
    assets.initialize_demo(state)
    state["metrics"] = _metrics(now, servers[:9])
    return state
