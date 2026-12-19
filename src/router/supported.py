"""A router that only does what the logs show working in the same kind of state.

Added after the frozen run showed the regression router rejecting every idea untested, an action no
log contained. It keeps a table instead of a formula, so it has no opinion about what it never saw.
"""

from __future__ import annotations

import math
from collections import defaultdict

from .env import EXPERIMENTS, Logged, Task
from .policy import gates, read_evidence


def situation(task: Task, path: tuple[str, ...]) -> frozenset[str]:
    return frozenset(k for k, on in read_evidence(task, path).items() if on) | ({"inspected"} if "INSPECT" in path else set())


def kind(task: Task, path: tuple[str, ...], action: str) -> str:
    """Experiments by their role here: the next one the gate text names, or the cheapest other."""
    if action not in EXPERIMENTS or action == "SCREEN":
        return action
    named = [k for k in EXPERIMENTS if k in gates(task)["named"] and k not in path]
    return "NEXT_NAMED" if named and action == named[0] else "OTHER_NAMED" if action in named else "UNNAMED"


class Supported:
    def __init__(self, tasks: dict[str, Task], logs: list[Logged]) -> None:
        seen: dict[tuple[frozenset[str], str], dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
        for run in logs:
            task, u = tasks[run.task_id], tasks[run.task_id].grade(run.path)["utility"]
            for i, a in enumerate(run.path):
                seen[situation(task, run.path[:i]), kind(task, run.path[:i], a)][run.task_id].append(u)
        # Runs of one task are near copies, so support is counted in tasks, and little support is marked down.
        self.value = {k: (sum(sum(v) / len(v) for v in by.values()) / len(by)) - 0.5 / math.sqrt(len(by)) for k, by in seen.items()}

    def __call__(self, task: Task, path: tuple[str, ...]) -> str:
        here = situation(task, path)
        known = {a: self.value[here, k] for a in task.allowed(path) if (here, k := kind(task, path, a)) in self.value}
        return max(known, key=known.__getitem__) if known else "ABSTAIN"
