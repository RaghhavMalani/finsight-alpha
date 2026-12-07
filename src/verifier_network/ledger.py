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

    def record(self, config: dict[str, Any] | str, outcome: str = "evaluated") -> str:
        key = config if isinstance(config, str) else json.dumps(config, sort_keys=True, default=str)
        self._entries.append({"config": key, "outcome": outcome})
        return key

    @property
    def n_hypotheses(self) -> int:
        return len({e["config"] for e in self._entries})

    @property
    def entries(self) -> tuple[dict[str, Any], ...]:
        return tuple(dict(e) for e in self._entries)

    def digest(self) -> str:
        return sha256(json.dumps(self._entries, sort_keys=True).encode()).hexdigest()
