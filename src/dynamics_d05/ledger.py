"""N_hypotheses ledger: every model x parameter x series combination counts, evaluated or not."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable

from src.truth.contracts import canonical_hash

from . import spec


class LedgerError(ValueError):
    pass


@dataclass
class HypothesisLedger:
    series: tuple[str, ...]
    entries: dict[str, dict[str, Any]] = field(default_factory=dict)
    events: list[dict[str, Any]] = field(default_factory=list)

    @classmethod
    def preregistered(cls, series: Iterable[str] = spec.SERIES) -> "HypothesisLedger":
        ledger = cls(tuple(series))
        for s in ledger.series:
            for family, cfg in spec.all_configs():
                key = s + "::" + spec.config_id(family, cfg)
                ledger.entries[key] = {"series": s, "family": family, "config": cfg, "status": "REGISTERED"}
        return ledger

    @property
    def n_hypotheses(self) -> int:
        return len(self.entries)

    def key(self, series: str, family: str, config: dict[str, Any]) -> str:
        key = series + "::" + spec.config_id(family, config)
        if key not in self.entries:
            raise LedgerError("Unregistered hypothesis: " + key)
        return key

    def record(self, series: str, family: str, config: dict[str, Any], stage: str, status: str) -> None:
        key = self.key(series, family, config)
        self.entries[key]["status"] = status
        self.events.append({"key": key, "stage": stage, "status": status})

    def summary(self) -> dict[str, Any]:
        per_family = {}
        for e in self.entries.values():
            per_family[e["family"]] = per_family.get(e["family"], 0) + 1
        return {
            "n_hypotheses": self.n_hypotheses,
            "series": list(self.series),
            "configs_per_series": len(spec.all_configs()),
            "per_family": per_family,
            "rule": "every model x parameter x series combination counts, including failed fits",
            "entries_sha256": canonical_hash(sorted(self.entries)),
        }
