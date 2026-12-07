"""Append-only count of every configuration a search tried, failures included."""

from __future__ import annotations

from dataclasses import dataclass, field
from hashlib import sha256
import json
from typing import Any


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
               p_value: float | None = None) -> str:
        """Append one evaluation. The returned key is the hypothesis id a claim must use as claim_id."""
        key = config if isinstance(config, str) else json.dumps(config, sort_keys=True, default=str)
        entry: dict[str, Any] = {"config": key, "outcome": outcome}
        if p_value is not None:
            if not 0.0 <= float(p_value) <= 1.0:
                raise ValueError("p_value must lie in [0, 1]")
            entry["p_value"] = float(p_value)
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
    def entries(self) -> tuple[dict[str, Any], ...]:
        return tuple(dict(e) for e in self._entries)

    def digest(self) -> str:
        return sha256(json.dumps(self._entries, sort_keys=True).encode()).hexdigest()
