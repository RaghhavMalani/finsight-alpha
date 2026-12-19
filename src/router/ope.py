"""Offline estimates of a policy's value from logs alone, for checking against the exact replay."""

from __future__ import annotations

from collections import Counter, defaultdict

import numpy as np

from .env import Logged, Task
from .policy import Linear, Policy, run


def estimates(policy: Policy, model: Linear, tasks: dict[str, Task], logs: list[Logged]) -> dict[str, dict[str, float | None]]:
    """Per task: the exact value, the model's guess, and the importance-weighted and doubly robust estimates.

    The logging policy is not recorded, so its probabilities are counts of what the logged models did
    in the same state. An estimate is None where no logged run took the policy's path.
    """
    by_task: dict[str, list[Logged]] = defaultdict(list)
    for r in logs:
        by_task[r.task_id].append(r)
    out = {}
    for tid, task in tasks.items():
        runs, took = by_task[tid], Counter()
        for r in runs:
            took.update((r.path[:i], a) for i, a in enumerate(r.path))
        visits = Counter()
        for (state, _), n in took.items():
            visits[state] += n
        target = run(policy, task)
        direct = model.q(task, (), target[0])
        weights, returns, robust = [], [], []
        for r in runs:
            w, dr = 1.0, direct
            for i, a in enumerate(r.path):
                state = r.path[:i]
                pick = policy(task, state)
                w *= (a == pick) * visits[state] / took[(state, a)]
                if w == 0:
                    break
                after = task.grade(r.path)["utility"] if i == len(r.path) - 1 else model.q(task, r.path[: i + 1], policy(task, r.path[: i + 1]))
                dr += w * (after - model.q(task, state, a))
            weights.append(w)
            returns.append(task.grade(r.path)["utility"])
            robust.append(dr)
        total = sum(weights)
        out[tid] = {"exact": task.grade(target)["utility"], "direct": direct,
                    "importance": float(np.dot(weights, returns) / total) if total else None, "doubly_robust": float(np.mean(robust)),
                    "supported": total > 0}
    return out
