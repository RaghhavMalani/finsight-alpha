"""Append-only count of every configuration a search tried, failures included."""

from __future__ import annotations

from dataclasses import dataclass, field
from hashlib import sha256
import json
from typing import Any

import numpy as np


def fingerprint(data: Any) -> str:
    """sha256 of a trial's data (returns or per-origin losses) as float64 bytes, with its length."""
    a = np.ascontiguousarray(np.asarray(data, dtype=np.float64))
    return sha256(str(a.shape).encode() + a.tobytes()).hexdigest()


@dataclass
class TrialLedger:
    """Every equation, parameter set or strategy a search evaluates is one hypothesis.

    ``record`` is the only way in; entries are never removed. ``n_hypotheses`` counts distinct
    configurations, so re-running one does not inflate the count and dropping a failed fit
    cannot deflate it.
    """

    scope: str
    family: str | None = None  # who ran the search (a producer or program): N is corrected across a family
    loss_horizon: int = 1  # forecast overlap the harness evaluated losses at (HAC lags, SPA block)
    _entries: list[dict[str, Any]] = field(default_factory=list)
    _baselines: dict[str, dict[str, Any]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if isinstance(self.loss_horizon, bool) or not isinstance(self.loss_horizon, int) or self.loss_horizon < 1:
            raise ValueError("loss_horizon must be an integer >= 1")

    def record_baseline(self, name: str, losses: Any) -> str:
        """Fingerprint a naive baseline's per-origin losses. Baselines are not hypotheses: they do
        not count towards N. A name is written once; re-recording it with other data is refused."""
        fp = fingerprint(losses)
        old = self._baselines.get(name)
        if old is not None and old["fingerprint"] != fp:
            raise ValueError(f"baseline {name!r} is already recorded with other data")
        self._baselines.setdefault(name, {"fingerprint": fp, "n_obs": int(np.asarray(losses).shape[0])})
        return fp

    @property
    def baselines(self) -> dict[str, str]:
        """Baseline name to the fingerprint of its losses, as the harness recorded them."""
        return {k: v["fingerprint"] for k, v in self._baselines.items()}

    def record(self, config: dict[str, Any] | str, outcome: str = "evaluated", *,
               p_value: float | None = None, sharpe: float | None = None, data: Any = None) -> str:
        """Append one evaluation. The returned key is the hypothesis id a claim must use as claim_id.

        The search harness writes the ledger as it evaluates each configuration, not the producer
        after the fact: the verifiers believe what is recorded here (see docs/u7-verifier-network.md).
        """
        key = config if isinstance(config, str) else json.dumps(config, sort_keys=True, default=str)
        entry: dict[str, Any] = {"config": key, "outcome": outcome}
        if p_value is not None:
            if not 0.0 <= float(p_value) <= 1.0:
                raise ValueError("p_value must lie in [0, 1]")
            entry["p_value"] = float(p_value)
        if sharpe is not None:
            entry["sharpe"] = float(sharpe)
        if data is not None:  # the trial's returns or losses, fingerprinted so they cannot be swapped later
            entry["fingerprint"] = fingerprint(data)
            entry["n_obs"] = int(np.asarray(data).shape[0])
        self._entries.append(entry)
        return key

    @property
    def n_hypotheses(self) -> int:
        return len({e["config"] for e in self._entries})

    @property
    def p_values(self) -> dict[str, float]:
        """The family of recorded p-values, one per hypothesis. A re-run keeps its *largest* p,
        so re-fitting until a smaller p appears cannot help."""
        out: dict[str, float] = {}
        for e in self._entries:
            if "p_value" in e:
                out[e["config"]] = max(out.get(e["config"], 0.0), e["p_value"])
        return out

    @property
    def sharpes(self) -> dict[str, float]:
        """Per-period Sharpe per hypothesis. A re-run keeps its *smallest* Sharpe (the conservative one)."""
        out: dict[str, float] = {}
        for e in self._entries:
            if "sharpe" in e:
                out[e["config"]] = min(out.get(e["config"], float("inf")), e["sharpe"])
        return out

    @property
    def evaluated(self) -> set[str]:
        """Hypotheses with at least one completed evaluation (a failed fit has no statistics)."""
        return {e["config"] for e in self._entries if e["outcome"] == "evaluated"}

    @property
    def fingerprints(self) -> dict[str, str]:
        """The first recorded data fingerprint per hypothesis."""
        out: dict[str, str] = {}
        for e in self._entries:
            if "fingerprint" in e:
                out.setdefault(e["config"], e["fingerprint"])
        return out

    @property
    def fingerprint_sets(self) -> dict[str, set[str]]:
        """Every data fingerprint recorded per hypothesis: its returns, losses, series or residuals,
        and any re-run. A claim's data must be one of them."""
        out: dict[str, set[str]] = {}
        for e in self._entries:
            if "fingerprint" in e:
                out.setdefault(e["config"], set()).add(e["fingerprint"])
        return out

    @property
    def n_obs(self) -> dict[str, int]:
        """The largest sample the harness recorded per hypothesis."""
        out: dict[str, int] = {}
        for e in self._entries:
            if "n_obs" in e:
                out[e["config"]] = max(out.get(e["config"], 0), e["n_obs"])
        return out

    @property
    def entries(self) -> tuple[dict[str, Any], ...]:
        return tuple(dict(e) for e in self._entries)

    def digest(self) -> str:
        return sha256(json.dumps({"scope": self.scope, "family": self.family, "loss_horizon": self.loss_horizon,
                                  "entries": self._entries, "baselines": self._baselines},
                                 sort_keys=True).encode()).hexdigest()


class LedgerRegistry:
    """The harness's ledgers, one per search scope. The network looks a claim's ledger up here by
    its scope; a ledger a claim carries itself is never trusted.

    A scope is registered once, so a search cannot be re-opened as a fresh, smaller ledger under
    the same name, and every ledger names its ``family`` (who ran the search). The network corrects
    a claim over ``related``: every scope of the same family, plus every scope that fingerprinted
    the same data. Spreading a search over many one-entry scopes, or re-running a mined winner
    alone in a fresh scope, therefore does not shrink N.
    """

    def __init__(self) -> None:
        self._ledgers: dict[str, TrialLedger] = {}

    def register(self, ledger: TrialLedger) -> TrialLedger:
        if not ledger.family:
            raise ValueError("a registered ledger must name its family (who ran the search)")
        if ledger.scope in self._ledgers:
            raise ValueError(f"scope {ledger.scope!r} already has a ledger")
        self._ledgers[ledger.scope] = ledger
        return ledger

    def open(self, scope: str, family: str, *, loss_horizon: int = 1) -> TrialLedger:
        return self.register(TrialLedger(scope, family=family, loss_horizon=loss_horizon))

    def get(self, scope: str | None) -> TrialLedger | None:
        return self._ledgers.get(scope) if scope is not None else None

    def scopes_holding(self, fp: str) -> list[str]:
        return sorted(s for s, L in self._ledgers.items()
                      if any(fp in fps for fps in L.fingerprint_sets.values()))

    def related(self, scope: str, fingerprints: set[str]) -> list[str]:
        """The scopes a claim from ``scope`` is corrected over: its family, and any scope that saw its data."""
        L = self._ledgers[scope]
        out = {s for s, other in self._ledgers.items() if other.family == L.family}
        for fp in fingerprints:
            out.update(self.scopes_holding(fp))
        return sorted(out)

    def n_hypotheses(self, scopes: list[str]) -> int:
        return sum(self._ledgers[s].n_hypotheses for s in scopes)
