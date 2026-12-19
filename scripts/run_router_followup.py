"""Score the support-limited router. Exploratory: designed after ``eval/router/report.json`` was seen."""

from __future__ import annotations

import json
from collections import defaultdict

import numpy as np

from run_router import MAIN, OUT, env, interval, policy, write_once
from src.router.supported import Supported


def main() -> None:
    tasks = {t.task_id: t for s in env.SUITES for t in env.load_tasks(s)}
    logs = [r for s in env.SUITES for r in env.load_logs(s)]
    reduction, rows = defaultdict(lambda: np.zeros(2)), {}
    for tid, task in tasks.items():
        if task.suite != MAIN:
            continue
        train = {k: t for k, t in tasks.items() if t.group != task.group}
        path = policy.run(Supported(train, [r for r in logs if r.task_id in train]), task)
        best, got = task.grade(task.oracle()), task.grade(path)
        logged = [best["utility"] - task.grade(r.path)["utility"] for r in logs if r.task_id == tid]
        regret = best["utility"] - got["utility"]
        reduction[task.group] += (np.mean(logged) - regret, 1)
        rows[tid] = {"path": list(path), "verified": got["verified"], "false_accept": got["false_accept"], "usd": got["usd"],
                     "regret": round(regret, 4), "logged_mean_regret": round(float(np.mean(logged)), 4)}
    d = np.array([reduction[k] for k in sorted(reduction)])
    won = [r for r in rows.values() if r["verified"]]
    write_once("followup.json", {
        "schema": "router-followup/1", "status": "EXPLORATORY", "reason": "designed after the frozen report was seen",
        "suite": MAIN, "tasks": rows, "verified": len(won), "runs": len(rows), "oracle_minimal": sum(abs(r["regret"]) < 1e-9 for r in won),
        "false_accepts": sum(r["false_accept"] for r in rows.values()), "mean_regret": round(float(np.mean([r["regret"] for r in rows.values()])), 4),
        "regret_reduction_vs_logged_models": round(float(d[:, 0].sum() / d[:, 1].sum()), 4), "ci95": interval(d)})
    print(json.dumps(json.loads((OUT / "followup.json").read_text(encoding="utf-8")), indent=1))


if __name__ == "__main__":
    main()
