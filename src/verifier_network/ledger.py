"""What the harness recorded: every configuration a search tried, with its data, written once."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from hashlib import sha256
from typing import Any

import numpy as np

TRIAL_DATA = ("returns", "losses")  # what a search is scored on; links scopes that share a trial
OUTCOMES = ("evaluated", "failed")
# Absolute correlation. Rescaled, shifted, flipped and rounded copies pass it; two weak forecasters of
# one target, whose losses can correlate at 0.9996, do not.
SAME_TRIAL = 0.99999


def _array(data: Any, what: str) -> np.ndarray:
    a = np.array(data, dtype=np.float64)
    if a.ndim != 1 or a.size < 1:
        raise ValueError(f"{what} must be a non-empty one-dimensional array")
    if not np.isfinite(a).all():
        raise ValueError(f"{what} contain a missing or infinite value; drop the origin for every model or record a failed fit")
    a.setflags(write=False)
    return a


def _shape(a: np.ndarray) -> np.ndarray | None:
    """The array centred and scaled to length one, or None if it does not vary."""
    z = a - a.mean()
    norm = float(np.linalg.norm(z))
    return z / norm if norm > 1e-12 * max(1.0, float(np.abs(a).max())) * math.sqrt(a.size) else None


@dataclass
class TrialLedger:
    """Every equation, parameter set or strategy a search evaluates is one hypothesis.

    The harness writes it while it evaluates; verifiers read the data from here and never from a
    claim. Each fact about a hypothesis is written once: recording it again with other data is
    refused, so a lucky re-run cannot replace or join the first. A run with another seed is another
    hypothesis and must say so in its configuration.
    """

    scope: str
    family: str  # who ran the search: N is corrected across a family
    loss_horizon: int = 1  # forecast overlap of the recorded losses, in origins
    smallest_effect: float | None = None  # in standard deviations, fixed before the search
    closed: bool = field(default=False, init=False)
    _trials: dict[str, dict[str, Any]] = field(default_factory=dict, init=False, repr=False)
    _baselines: dict[str, np.ndarray] = field(default_factory=dict, init=False, repr=False)

    def __post_init__(self) -> None:
        if not self.scope or not self.family:
            raise ValueError("a ledger must name its scope and its family (who ran the search)")
        if isinstance(self.loss_horizon, bool) or not isinstance(self.loss_horizon, int) or self.loss_horizon < 1:
            raise ValueError("loss_horizon must be an integer >= 1")
        if self.smallest_effect is not None and not 0 < float(self.smallest_effect) < math.inf:
            raise ValueError("smallest_effect must be positive and finite")

    def _open(self) -> None:
        if self.closed:
            raise ValueError(f"scope {self.scope!r} is closed: its search has ended")

    def _aligned(self, losses: np.ndarray) -> None:
        others = [t["losses"] for t in self._trials.values() if "losses" in t] + list(self._baselines.values())
        if others and len(others[0]) != len(losses):
            raise ValueError(f"{len(losses)} losses do not line up with the {len(others[0])} origins already recorded")

    def record(self, config: dict[str, Any] | str, outcome: str = "evaluated", *, p_value: float | None = None,
               returns: Any = None, losses: Any = None, series: Any = None) -> str:
        """Record one evaluation and return the hypothesis id a claim must use as its ``claim_id``."""
        self._open()
        if outcome not in OUTCOMES:
            raise ValueError(f"outcome must be one of {OUTCOMES}")
        key = config if isinstance(config, str) else json.dumps(config, sort_keys=True, default=str)
        facts: dict[str, Any] = {k: _array(v, k) for k, v in (("returns", returns), ("losses", losses), ("series", series))
                                 if v is not None}
        if p_value is not None:
            if not 0.0 <= float(p_value) <= 1.0:
                raise ValueError("p_value must lie in [0, 1]")
            facts["p_value"] = float(p_value)
        if outcome == "failed" and facts:
            raise ValueError("a failed fit has no statistics to record")
        if "losses" in facts:
            self._aligned(facts["losses"])
        old = self._trials.get(key, {})
        for k, v in facts.items():
            if k in old and not np.array_equal(old[k], v):
                raise ValueError(f"{k} for {key[:60]!r} are already recorded; another run is another hypothesis")
        # A success never erases an earlier failure of the same configuration, nor the reverse.
        self._trials[key] = {**old, **facts, "outcomes": sorted({*old.get("outcomes", []), outcome})}
        return key

    def record_baseline(self, name: str, losses: Any) -> None:
        """A naive baseline's per-origin losses. Baselines are not hypotheses and do not count in N."""
        self._open()
        a = _array(losses, "losses")
        if name in self._baselines and not np.array_equal(self._baselines[name], a):
            raise ValueError(f"baseline {name!r} is already recorded with other data")
        self._aligned(a)
        self._baselines[name] = a

    def close(self) -> "TrialLedger":
        """End the search. Only a closed search can be graded, so N cannot grow after a verdict."""
        self.closed = True
        return self

    def __contains__(self, key: str) -> bool:
        return key in self._trials

    @property
    def n_hypotheses(self) -> int:
        return len(self._trials)

    @property
    def evaluated(self) -> list[str]:
        """Hypotheses with a completed evaluation. A failed fit counts in N but has no statistics."""
        return sorted(k for k, t in self._trials.items() if "evaluated" in t["outcomes"])

    @property
    def baselines(self) -> dict[str, np.ndarray]:
        return dict(self._baselines)

    def get(self, key: str, what: str) -> Any:
        return self._trials.get(key, {}).get(what)

    def values(self, what: str) -> dict[str, Any]:
        """``what`` for each evaluated hypothesis that has it."""
        return {k: self._trials[k][what] for k in self.evaluated if what in self._trials[k]}

    def shapes(self) -> dict[int, np.ndarray]:
        """Every trial's returns and losses, centred and scaled, stacked by length."""
        out: dict[int, list[np.ndarray]] = {}
        for t in self._trials.values():
            for k in TRIAL_DATA:
                if k in t and (z := _shape(t[k])) is not None:
                    out.setdefault(z.size, []).append(z)
        return {n: np.array(v) for n, v in out.items()}

    def digest(self) -> str:
        def plain(v: Any) -> Any:
            return sha256(v.tobytes()).hexdigest() if isinstance(v, np.ndarray) else v

        body = {"scope": self.scope, "family": self.family, "loss_horizon": self.loss_horizon, "smallest_effect": self.smallest_effect,
                "trials": {k: {n: plain(v) for n, v in t.items()} for k, t in self._trials.items()},
                "baselines": {k: plain(v) for k, v in self._baselines.items()}}
        return sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()


@dataclass(frozen=True)
class Round:
    """The correction a claim pays: its N, and its part of the significance level."""

    number: int
    capacity: int  # the N every claim in the round is corrected for

    @classmethod
    def for_tries(cls, n: int, planned: int) -> "Round":
        """Room for the planned number of tries, doubled until ``n`` fits."""
        number, capacity = 1, planned
        while capacity < n:
            number, capacity = number + 1, 2 * capacity
        return cls(number, capacity)

    @property
    def spend(self) -> float:
        """This round's part of the significance level. Over all rounds the parts add up to one."""
        return 6 / (math.pi * self.number) ** 2


class LedgerRegistry:
    """The harness's ledgers, one per search scope; a scope is opened once.

    A claim is corrected over every scope reachable from its own through a shared family or a
    shared trial, however many steps away. So a search cannot shrink N by spreading over many
    one-entry scopes, or by re-running its winner alone under another name.

    Research goes on after a verdict, and a producer can choose when to ask for one. So the
    correction must not depend on when that is. A family says before its first trial how many it
    plans (one, if it does not say). Up to that many, a claim is in round 1. Each later round has
    twice the room and a smaller part of the significance level. Only N decides the round, and a
    scope keeps the one it was first graded in. At most ``capacity`` tries are ever tested in a
    round, each at its part of alpha over ``capacity``, so a family's chance of any false verdict
    stays within alpha however often, and at whatever moment, it grades.
    """

    def __init__(self) -> None:
        self._ledgers: dict[str, TrialLedger] = {}
        self._planned: dict[str, int] = {}  # by family
        self._graded: dict[str, tuple[Round, list[str]]] = {}  # a scope's round, and the scopes it was corrected for

    def open(self, scope: str, family: str, *, planned: int | None = None, loss_horizon: int = 1,
             smallest_effect: float | None = None) -> TrialLedger:
        if scope in self._ledgers:
            raise ValueError(f"scope {scope!r} already has a ledger")
        if planned is not None and (isinstance(planned, bool) or not isinstance(planned, int) or planned < 1):
            raise ValueError("planned must be an integer >= 1")
        if planned is not None and self._planned.get(family, planned) != planned:
            raise ValueError(f"family {family!r} already started with a plan of {self._planned[family]}")
        ledger = TrialLedger(scope, family, loss_horizon, smallest_effect)
        self._planned.setdefault(family, planned or 1)
        self._ledgers[scope] = ledger
        return ledger

    def get(self, scope: str | None) -> TrialLedger | None:
        return self._ledgers.get(scope) if scope is not None else None

    def related(self, scope: str) -> list[str]:
        shapes: dict[str, dict[int, np.ndarray]] = {}

        def shape(s: str) -> dict[int, np.ndarray]:
            return shapes.setdefault(s, self._ledgers[s].shapes())

        def shares_a_trial(a: str, b: str) -> bool:
            x, y = shape(a), shape(b)
            return any(float(np.abs(x[n] @ y[n].T).max()) > SAME_TRIAL for n in x.keys() & y.keys())

        found, queue = {scope}, [scope]
        while queue:
            here = queue.pop()
            new = {s for s, L in self._ledgers.items()
                   if s not in found and (L.family == self._ledgers[here].family or shares_a_trial(here, s))}
            found |= new
            queue += new
        return sorted(found)

    def grade(self, scope: str) -> tuple[Round | None, list[str]]:
        """The round a scope is graded in, and the related scopes. None while a related search is open."""
        if scope in self._graded:
            return self._graded[scope]
        related = self.related(scope)
        if not all(self._ledgers[s].closed for s in related):
            return None, related
        n = sum(self._ledgers[s].n_hypotheses for s in related)
        # The smallest plan of the linked families: a new family could choose its plan knowing the winner.
        planned = min(self._planned[self._ledgers[s].family] for s in related)
        self._graded[scope] = Round.for_tries(n, planned), related
        return self._graded[scope]

    def ledgers(self, scopes: list[str]) -> list[TrialLedger]:
        return [self._ledgers[s] for s in scopes]
