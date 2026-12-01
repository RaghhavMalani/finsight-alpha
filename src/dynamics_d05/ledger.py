"""N_hypotheses ledger: every hypothesis and label the runner computes is registered up front.

Per series (published or local-only) the runner computes exactly:
  forecast            21  every model x parameter configuration (development walk-forward)
  dev_descriptive      2  development MCS and SPA over all configurations
  theory_label         1  theory finalists vs HAR (descriptive)
  stability_label      8  one per family finalist (same folds that selected it)
  calibration_label    9  eight family finalists + the benchmark
  sensitivity          4  holdout MCS and SPA at bootstrap blocks 20 and 120 (not decisive)
  verdict              1  Holm-adjusted SPA + MCS verdict against persistence
and per scope one "general" cross-series rule. Failed fits still count. Recording an
unregistered key, or a key twice, raises. The prospective evaluation keeps its own ledger.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from src.truth.contracts import canonical_hash

from . import spec

STABILITY_ITEMS = tuple(spec.GRIDS)
CALIBRATION_ITEMS = tuple("finalist:" + f for f in spec.GRIDS) + ("benchmark",)
SENSITIVITY_ITEMS = tuple(f"{test}@{b}" for b in spec.SENSITIVITY_BLOCKS if b != spec.BOOTSTRAP_BLOCK
                          for test in ("mcs", "spa"))


def per_series_items() -> dict[str, tuple[str, ...]]:
    return {
        "forecast": tuple(spec.config_id(f, c) for f, c in spec.all_configs()),
        "dev_descriptive": ("mcs_all_configs", "spa_all_configs"),
        "theory_label": ("theory_vs_har",),
        "stability_label": STABILITY_ITEMS,
        "calibration_label": CALIBRATION_ITEMS,
        "sensitivity": SENSITIVITY_ITEMS,
        "verdict": ("spa_mcs_holm",),
    }


class LedgerError(ValueError):
    pass


@dataclass
class HypothesisLedger:
    scopes: dict[str, tuple[str, ...]]
    entries: dict[str, dict[str, Any]] = field(default_factory=dict)
    events: list[dict[str, Any]] = field(default_factory=list)

    @classmethod
    def preregistered(cls, published: Iterable[str] = spec.SERIES,
                      local_only: Iterable[str] = spec.LOCAL_ONLY_SERIES) -> "HypothesisLedger":
        ledger = cls({"published": tuple(published), "local-only": tuple(local_only)})
        for scope, series in ledger.scopes.items():
            for s in series:
                for family, items in per_series_items().items():
                    for item in items:
                        ledger._register(scope, s, family, item)
            if series:
                ledger._register(scope, "*", "general", "cross_series_rule")
        return ledger

    def _register(self, scope, series, family, item):
        self.entries[self.key(scope, series, family, item, check=False)] = {
            "scope": scope, "series": series, "family": family, "item": item, "status": "REGISTERED"}

    @staticmethod
    def key(scope, series, family, item, *, check=True) -> str:
        return "::".join((scope, series, family, item))

    @property
    def n_hypotheses(self) -> int:
        return len(self.entries)

    def scope_of(self, series: str) -> str:
        for scope, members in self.scopes.items():
            if series in members:
                return scope
        raise LedgerError("Series not in the ledger: " + series)

    def record(self, series: str, family: str, item: str, stage: str, status: str, *, scope: str | None = None) -> None:
        scope = scope or self.scope_of(series)
        key = self.key(scope, series, family, item)
        if key not in self.entries:
            raise LedgerError("Unregistered hypothesis: " + key)
        if self.entries[key]["status"] != "REGISTERED":
            raise LedgerError("Hypothesis recorded twice: " + key)
        self.entries[key]["status"] = status
        self.events.append({"key": key, "stage": stage, "status": status})

    def unrecorded(self, scope: str | None = None) -> list[str]:
        return sorted(k for k, e in self.entries.items()
                      if e["status"] == "REGISTERED" and (scope is None or e["scope"] == scope))

    def summary(self) -> dict[str, Any]:
        per_family: dict[str, int] = {}
        for e in self.entries.values():
            name = e["scope"] + ":" + e["family"]
            per_family[name] = per_family.get(name, 0) + 1
        return {
            "n_hypotheses": self.n_hypotheses,
            "scopes": {k: list(v) for k, v in self.scopes.items()},
            "per_series": {k: len(v) for k, v in per_series_items().items()},
            "per_family": per_family,
            "unrecorded": len(self.unrecorded()),
            "rule": "every model x parameter x series combination and every computed label counts, including failed fits",
            "prospective": "not in this ledger: registered separately when the prospective evaluation is scored",
            "entries_sha256": canonical_hash(sorted(self.entries)),
        }

    def save(self, path: Path) -> None:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(json.dumps({"scopes": self.scopes, "entries": self.entries, "events": self.events},
                                         indent=2, sort_keys=True), encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> "HypothesisLedger":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        fresh = cls.preregistered(data["scopes"]["published"], data["scopes"]["local-only"])
        if sorted(fresh.entries) != sorted(data["entries"]):
            raise LedgerError("Saved ledger does not match the preregistered hypotheses")
        return cls({k: tuple(v) for k, v in data["scopes"].items()}, data["entries"], data["events"])
