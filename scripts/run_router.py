"""Score research routers on the frozen tasks and write ``eval/router/report.json`` once."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.router import env, ope, policy  # noqa: E402

OUT = ROOT / "eval" / "router"
FROZEN = ("docs/u13-router.md", "scripts/run_router.py", "src/router/env.py", "src/router/policy.py", "src/router/ope.py",
          *(p for pair in env.SUITES.values() for p in pair))
MAIN, REPS, SEED = "v0.2.5.1", 20_000, 13


def sha(path: str) -> str:
    return hashlib.sha256((ROOT / path).read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def write_once(name: str, value: dict[str, Any]) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT / name).open("x", encoding="utf-8", newline="\n") as fh:
        json.dump(value, fh, indent=1, sort_keys=True, allow_nan=False)
        fh.write("\n")


def interval(values: np.ndarray) -> list[float]:
    """95% bootstrap interval for a mean over held-out groups of tasks."""
    rng = np.random.default_rng(SEED)
    draws = values[rng.integers(0, len(values), (REPS, len(values)))]
    total = draws.sum(axis=1)
    return [round(float(v), 4) for v in np.quantile(total[:, 0] / total[:, 1], [0.025, 0.975])]


def evaluate() -> dict[str, Any]:
    tasks = {s: {t.task_id: t for t in env.load_tasks(s)} for s in env.SUITES}
    logs = {s: env.load_logs(s) for s in env.SUITES}
    everything = {tid: t for s in tasks.values() for tid, t in s.items()}
    all_logs = [r for s in logs.values() for r in s]
    paths: dict[str, dict[str, list[tuple[str, ...]]]] = defaultdict(dict)
    estimate, folds = {}, {}
    for tid, task in tasks[MAIN].items():
        runs = [r.path for r in logs[MAIN] if r.task_id == tid]
        train = {k: t for k, t in everything.items() if t.group != task.group}  # matched pairs leave together
        learned = {"learned_from_logs": policy.from_logs(train, [r for r in all_logs if r.task_id in train]),
                   "learned_from_replay": policy.from_replay(train)}
        folds[tid] = {k: {n: round(w, 4) for n, w in m.weights.items()} for k, m in learned.items()}
        paths["logged_models"][tid] = runs
        paths["logged_without_inspect"][tid] = [policy.without_inspect(p) for p in runs]
        paths["run_everything"][tid] = [policy.run(policy.run_everything, task)]
        paths["gate_rule"][tid] = [policy.run(policy.gate_rule, task)]
        for name, m in learned.items():
            paths[name][tid] = [policy.run(m, task)]
        old = policy.from_logs(tasks["v0.2.5"], logs["v0.2.5"])
        paths["learned_from_v0.2.5_logs_only"][tid] = [policy.run(old, task)]
        m = learned["learned_from_logs"]
        estimate[tid] = ope.estimates(m, m, {tid: task}, logs[MAIN])[tid]

    best = {tid: t.grade(t.oracle()) for tid, t in tasks[MAIN].items()}
    results, by_group = {}, {}
    for name, per in paths.items():
        rows, cells = [], defaultdict(lambda: np.zeros(2))
        for tid, runs in per.items():
            task = tasks[MAIN][tid]
            grades = [task.grade(p) for p in runs]
            regret = [best[tid]["utility"] - g["utility"] for g in grades]
            cells[task.group] += (np.mean(regret), 1)
            rows += [(g, r) for g, r in zip(grades, regret)]
        values = np.array([cells[k] for k in sorted(cells)])
        by_group[name] = values
        won = [r for g, r in rows if g["verified"]]
        results[name] = {"runs": len(rows), "verified": len(won), "verified_rate": round(len(won) / len(rows), 4),
                         "oracle_minimal": sum(abs(r) < 1e-9 for r in won), "false_accepts": sum(g["false_accept"] for g, _ in rows),
                         "mean_usd": round(float(np.mean([g["usd"] for g, _ in rows])), 4),
                         "mean_calls": round(float(np.mean([g["calls"] for g, _ in rows])), 3),
                         "mean_regret": round(float(values[:, 0].sum() / values[:, 1].sum()), 4), "mean_regret_95": interval(values)}
    contrasts = {}
    for a, b in (("learned_from_logs", "logged_models"), ("learned_from_logs", "logged_without_inspect"), ("learned_from_logs", "gate_rule"),
                 ("learned_from_replay", "logged_models"), ("gate_rule", "logged_models")):
        d = np.column_stack([by_group[b][:, 0] - by_group[a][:, 0], by_group[b][:, 1]])
        contrasts[f"{a} vs {b}"] = {"regret_reduction": round(float(d[:, 0].sum() / d[:, 1].sum()), 4), "ci95": interval(d)}
    supported = [e for e in estimate.values() if e["supported"]]

    def error(key: str, rows: list[dict[str, Any]]) -> float | None:
        return round(float(np.mean([abs(r[key] - r["exact"]) for r in rows])), 4) if rows else None

    return {"schema": "router/1", "suite": MAIN, "held_out": "matched groups of tasks", "groups": len(next(iter(by_group.values()))),
            "results": results, "contrasts": contrasts,
            "paths": {n: {t: [list(p) for p in sorted(set(v))] for t, v in per.items()} for n, per in paths.items()},
            "oracle": {t: list(x.oracle()) for t, x in tasks[MAIN].items()},
            "offline_estimates": {"per_task": estimate, "supported_tasks": len(supported), "tasks": len(estimate),
                                  "mean_abs_error": {"direct": error("direct", list(estimate.values())),
                                                     "doubly_robust": error("doubly_robust", list(estimate.values())),
                                                     "importance_where_supported": error("importance", supported)}},
            "weights": folds, "unsupported_actions": list(env.UNSUPPORTED), "model_calls": 0,
            "claim_flags": {"generalises_beyond_these_tasks": False, "live_agent_improved": False}}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--freeze", action="store_true")
    mode.add_argument("--run", action="store_true")
    if ap.parse_args().freeze:
        write_once("freeze.json", {"schema": "router-freeze/1", "files": {p: sha(p) for p in FROZEN}})
        return 0
    moved = [p for p, h in json.loads((OUT / "freeze.json").read_text(encoding="utf-8"))["files"].items() if sha(p) != h]
    if moved:
        raise SystemExit(f"changed since the freeze: {moved}")
    commit = subprocess.run(["git", "log", "-1", "--format=%H", "--", "eval/router/freeze.json"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
    if not commit:
        raise SystemExit("commit the freeze before running")
    report = evaluate() | {"freeze_commit": commit}
    write_once("report.json", report)
    print(json.dumps({k: report[k] for k in ("results", "contrasts")}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
