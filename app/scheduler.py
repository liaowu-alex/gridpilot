"""调度器按一次成功领取记一次启动机会。凭据、并发及事务由调用方负责。"""

from __future__ import annotations

import re
from copy import deepcopy
from dataclasses import dataclass

TIERS = ("P1", "P2", "P3")
DEFAULT_PRODUCT = "default"
LEGACY_ASSETS = "历史任务仅记录素材，请复制为新任务确认下发"
_DEFAULT = {
    "products": [{"id": DEFAULT_PRODUCT, "name": "通用任务", "tier": "P2"}],
    "weights": {"P1": 5, "P2": 3, "P3": 2},
    "aging_seconds": 300,
    "protection_seconds": 900,
}


def config(state):
    """旧工作区只需读出默认值，不在浏览时迁移或写回。"""
    return deepcopy(_DEFAULT | state.get("scheduler", {}))


def demo_config():
    policy = config({})
    policy["products"].extend(
        [
            {"id": "fictionwick", "name": "Fictionwick", "tier": "P1"},
            {"id": "pausewick", "name": "Pausewick", "tier": "P2"},
            {"id": "image", "name": "Z-Image Lab", "tier": "P3"},
        ]
    )
    return policy


def product(state, value):
    if not any(p["id"] == value for p in config(state)["products"]):
        raise ValueError("产品不存在，请重新选择")
    return value


def _integer(number, label, low, high):
    if type(number) is not int or not low <= number <= high:
        raise ValueError(f"{label}应为 {low} 至 {high} 的整数")


def validate_config(data):
    """校验完整策略。引用中的产品能否移除由保存事务检查。"""
    if not isinstance(data, dict) or data.keys() != _DEFAULT.keys():
        raise ValueError("调度策略字段不完整或包含未知字段")
    weights = data["weights"]
    if not isinstance(weights, dict) or weights.keys() != set(TIERS):
        raise ValueError("请填写 P1、P2、P3 三个等级的权重")
    for tier in TIERS:
        _integer(weights[tier], tier + " 权重", 1, 100)
    if not weights["P1"] > weights["P2"] > weights["P3"]:
        raise ValueError("等级权重应满足 P1 > P2 > P3")
    _integer(data["aging_seconds"], "提权间隔（秒）", 1, 86400)
    _integer(
        data["protection_seconds"], "等待保护（秒）", data["aging_seconds"], 604800
    )

    products = data["products"]
    if not isinstance(products, list) or not 1 <= len(products) <= 64:
        raise ValueError("请配置 1 至 64 个产品")
    ids, names, clean = set(), set(), []
    for entry in products:
        if not isinstance(entry, dict) or entry.keys() != {"id", "name", "tier"}:
            raise ValueError("每个产品需填写编号、名称和等级")
        ident, name, tier = entry["id"], entry["name"], entry["tier"]
        if not isinstance(ident, str) or not re.fullmatch(
            "[a-z0-9][a-z0-9-]{0,31}", ident
        ):
            raise ValueError(
                "产品编号限 1 至 32 位小写字母、数字和短横线，首位不能是短横线"
            )
        if (
            not isinstance(name, str)
            or not 1 <= len(name.strip()) <= 48
            or not name.isprintable()
        ):
            raise ValueError("产品名称需为 1 至 48 个可见字符")
        name = name.strip()
        if ident in ids or name.casefold() in names:
            raise ValueError("产品编号和产品名称均不能重复")
        if tier not in TIERS:
            raise ValueError("产品等级应为 P1、P2 或 P3")
        ids.add(ident)
        names.add(name.casefold())
        clean.append({"id": ident, "name": name, "tier": tier})
    if DEFAULT_PRODUCT not in ids:
        raise ValueError("请保留默认产品 default")
    return {**data, "products": clean, "weights": dict(weights)}


def _turn(queues, policy, credit):
    """先按可领取的等级组合平滑加权轮询，再在同级选择最久未派发的产品。"""
    active = {t: [] for t in TIERS}
    for item in policy["products"]:
        if item["id"] in queues:
            active[item["tier"]].append(item["id"])
    tiers = [t for t in TIERS if active[t]]
    # 七种非空组合独立计数。只接 P1 的节点不会消耗 P1、P3 竞争时的轮次。
    weights = policy["weights"]
    scores = credit.setdefault("tiers", {}).setdefault("|".join(tiers), {})
    for tier in tiers:
        scores[tier] = scores.get(tier, 0) + weights[tier]
    winner = max(tiers, key=scores.get)
    scores[winner] -= sum(weights[t] for t in tiers)

    # 单产品独占的机会不推进同级产品之间的轮转。
    if len(active[winner]) == 1:
        return active[winner][0]
    history = credit.setdefault("products", {}).setdefault(winner, [])
    seen = {ident: i for i, ident in enumerate(history)}
    chosen = min(active[winner], key=lambda ident: seen.get(ident, -1))
    if chosen in seen:
        history.remove(chosen)
    history.append(chosen)
    return chosen


def _capabilities(nodes, explicit):
    """按节点预先索引。自动分配预览使用在线节点中最高的适用类型偏好。"""
    by_node = {}
    best, any_type = {}, False
    for node in nodes:
        if not node["online"] or not node["enabled"]:
            continue
        caps = {c["name"]: c["priority"] for c in node["capabilities"]}
        # Empty configured capabilities are a wildcard for legacy jobs only.
        # An empty intersection with the worker's local handlers is never one.
        reported = node.get("reported_keys")
        wildcard = not caps and reported is None
        if reported is not None:
            available = set(reported)
            if caps:
                caps = {k: weight for k, weight in caps.items() if k in available}
            else:
                caps = dict.fromkeys(available - explicit, 0)
        # The same Key may accept different asset combinations on different
        # nodes. Index them separately so a preview can't combine two nodes'
        # grants and file support into one route that doesn't actually exist.
        inputs = node.get("asset_inputs", {})
        routes = {}
        for key, weight in caps.items():
            roles = tuple(sorted(inputs.get(key, ())))
            if roles and (not node["capabilities"] or reported is None):
                continue  # Never trust a wildcard for delivery of asset bytes.
            routes[key, roles] = weight
        by_node[node["id"]] = routes, wildcard
        any_type |= wildcard
        for route, weight in routes.items():
            best[route] = max(weight, best.get(route, 0))
    return by_node, best, any_type


def _match(task, explicit, roles, by_node, best, any_type):
    if task.get("held"):
        return 0, "已暂停派发，恢复后重新计时"
    if not by_node:
        return 0, "暂无在线且已启用的节点"
    if task["server"] is not None:
        if task["server"] not in by_node:
            return 0, "指定节点不在当前可用范围内"
        best, any_type = by_node[task["server"]]
    route = (task["key"], roles)
    if route not in best:
        if roles:
            return 0, "等待已绑定任务 Key 且支持所选素材组合的节点"
        if task["key"] in explicit:
            return 0, "暂无可用节点同时绑定并支持此任务 Key"
        if not any_type:
            return 0, "可用节点不支持该任务类型"
    return best.get(route, 0), ""


@dataclass(slots=True)
class _Entry:
    task: dict
    order: tuple
    entered: int
    wait: int
    effective: int
    blocked: str

    def describe(self, products, policy):
        task = self.task
        ident = task.get("product", DEFAULT_PRODUCT)
        item = products.get(ident, {})
        tier = item.get("tier")
        protected = self.order[0] == 0
        card = task.get("priority_card", False)
        boost = None
        if self.blocked:
            reason = self.blocked
        elif protected:
            reason = "等待保护 · 本产品内按入队先后派发"
        else:
            reason = "优先卡 · 仅本产品内优先" if card else "普通任务"
            if self.effective > task["priority"]:
                reason += f" · 等待提权至 {self.effective} 级"
            else:
                reason += f" · 优先级 {self.effective}"
        if not protected and not task.get("held"):
            interval = policy["aging_seconds"]
            seconds = policy["protection_seconds"]
            if self.effective < 4:
                seconds = min(seconds, (self.wait // interval + 1) * interval)
            boost = self.entered + seconds
        if not self.blocked:
            reason = f"{tier} 权重 {policy['weights'][tier]} · {reason}"
        return {
            "id": task["id"],
            "product": ident,
            "product_name": item.get("name", "未知产品"),
            "tier": tier,
            "weight": policy["weights"].get(tier),
            "priority_card": card,
            "rank": None,
            "wait_seconds": self.wait,
            "effective_priority": self.effective,
            "protected": protected,
            "next_boost_at": boost,
            "reason": reason,
            "blocked": bool(self.blocked),
        }


def _entries(state, node, now, policy, products):
    explicit = {t["key"] for t in state.get("tools", []) if not t.get("legacy")}
    nodes = [node] if node is not None else state["servers"]
    caps = _capabilities(nodes, explicit)
    demo_caps = None
    enabled = {a["id"]: a["kind"] for a in state.get("assets", ()) if a["enabled"]}
    # 新任务插入列表头；同秒入队时，较早提交者在倒序遍历时先出现。
    for serial, task in enumerate(reversed(state["tasks"])):
        if task["status"] != "queued":
            continue
        ident = task.get("product", DEFAULT_PRODUCT)
        ids = task.get("asset_ids", [])
        if not ids:
            preference, blocked = _match(task, explicit, (), *caps)
        elif task.get("_virtual") and task.get("simulated"):
            # Virtual workers never receive a download manifest.
            if demo_caps is None:
                demo_caps = _capabilities([n for n in nodes if n.get("simulated")], explicit)
            preference, blocked = _match(task, explicit, (), *demo_caps)
        elif task.get("asset_delivery") is not True or task.get("simulated"):
            preference, blocked = 0, LEGACY_ASSETS
        elif any(ident not in enabled for ident in ids):
            preference, blocked = 0, "所选素材已停用或不存在"
        else:
            roles = tuple(sorted(enabled[asset] for asset in ids))
            preference, blocked = _match(task, explicit, roles, *caps)
        if ident not in products:
            blocked = "产品未配置，请检查调度策略"
        entered = task.get("queued_at", task["created"])
        if "_demo_wait" in task and not task.get("_virtual"):
            entered = now - task["_demo_wait"]
        wait = 0 if task.get("held") else max(0, now - entered)
        effective = min(4, task["priority"] + wait // policy["aging_seconds"])
        if wait >= policy["protection_seconds"]:
            order = (0, entered, serial)
        else:
            lane = 1 if task.get("priority_card") else 2
            order = (lane, -effective, -preference, entered, serial)
        yield ident, _Entry(task, order, entered, wait, effective, blocked)


def pick(state, node, now):
    """在已获准领取的节点上，仅保留各产品的最优候选。原任务由调用方置为运行中。"""
    policy = config(state)
    products = {p["id"]: p for p in policy["products"]}
    heads = {}
    for ident, entry in _entries(state, node, now, policy, products):
        if not entry.blocked and (
            ident not in heads or entry.order < heads[ident].order
        ):
            heads[ident] = entry
    if not heads:
        return None
    chosen = _turn(heads, policy, state.setdefault("_schedule_credit", {}))
    return heads[chosen].task


def preview(state, now, node=None):
    """冻结当前时间，模拟陆续空出槽位，跳过不适配的任务；不写工作区。"""
    policy = config(state)
    products = {p["id"]: p for p in policy["products"]}
    credit = deepcopy(state.get("_schedule_credit", {}))
    queues, result, blocked = {}, [], []
    for ident, entry in _entries(state, node, now, policy, products):
        if entry.blocked:
            blocked.append(entry.describe(products, policy))
        else:
            queues.setdefault(ident, []).append(entry)
    for queue in queues.values():
        queue.sort(key=lambda entry: entry.order, reverse=True)
    while queues:
        chosen = _turn(queues, policy, credit)
        row = queues[chosen].pop().describe(products, policy)
        row["rank"] = len(result) + 1
        result.append(row)
        if not queues[chosen]:
            del queues[chosen]
    return result + blocked
