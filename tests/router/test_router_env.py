"""The replay environment has to reproduce what really happened before it may say what would have."""

import json

import pytest

from src.router.env import EXPERIMENTS, ROOT, SUITES, load_logs, load_tasks

TASKS = {s: {t.task_id: t for t in load_tasks(s)} for s in SUITES}


@pytest.mark.parametrize("suite", SUITES)
def test_replay_gives_every_logged_run_its_recorded_grade(suite):
    logs = load_logs(suite)
    assert len(logs) == {"v0.2.5": 54, "v0.2.5.1": 72}[suite]
    for run in logs:
        task = TASKS[suite][run.task_id]
        assert all(a in task.allowed(run.path[:i]) for i, a in enumerate(run.path)), run
        assert task.grade(run.path)["verified"] == run.verified, run


def test_replay_gives_every_logged_run_its_recorded_spend():
    path = ROOT / SUITES["v0.2.5.1"][1]
    for line, run in zip(path.read_text(encoding="utf-8").splitlines(), load_logs("v0.2.5.1"), strict=True):
        d, got = json.loads(line), TASKS["v0.2.5.1"][run.task_id].grade(run.path)
        use = d["run"]["usage"]
        assert (got["usd"], got["seconds"], got["hifi"], got["calls"]) == pytest.approx(
            (use["experiment_cost_usd"], use["experiment_wall_seconds"], use["high_fidelity_runs"], use["tool_calls"]))
        statuses = [a["status"] for a in d["run"]["actions"] if a["status"] != "OK"]
        assert statuses == [TASKS["v0.2.5.1"][run.task_id].observe(k)["status"] for k in run.path if k in EXPERIMENTS]


@pytest.mark.parametrize("suite", SUITES)
def test_no_path_beats_the_sealed_oracle(suite):
    for task in TASKS[suite].values():
        assert task.grade(task.best_path())["utility"] == pytest.approx(task.grade(task.oracle())["utility"]), task.task_id
        assert task.grade(task.oracle())["verified"]
