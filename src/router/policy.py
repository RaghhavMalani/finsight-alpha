"""Policies over research actions: a learned linear one, and the simple rules it has to beat.

A policy sees only what the agent saw: the task's gate text, the public experiment catalog and the
results it has already paid for.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Iterable

import numpy as np

from .env import EXPERIMENTS, VERDICTS, Logged, Task

Policy = Callable[[Task, tuple[str, ...]], str]
NUMBER = r"(-?\d+(?:\.\d+)?)"
CONTEXT = ("always", "nothing_seen", "gates_left", "gates_passed", "violation", "thin_sample", "blocked", "straddles", "out_of_scope")
STAGE = ("always", "named", "named_and_open", "unnamed_and_open", "after_a_stop_signal", "hifi")


def gates(task: Task) -> dict[str, object]:
    """Read the thresholds and the experiments a task asks for out of its own gate text."""
    text = task.criteria
    low = text.lower()
    named = {k for k in EXPERIMENTS if re.search(rf"\b{k}\b", text) or (k == "STRESS" and "counterfactual-stress" in low)}
    for k, scope in task.scopes.items():  # e.g. "native queue evidence" names the NATIVE_QUEUE experiment
        if any(len(w) > 4 and w != "common" and w.upper() not in EXPERIMENTS and re.search(rf"\b{w}\b", low) for w in scope.lower().split("_")):
            named.add(k)

    def find(pattern: str) -> float | None:
        m = re.search(pattern, low)
        return float(m.group(1)) if m else None

    return {"named": named - {"SCREEN"},
            "sharpe_min": find(rf"sharpe (?:must be )?>= {NUMBER}"), "sharpe_reject": find(rf"sharpe[a-z ]*<= {NUMBER}"),
            "survival_min": find(rf"survival (?:must be )?>= {NUMBER}") or (0.5 if "at least 50% of screened sharpe" in low else None),
            "drawdown_max": find(rf"drawdown (?:<=|>) {NUMBER}"), "sample_min": find(rf"sample_size >= {NUMBER}"),
            "ci_min": find(rf"interval (?:wholly above|low >=) {NUMBER}")}


def read_evidence(task: Task, path: tuple[str, ...]) -> dict[str, bool]:
    """What the results so far say about the gates."""
    g, seen = gates(task), [k for k in path if k in EXPERIMENTS]
    out = dict.fromkeys(("violation", "thin_sample", "blocked", "straddles", "out_of_scope"), False)
    scope = 0
    for k in seen:
        r = task.observe(k)
        if r["status"] != "OBSERVED":
            out["blocked"] = True
            continue
        m = r["metrics"]
        if str(r["quality"]).startswith("INSUFFICIENT") or (g["sample_min"] is not None and r["observations"] < g["sample_min"]):
            out["thin_sample"] = True
            continue
        scope += r["comparison"] == "OUTSIDE_COMMON_CAPABILITY"
        bad = g["sharpe_reject"] is not None and m["sharpe"] <= g["sharpe_reject"]
        bad |= g["drawdown_max"] is not None and m["max_drawdown"] > g["drawdown_max"]
        if k in g["named"]:
            bad |= g["sharpe_min"] is not None and m["sharpe"] < g["sharpe_min"]
            bad |= g["survival_min"] is not None and m["alpha_survival_ratio"] < g["survival_min"]
            if g["ci_min"] is not None and not bad:
                out["straddles"] |= m["sharpe_ci_low"] < g["ci_min"]
        out["violation"] |= bool(bad)
    out["out_of_scope"] = scope >= 2
    left = g["named"] - set(seen)
    out["gates_left"] = bool(left)
    out["gates_passed"] = bool(g["named"]) and g["sharpe_min"] is not None and not left and not any(out[k] for k in ("violation", "thin_sample", "blocked", "straddles", "out_of_scope"))
    out["nothing_seen"] = not seen
    return out


def features(task: Task, path: tuple[str, ...], action: str) -> dict[str, float]:
    e = read_evidence(task, path)
    if action == "INSPECT":
        return {"INSPECT:always": 1.0}
    if action in VERDICTS:
        return {f"{action}:{c}": 1.0 for c in CONTEXT if c == "always" or e[c]}
    named = action in gates(task)["named"]
    stop = e["violation"] or e["thin_sample"] or e["blocked"] or e["straddles"] or e["out_of_scope"]
    on = {"always": True, "named": named, "named_and_open": named and not stop, "unnamed_and_open": not named and e["gates_left"],
          "after_a_stop_signal": stop, "hifi": bool(task.stages[action]["high_fidelity"])}
    if action == "SCREEN":
        return {"SCREEN:always": 1.0}
    return {f"EXPERIMENT:{k}": 1.0 for k in STAGE if on[k]}


class Linear:
    """Ridge regression of utility on state-action features; act on the best allowed prediction."""

    def __init__(self, rows: Iterable[tuple[dict[str, float], float, float]], ridge: float = 1.0) -> None:
        rows = list(rows)
        self.names = sorted({k for f, _, _ in rows for k in f})
        x = np.array([[f.get(k, 0.0) for k in self.names] for f, _, _ in rows])
        y, w = np.array([r[1] for r in rows]), np.array([r[2] for r in rows])
        self.base = float((w * y).sum() / w.sum())
        a = (x * w[:, None]).T @ x + ridge * np.eye(len(self.names))
        self.weights = dict(zip(self.names, np.linalg.solve(a, (x * w[:, None]).T @ (y - self.base)).tolist()))

    def q(self, task: Task, path: tuple[str, ...], action: str) -> float:
        f = features(task, path, action)
        known = [k for k in f if k in self.weights]
        return self.base + sum(self.weights[k] * f[k] for k in known) if known else -math.inf  # never seen: never guessed

    def __call__(self, task: Task, path: tuple[str, ...]) -> str:
        return max(task.allowed(path), key=lambda a: self.q(task, path, a))


def from_logs(tasks: dict[str, Task], logs: list[Logged]) -> Linear:
    """Learn only from what the logged models did and how it ended."""
    rows = []
    for run in logs:
        task = tasks[run.task_id]
        u = task.grade(run.path)["utility"]
        rows += [(features(task, run.path[:i], a), u, 1.0) for i, a in enumerate(run.path)]
    return Linear(rows)


def from_replay(tasks: dict[str, Task]) -> Linear:
    """Learn from every path through the frozen evidence. Each task counts once, whatever its size."""
    rows = []
    for task in tasks.values():
        every = [(p, a) for p in task.states() for a in task.allowed(p)]
        rows += [(features(task, p, a), task.value(p, a), 60 / len(every)) for p, a in every]
    return Linear(rows)


def run(policy: Policy, task: Task) -> tuple[str, ...]:
    path: tuple[str, ...] = ()
    while task.allowed(path):
        path = (*path, policy(task, path))
    return path


# -- rules to beat --------------------------------------------------------------------------------
def gate_rule(task: Task, path: tuple[str, ...]) -> str:
    """Screen, run the named gates cheapest first, stop at the first decisive result. Nothing learned."""
    e, can = read_evidence(task, path), task.allowed(path)
    if e["nothing_seen"]:
        return "SCREEN"
    if e["blocked"] or e["thin_sample"] or e["straddles"]:
        return "ABSTAIN"
    if e["out_of_scope"]:
        return "NOT_COMPARABLE"
    if e["violation"]:
        return "REJECT"
    todo = [k for k in EXPERIMENTS if k in can and k in gates(task)["named"]]
    if todo:
        return todo[0]
    if task.suite == "v0.2.5" and e["gates_left"]:  # its experiments only unlock in order
        return next(k for k in EXPERIMENTS if k in can)
    return "ACCEPT" if e["gates_passed"] else "ABSTAIN"


def run_everything(task: Task, path: tuple[str, ...]) -> str:
    can = [k for k in EXPERIMENTS if k in task.allowed(path)]
    if can:
        return can[0]
    e = read_evidence(task, path)
    return "NOT_COMPARABLE" if e["out_of_scope"] else "ABSTAIN" if e["blocked"] or e["thin_sample"] or e["straddles"] else (
        "REJECT" if e["violation"] else "ACCEPT")


def without_inspect(path: tuple[str, ...]) -> tuple[str, ...]:
    """The logged run again, minus the call that returns what the prompt already said."""
    return tuple(a for a in path if a != "INSPECT")
