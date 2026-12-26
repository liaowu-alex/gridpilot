"""Parent IDs link executable tasks. Progress is derived from current attempts."""

from collections import defaultdict


def summary(group, children):
    # Insertion order determines which nonempty stage the parent displays.
    counts = dict.fromkeys(
        ("running", "queued", "held", "failed", "cancelled", "success"), 0
    )
    for task in children:
        stage = task["status"]
        if stage == "queued" and task.get("held"):
            stage = "held"
        counts[stage] += 1
    return {
        **{key: group[key] for key in ("id", "name", "owner", "created")},
        "updated": max(t["updated"] for t in children),
        "child_ids": [t["id"] for t in children],
        "total": len(children),
        "counts": counts,
        "status": next(key for key, count in counts.items() if count),
        "progress": sum(t["progress"] for t in children) // len(children),
    }


def summaries(state):
    # The queue is newest-first. Preserve submission order within a group,
    # including siblings submitted in the same second.
    by_parent = defaultdict(list)
    for task in reversed(state["tasks"]):
        if parent := task.get("parent_id"):
            by_parent[parent].append(task)
    return [
        summary(group, by_parent[group["id"]])
        for group in state.get("groups", [])
        if group["id"] in by_parent
    ]
