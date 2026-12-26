"""A deterministic overload scenario with a virtual clock. Uses the real picker."""

import heapq
import json
import sys
from collections import Counter, defaultdict
from math import ceil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import scheduler  # noqa: E402


def simulate(slots):
    node = dict(id="pool", enabled=True, online=True, capabilities=[], slots=slots)
    policy = scheduler.demo_config()
    products = policy["products"][1:]
    tiers = {p["id"]: p["tier"] for p in products}
    durations = {"P1": 12, "P2": 20, "P3": 30}
    counts = {"P1": 1500, "P2": 900, "P3": 600}
    jobs = []
    for name, tier in tiers.items():
        for i in range(counts[tier]):
            jobs.append(
                dict(
                    id=f"{tier}-{i}",
                    product=name,
                    status="queued",
                    created=0,
                    priority=2,
                    priority_card=(i % 10 == 9),
                    key="image",
                    server=None,
                )
            )
    state = dict(servers=[node], scheduler=policy, tasks=jobs[::-1])
    clock = [0] * slots
    seen = set()
    samples = defaultdict(list)
    opening = Counter()
    first = {}
    for i in range(len(jobs)):
        now = heapq.heappop(clock)
        task = scheduler.pick(state, node, now)
        assert task and task["id"] not in seen
        seen.add(task["id"])
        task["status"] = "running"
        tier = tiers[task["product"]]
        first.setdefault(tier, (i + 1, task["id"], now))
        if i < 1000:
            opening[tier] += 1
        samples[tier].append(now)
        heapq.heappush(clock, now + durations[tier])
    assert len(seen) == 3000 and opening == {"P1": 500, "P2": 300, "P3": 200}
    assert first["P3"][0:2] == (3, "P3-9")
    assert scheduler.pick(state, node, max(clock)) is None

    def quantiles(a):
        return dict(
            count=len(a),
            p50=a[ceil(len(a) * 0.5) - 1],
            p95=a[ceil(len(a) * 0.95) - 1],
            max=a[-1],
        )

    return dict(
        slots=slots,
        seconds_per_task=durations,
        first_1000=dict(opening),
        first=first,
        waits_s={k: quantiles(v) for k, v in samples.items()},
        finish_s=max(clock),
    )


if __name__ == "__main__":
    print(json.dumps([simulate(n) for n in [4, 8]], ensure_ascii=False, indent=2))
