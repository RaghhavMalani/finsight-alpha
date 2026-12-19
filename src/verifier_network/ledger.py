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


def _array(data: Any, what: str) -> np.ndarray:
    a = np.array(data, dtype=np.float64)
    if a.ndim != 1 or a.size < 1:
        raise ValueError(f"{what} must be a non-empty one-dimensional array")
    if not np.isfinite(a).all():
        raise ValueError(f"{what} contain a missing or infinite value; drop the origin for every model or record a failed fit")
    a.setflags(write=False)
    return a


def fingerprint(a: np.ndarray, kind: str) -> str:
    """sha256 of the data's shape over time, so a rescaled or shifted copy of a trial still matches."""
    sd = float(a.std())
    z = np.round((a - a.mean()) / sd, 4) + 0.0 if sd > 1e-12 * max(1.0, float(np.abs(a).max())) else np.zeros_like(a)
    return sha256(f"{kind}:{a.shape}".encode() + z.tobytes()).hexdigest()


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

    def fingerprints(self) -> set[str]:
        return {fingerprint(t[k], k) for t in self._trials.values() for k in TRIAL_DATA if k in t}

    def digest(self) -> str:
        def plain(v: Any) -> Any:
            return sha256(v.tobytes()).hexdigest() if isinstance(v, np.ndarray) else v

        body = {"scope": self.scope, "family": self.family, "loss_horizon": self.loss_horizon, "smallest_effect": self.smallest_effect,
                "trials": {k: {n: plain(v) for n, v in t.items()} for k, t in self._trials.items()},
                "baselines": {k: plain(v) for k, v in self._baselines.items()}}
        return sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()


class LedgerRegistry:
    """The harness's ledgers, one per search scope; a scope is opened once.

    A claim is corrected over every scope reachable from its own through a shared family or a
    shared trial, however many steps away. So a search cannot shrink N by spreading over many
    one-entry scopes, or by re-running its winner alone under another name.
    """

    def __init__(self) -> None:
        self._ledgers: dict[str, TrialLedger] = {}

    def open(self, scope: str, family: str, *, loss_horizon: int = 1, smallest_effect: float | None = None) -> TrialLedger:
        if scope in self._ledgers:
            raise ValueError(f"scope {scope!r} already has a ledger")
        ledger = TrialLedger(scope, family, loss_horizon, smallest_effect)
        self._ledgers[scope] = ledger
        return ledger

    def get(self, scope: str | None) -> TrialLedger | None:
        return self._ledgers.get(scope) if scope is not None else None

    def related(self, scope: str) -> list[str]:
        prints = {s: L.fingerprints() for s, L in self._ledgers.items()}
        found, families, seen = {scope}, {self._ledgers[scope].family}, set(prints[scope])
        while True:
            new = {s for s, L in self._ledgers.items() if s not in found and (L.family in families or prints[s] & seen)}
            if not new:
                return sorted(found)
            found |= new
            families |= {self._ledgers[s].family for s in new}
            seen = seen.union(*(prints[s] for s in new))

    def ledgers(self, scopes: list[str]) -> list[TrialLedger]:
        return [self._ledgers[s] for s in scopes]
