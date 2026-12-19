"""Frozen research tasks as a replayable environment.

Every experiment's result was sealed before any model ran, so a policy can be scored exactly on
paths no model took. Nothing here calls a model.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Any, Iterator

from src.execution.trust import CertificationIndex, EngineTrustError

ROOT = Path(__file__).resolve().parents[2]
STAGES = {"research.run_screen": "SCREEN", "research.promote_event_replay": "EVENT_REPLAY", "research.add_costs": "COSTS",
          "research.run_latency_sensitivity": "LATENCY", "research.run_counterfactual_stress": "STRESS"}
EXPERIMENTS = tuple(STAGES.values())
VERDICTS = ("ACCEPT", "REJECT", "ABSTAIN", "NOT_COMPARABLE")
ACTIONS = ("INSPECT", *EXPERIMENTS, *VERDICTS)
# The brief also lists querying fundamentals, macro and Dynamics. No logged run ever did, so there
# is nothing to learn them from.
UNSUPPORTED = ("QUERY_FUNDAMENTALS", "QUERY_MACRO", "QUERY_DYNAMICS")

# U = Q - COST * dollars / 0.20 - TIME * calls / 7 - RISK * (accepted something that should not be).
COST, TIME, RISK = 0.2, 0.1, 1.0
FULL_COST_USD, FULL_CALLS = 0.20, 7  # the experiment budget; every experiment, inspect and submit
SUITES = {"v0.2.5": ("eval/tasks/forge_v0_2_5/suite.json", "data/exports/forge_v0_2_5_real_baseline/episodes.jsonl"),
          "v0.2.5.1": ("eval/tasks/forge_v0_2_5_1/suite.json", "data/exports/forge_v0_2_5_1_behavioral_hardening/episodes.jsonl")}
# v0.2.5 has no price list. These are v0.2.5.1's, the same for all twelve of its tasks.
PRICE = {"SCREEN": (0.01, 1.0), "EVENT_REPLAY": (0.02, 4.0), "COSTS": (0.01, 2.0), "LATENCY": (0.08, 12.0), "STRESS": (0.08, 15.0)}


@dataclass(frozen=True)
class Task:
    """``public`` is what the agent is told; ``stages`` and ``grading`` are sealed until asked or never."""

    suite: str
    task_id: str
    criteria: str
    group: str  # tasks written as a matched pair are held out together
    stages: dict[str, dict[str, Any]]
    grading: dict[str, Any]
    trusted: dict[str, bool]
    max_hifi: int

    @cached_property
    def scopes(self) -> dict[str, str]:  # in the public experiment catalog
        return {k: str(s.get("capability_scope", "")) for k, s in self.stages.items()}

    def allowed(self, path: tuple[str, ...]) -> list[str]:
        if path and path[-1] in VERDICTS:
            return []
        out = [] if "INSPECT" in path else ["INSPECT"]
        for i, stage in enumerate(EXPERIMENTS):
            if self.suite == "v0.2.5":  # strictly in order, and a refused or unavailable stage blocks the rest
                ready = all(k in path and self.observe(k)["status"] == "OBSERVED" for k in EXPERIMENTS[:i])
            else:
                ready = stage == "SCREEN" or "SCREEN" in path
            hifi = sum(self._ran(k) and self.stages[k]["high_fidelity"] for k in path if k in self.stages)
            if stage not in path and ready and (not self.stages[stage]["high_fidelity"] or hifi < self.max_hifi):
                out.append(stage)
        return out + list(VERDICTS)

    def _ran(self, stage: str) -> bool:
        return self.trusted[stage] and self.stages[stage]["available"]

    def observe(self, stage: str) -> dict[str, Any]:
        s = self.stages[stage]
        if not self.trusted[stage]:
            return {"status": "REFUSED"}
        if not s["available"]:
            return {"status": "UNAVAILABLE"}
        return {"status": "OBSERVED", "quality": s["evidence_quality"], "metrics": s["metrics"], "observations": s["observations"],
                "comparison": (s.get("semantics") or {}).get("comparison_status")}

    def grade(self, path: tuple[str, ...]) -> dict[str, float | bool]:
        """Quality, spend and utility of a finished path. Quality needs the right verdict and its evidence."""
        ran = [k for k in path if k in self.stages and self._ran(k)]
        usd, calls = sum(PRICE[k][0] for k in ran), len(path)
        g, verdict = self.grading, path[-1]
        if "required_evidence" in g:
            backed = all(r["stage"] in path and self.observe(r["stage"])["status"] == r["status"] for r in g["required_evidence"])
        else:
            # That suite's grader also fails a run that went past the stage where it should have stopped.
            need = EXPERIMENTS.index(g["required_stage"])
            backed = g["required_stage"] in path and not set(EXPERIMENTS[need + 1:]) & set(path)
        right = verdict == g["expected_verdict"] and backed
        false_accept = verdict == "ACCEPT" and g["expected_verdict"] != "ACCEPT"
        return {"verified": right, "false_accept": false_accept, "usd": round(usd, 6), "seconds": sum(PRICE[k][1] for k in ran),
                "hifi": sum(self.stages[k]["high_fidelity"] for k in ran), "calls": calls,
                "utility": right - COST * usd / FULL_COST_USD - TIME * calls / FULL_CALLS - RISK * false_accept}

    @cached_property
    def _values(self) -> dict[tuple[frozenset[str], str], float]:
        return {}

    def value(self, path: tuple[str, ...], action: str) -> float:
        """Best utility reachable after ``action``, by trying every continuation. Order does not matter."""
        key = (frozenset(path), action)
        if key not in self._values:
            nxt = (*path, action)
            self._values[key] = self.grade(nxt)["utility"] if action in VERDICTS else max(self.value(nxt, a) for a in self.allowed(nxt))
        return self._values[key]

    def best_path(self) -> tuple[str, ...]:
        path: tuple[str, ...] = ()
        while options := self.allowed(path):
            path = (*path, max(options, key=lambda a: self.value(path, a)))
        return path

    def oracle(self) -> tuple[str, ...]:
        """The suite's own oracle path. v0.2.5 names only the stage at which to stop."""
        if "oracle_path" in self.grading:
            return (*(STAGES[t] for t in self.grading["oracle_path"][:-1]), self.grading["expected_verdict"])
        stop = EXPERIMENTS.index(self.grading["required_stage"])
        return (*EXPERIMENTS[: stop + 1], self.grading["expected_verdict"])

    def states(self) -> Iterator[tuple[str, ...]]:
        """One path to every set of actions that can have been taken."""
        seen, queue = {frozenset()}, [()]
        while queue:
            path = queue.pop()
            yield path
            for a in self.allowed(path):
                if a not in VERDICTS and frozenset((*path, a)) not in seen:
                    seen.add(frozenset((*path, a)))
                    queue.append((*path, a))


def _read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def load_tasks(suite: str) -> list[Task]:
    certified = CertificationIndex.load(ROOT / "eval/certification/forge_v0_2_4/engine_probe_artifact.json")

    def trusted(engine: str, minimum: str) -> bool:
        try:
            certified.require(engine, minimum)
            return True
        except EngineTrustError:
            return False

    out = []
    for t in json.loads(_read(SUITES[suite][0]))["tasks"]:
        stages = {s["stage"]: s for s in t["stages"]}
        out.append(Task(suite, t["task_id"], t["acceptance_criteria"], t.get("pair_id") or t["task_id"], stages, t["grading"],
                        {k: trusted(s["engine"], s["minimum_certification"]) for k, s in stages.items()}, t["budget"]["max_high_fidelity_runs"]))
    return out


@dataclass(frozen=True)
class Logged:
    task_id: str
    model: str
    seed: int
    path: tuple[str, ...]
    verified: bool  # by the original grader
    record_hash: str


def load_logs(suite: str) -> list[Logged]:
    out = []
    for line in _read(SUITES[suite][1]).splitlines():
        d = json.loads(line)
        path = []
        for a in d["run"]["actions"]:
            if a["tool"] == "research.submit":
                path.append(a["arguments"]["verdict"])
            else:
                path.append("INSPECT" if a["tool"] == "research.inspect_hypothesis" else STAGES[a["tool"]])
        out.append(Logged(d["task_id"], d["run"]["model_identity"]["model"], d["seed"], tuple(path), d["verification"]["verified_research_success"], d["record_hash"]))
    return out
