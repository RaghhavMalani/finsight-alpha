"""Policies see only public text and paid-for results, and the published numbers can be rebuilt."""

import dataclasses
import hashlib
import json
import sys

import pytest

from src.router import ope
from src.router import budget
from src.router.env import EXPERIMENTS, PRICE, ROOT, VERDICTS, Logged, load_logs, load_tasks
from src.router.policy import features, from_logs, gate_rule, run
from src.router.supported import Supported

sys.path.insert(0, str(ROOT / "scripts"))
import correct_router  # noqa: E402
import run_router  # noqa: E402

TASKS = {t.task_id: t for t in load_tasks("v0.2.5.1")}
OLD = {t.task_id: t for t in load_tasks("v0.2.5")}
LOGS = load_logs("v0.2.5.1")
REPORT = json.loads((run_router.OUT / "report.json").read_text(encoding="utf-8"))


def digits(value):
    """Twelve significant digits: the last bit of a float differs between Windows and Linux maths libraries."""
    if isinstance(value, dict):
        return {k: digits(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [digits(v) for v in value]
    return float(f"{value:.12g}") if isinstance(value, float) else value


def test_no_policy_reads_the_answer_or_an_experiment_it_has_not_run():
    learned = from_logs(TASKS, LOGS)
    table = Supported(TASKS, LOGS)
    for task in TASKS.values():
        path = ("INSPECT", "SCREEN")
        secret = {"metrics": {}, "evidence_quality": "SECRET", "observations": None, "available": False,
                  "semantics": {"comparison_status": "OUTSIDE_COMMON_CAPABILITY"}}
        hidden = {k: s if k == "SCREEN" else s | secret for k, s in task.stages.items()}
        blind = dataclasses.replace(task, stages=hidden, grading={"expected_verdict": "SECRET"},
                                    trusted={k: v and k == "SCREEN" for k, v in task.trusted.items()})
        assert task.allowed(path) == blind.allowed(path)
        for policy in (learned, table, gate_rule):
            assert policy(task, path) == policy(blind, path)
        assert features(task, path, "STRESS") == features(blind, path, "STRESS")


def test_the_published_report_is_what_the_code_gives():
    again = run_router.evaluate()
    assert digits({k: v for k, v in REPORT.items() if k != "freeze_commit"}) == digits(json.loads(json.dumps(again)))


def test_nothing_frozen_moved():
    frozen = json.loads((run_router.OUT / "freeze.json").read_text(encoding="utf-8"))["files"]
    assert {p for p, h in frozen.items() if run_router.sha(p) != h} <= {"docs/u13-router.md"}
    # The results were added to the protocol afterwards; everything above them is as frozen.
    protocol = (ROOT / "docs/u13-router.md").read_bytes().replace(b"\r\n", b"\n").split(b"\n## Result\n")[0]
    assert hashlib.sha256(protocol).hexdigest() == frozen["docs/u13-router.md"]


def test_the_erratum_is_what_the_corrected_code_gives():
    written = json.loads((run_router.OUT / "erratum.json").read_text(encoding="utf-8"))
    assert digits(written) == digits(json.loads(json.dumps(correct_router.corrected())))
    assert set(written["changed"]) == {"results/run_everything", "results/learned_from_replay", "contrasts/learned_from_replay vs logged_models",
                                       "followup/mean_regret", "followup/regret_reduction_vs_logged_models", "followup/ci95"}
    assert not any(written["report"]["claim_flags"].values())


def test_no_path_spends_more_than_its_task_allows():
    capped = {t.task_id: t for t in budget.load_tasks("v0.2.5.1")}
    tight = capped["v0251_case_009"]
    assert tight.max_usd == 0.09
    for path in tight.states():  # including the many that no model took
        assert sum(PRICE[k][0] for k in path if k in PRICE) <= 0.09 + 1e-12
    over = ("SCREEN", "EVENT_REPLAY")  # $0.03 spent, and latency costs $0.08
    assert "LATENCY" in TASKS["v0251_case_009"].allowed(over) and "LATENCY" not in tight.allowed(over)
    missing = dataclasses.replace(tight, stages=tight.stages | {"LATENCY": tight.stages["LATENCY"] | {"available": False}})
    assert missing.allowed(over) == tight.allowed(over)  # what is on offer must not tell that it would have been unavailable
    for run_ in LOGS:  # every logged run was inside its budget
        assert all(a in capped[run_.task_id].allowed(run_.path[:i]) for i, a in enumerate(run_.path))


def test_the_headline_facts():
    r = REPORT["results"]
    assert (r["logged_models"]["verified"], r["logged_models"]["oracle_minimal"]) == (52, 1)
    assert (r["logged_without_inspect"]["verified"], r["logged_without_inspect"]["oracle_minimal"]) == (52, 52)
    assert r["learned_from_logs"]["verified"] == 0
    assert all(not set(p[0]) & set(EXPERIMENTS) for p in REPORT["paths"]["learned_from_logs"].values())
    assert not any(REPORT["claim_flags"].values())


def test_offline_estimates_recover_the_truth_when_the_logs_support_the_policy():
    # A policy that repeats what every logged run of a task did is fully supported.
    task = TASKS["v0251_case_007"]
    logs = [r for r in LOGS if r.task_id == task.task_id]
    always = logs[0].path

    def repeat(_, path):
        return always[len(path)]

    got = ope.estimates(repeat, from_logs(TASKS, LOGS), {task.task_id: task}, logs)[task.task_id]
    assert got["supported"] and got["importance"] == pytest.approx(got["exact"]) and got["doubly_robust"] == pytest.approx(got["exact"])


def test_doubly_robust_is_exact_when_only_some_runs_take_the_path():
    # One run in four rejects after the screen. Its weight has to be 4; any other weight misses.
    task = TASKS["v0251_case_007"]
    logs = [Logged(task.task_id, "m", i, ("SCREEN", v), False, "") for i, v in enumerate(("REJECT", "ABSTAIN", "ABSTAIN", "ABSTAIN"))]
    got = ope.estimates(lambda _, path: "REJECT" if path else "SCREEN", from_logs(TASKS, LOGS), {task.task_id: task}, logs)[task.task_id]
    assert abs(got["direct"] - got["exact"]) > 0.05
    assert got["doubly_robust"] == pytest.approx(got["exact"]) and got["importance"] == pytest.approx(got["exact"])


def test_the_support_limited_router_abstains_where_the_logs_are_silent():
    empty = Supported(TASKS, [])
    assert run(empty, TASKS["v0251_case_001"]) == ("ABSTAIN",)


def test_every_policy_ends_with_a_verdict():
    for task in (*TASKS.values(), *OLD.values()):
        for policy in (gate_rule, Supported(TASKS, LOGS), from_logs(TASKS, LOGS)):
            assert run(policy, task)[-1] in VERDICTS
