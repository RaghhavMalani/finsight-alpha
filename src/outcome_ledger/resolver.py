"""Resolve due predictions from named sources.

A source answers with an ``Outcome`` or a ``Pending`` reason; it never guesses. Nothing is looked up
before ``valid_at``. A prediction without an outcome stays pending with its reason: missing is
never a miss, and never zero.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timezone
from hashlib import sha256
from pathlib import Path
from typing import Any

from .store import LedgerError, PredictionStore, _real, parse_instant

ROOT = Path(__file__).resolve().parents[2]
D05_SOURCE = "dynamics-d0.5-prospective"
D05_REPORT = "eval/dynamics_d05_prospective/report.json"
D05_REPORT_SCHEMA = "dynamics-d05-prospective-report/1"
D05_VERDICTS = {"BEATS_PERSISTENCE", "EVIDENCE_AGAINST_PERSISTENCE_UNSEPARATED", "NO_EVIDENCE_BEYOND_PERSISTENCE"}


@dataclass(frozen=True)
class Outcome:
    value: dict[str, Any]
    source: dict[str, Any]  # names the source and the hash of what it read


@dataclass(frozen=True)
class Pending:
    reason: str


Source = Callable[[dict[str, Any], datetime], "Outcome | Pending"]  # (prediction, now)


def _iso(t: datetime) -> str:
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def d05_prospective(path: Path) -> Source:
    """Outcomes of the registered D0.5 prospective evaluation, read from its own later artifact.

    That artifact does not exist yet. It must name the registration it scores, and a series counts
    only when its vintage reaches the registered last session. The registration asks for the first
    such vintage; whether an earlier one existed cannot be told from here, so the one used is recorded.
    An unknown verdict, a loss that is not a number or a date that cannot be read is never a miss.
    """

    def look_up(pred: dict[str, Any], now: datetime) -> Outcome | Pending:
        t = pred["target"]
        if not path.is_file():
            return Pending(f"the prospective evaluation is not published yet ({D05_REPORT}); it waits for: {t['vintage_rule']}")
        raw = path.read_bytes().replace(b"\r\n", b"\n")
        report = json.loads(raw)
        if report.get("schema") != D05_REPORT_SCHEMA:
            return Pending(f"the report's schema is not {D05_REPORT_SCHEMA}")
        if report.get("registration_sha256") != t["registration_sha256"]:
            return Pending("the report does not score this registration")
        series = (report.get("series") or {}).get(t["series"])
        if series is None:
            return Pending(f"{t['series']} is not scored yet")
        vintage = series.get("vintage_last_session")
        try:
            last = date.fromisoformat(vintage)
        except (TypeError, ValueError):
            return Pending(f"the scored vintage has no readable last session ({vintage!r})")
        if last < date.fromisoformat(t["vintage_last_session_min"]):
            return Pending(f"the scored vintage ends before {t['vintage_last_session_min']}")
        if last > now.date():
            return Pending(f"the scored vintage ends in the future ({vintage})")
        if t["quantity"] == "verdict":
            label = series.get("label")
            if label is not None and label not in D05_VERDICTS:
                return Pending(f"the report's verdict {label!r} is not a registered label")
        else:
            losses = series.get("qlike") or {}
            own, base = losses.get(t["config_id"]), losses.get(t["benchmark"])
            label = ("LOWER_LOSS" if own < base else "NOT_LOWER_LOSS") if _real(own) and _real(base) else None
        if label is None:
            return Pending(f"the report holds no usable {t['quantity']} for {t.get('config_id', t['series'])}")
        return Outcome({"label": label}, {"source": D05_SOURCE, "path": D05_REPORT, "sha256": sha256(raw).hexdigest(),
                                          "vintage_last_session": vintage})

    return look_up


def default_sources(root: Path = ROOT) -> dict[str, Source]:
    return {D05_SOURCE: d05_prospective(Path(root) / D05_REPORT)}


def resolve_due(store: PredictionStore, sources: Mapping[str, Source], *, now: datetime) -> dict[str, Any]:
    """Resolve what can be resolved at ``now``; report the state and reason of everything else.

    A failed write (LedgerWriteError) is not a source problem and stops the pass.
    """
    resolved, pending = [], []
    for rec in store.records():
        if rec["resolved"]:
            continue
        pid = rec["prediction_id"]

        def wait(state: str, reason: str) -> None:
            pending.append({"prediction_id": pid, "state": state, "reason": reason})  # noqa: B023 - called at once

        if now < parse_instant(rec["valid_at"]):
            wait("NOT_DUE", f"its target time is {rec['valid_at']}")
            continue
        source = sources.get(rec["target"]["source"])
        if source is None:
            wait("NO_RESOLVER", f"no resolver is registered for {rec['target']['source']}")
            continue
        try:
            found = source(rec, now)
            if isinstance(found, Pending):
                wait("AWAITING_SOURCE", found.reason)
                continue
            store.resolve(pid, resolved_at=_iso(now), outcome=found.value, source=found.source)
            resolved.append(pid)
        except (LedgerError, OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            # One unreadable source must not stop the others; the prediction stays pending.
            wait("SOURCE_ERROR", f"{type(error).__name__}: {error}")
    return {"now": _iso(now), "resolved": resolved, "pending": pending}
