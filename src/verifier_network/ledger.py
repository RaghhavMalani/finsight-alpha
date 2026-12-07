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
    _entries: list[dict[str, Any]] = field(default_factory=list)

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
    def entries(self) -> tuple[dict[str, Any], ...]:
        return tuple(dict(e) for e in self._entries)

    def digest(self) -> str:
        return sha256(json.dumps(self._entries, sort_keys=True).encode()).hexdigest()
