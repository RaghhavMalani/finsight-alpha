"""Append-only, hash-chained store of predictions and their resolutions.

A prediction is written once and never edited. Its resolution is a separate, later event, so the
record of what was claimed (and when) cannot be rewritten after the outcome is known. Every line
names the hash of the line before it; ``verify`` walks the chain, and recomputes every score.

A chain cannot show that its newest lines were cut off, and it trusts the clock of the caller that
writes to it: times may only move forward, so a late entry cannot be slipped in behind an existing
one, but a wrong clock is not detected. Anything that must prove completeness or time pins ``head``
elsewhere (the committed seed does).
"""

from __future__ import annotations

import copy
import json
import math
import os
import threading
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from typing import Any, Iterator, Literal

from .scoring import score

GENESIS = "0" * 64
# Head of the committed seed, eval/outcome_ledger/seed.jsonl. Only its predictions may join a ledger late.
SEED_HEAD = "1dd914bac5a4710f56127bfe2a10567c8ce26e5b1964c4edfd7bf81a8252eb24"
FORECAST_KINDS = {"probability", "quantiles", "interval", "label"}


class LedgerError(ValueError):
    pass


class LedgerWriteError(RuntimeError):
    """A write did not complete, so memory and file may differ. Open the ledger again."""


def _canon(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()


def parse_instant(value: str) -> datetime:
    t = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if t.tzinfo is None:
        raise LedgerError(f"instant {value!r} has no timezone")
    return t.astimezone(timezone.utc)


def _real(x: Any) -> bool:
    try:
        return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)
    except OverflowError:  # an integer too large for a float
        return False


def _dump(line: dict[str, Any]) -> str:
    return json.dumps(line, sort_keys=True, ensure_ascii=False, allow_nan=False)


def _check_forecast(f: dict[str, Any]) -> None:
    kind = f.get("kind")
    if kind not in FORECAST_KINDS:
        raise LedgerError(f"forecast kind must be one of {sorted(FORECAST_KINDS)}")
    if kind == "probability":
        p = f.get("p")
        if not _real(p) or not 0.0 <= p <= 1.0:
            raise LedgerError("a probability forecast needs p in [0, 1]")
    elif kind == "quantiles":
        lv, vs = f.get("levels"), f.get("values")
        if (not lv or not vs or len(lv) != len(vs) or not all(_real(x) for x in [*lv, *vs])
                or any(not 0 < q < 1 for q in lv) or list(lv) != sorted(set(lv))):
            raise LedgerError("quantile levels must be increasing in (0, 1) and match finite values")
        if list(vs) != sorted(vs):
            raise LedgerError("quantile values must be non-decreasing")
    elif kind == "interval":
        lo, hi, nominal = f.get("lower"), f.get("upper"), f.get("nominal")
        if not all(_real(x) for x in (lo, hi, nominal)) or lo > hi or not 0 < nominal < 1:
            raise LedgerError("an interval needs lower <= upper and a nominal coverage in (0, 1)")
    elif kind == "label":
        if not isinstance(f.get("expected"), str) or not f["expected"].strip():
            raise LedgerError("a label forecast needs its expected label")
        p = f.get("probability")
        if p is not None and (not _real(p) or not 0.0 <= p <= 1.0):
            raise LedgerError("a label probability must lie in [0, 1] or be null (none declared)")


def _check_outcome(kind: str, outcome: dict[str, Any]) -> None:
    ok = (isinstance(outcome.get("occurred"), bool) if kind == "probability"
          else isinstance(outcome.get("label"), str) and bool(outcome["label"].strip()) if kind == "label"
          else _real(outcome.get("value")))
    if not ok:
        need = {"probability": "occurred (true or false)", "label": "label (text)"}.get(kind, "value (a finite number)")
        raise LedgerError(f"a {kind} forecast resolves with {need}")


def _same_scores(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """Equal up to the last bits of a logarithm, which differ between platforms."""
    return set(a) == set(b) and all(
        math.isclose(a[k], b[k], rel_tol=1e-12, abs_tol=1e-15) if _real(a[k]) and _real(b[k]) else a[k] == b[k]
        for k in a)


@dataclass(frozen=True)
class Prediction:
    claim: str
    issued_at: str
    valid_at: str
    forecast: dict[str, Any]
    target: dict[str, Any]  # what realised value resolves it: {"source": ..., ...}
    world_hash: str | None = None
    evidence_refs: tuple[dict[str, Any], ...] = ()
    model: str = "unknown"
    agent_architecture: str = "none"
    tool: str | None = None
    source: str | None = None
    run_id: str | None = None
    labels: tuple[str, ...] = ()  # e.g. SYNTHETIC, EXPLORATORY
    note: str = ""

    def __post_init__(self) -> None:
        if not self.claim.strip():
            raise LedgerError("a prediction needs a claim")
        if parse_instant(self.valid_at) < parse_instant(self.issued_at):
            raise LedgerError("valid_at precedes issued_at")
        _check_forecast(self.forecast)
        if not self.target.get("source"):
            raise LedgerError("a prediction names the source that resolves it")

    @classmethod
    def from_body(cls, body: dict[str, Any]) -> "Prediction":
        return cls(**{**body, "evidence_refs": tuple(body["evidence_refs"]), "labels": tuple(body["labels"])})

    def body(self) -> dict[str, Any]:
        out = asdict(self)
        out["evidence_refs"] = list(self.evidence_refs)
        out["labels"] = list(self.labels)
        return json.loads(json.dumps(out, allow_nan=False))  # exactly what a ledger file would give back

    @property
    def prediction_id(self) -> str:
        return sha256(_canon(self.body())).hexdigest()


def _check_recorded(prediction: Prediction, recorded_at: str) -> None:
    at = parse_instant(recorded_at)
    if at < parse_instant(prediction.issued_at):
        raise LedgerError("a prediction cannot be recorded before it was issued")
    if at >= parse_instant(prediction.valid_at):
        raise LedgerError("a prediction must be recorded before its target time")


def _check_import(prediction: Prediction, now: str, imported: dict[str, Any]) -> None:
    _check_recorded(prediction, imported["recorded_at"])
    if parse_instant(now) < parse_instant(imported["recorded_at"]):
        raise LedgerError("a prediction cannot be imported before it was recorded")
    if parse_instant(now) >= parse_instant(prediction.valid_at) and imported["head"] != SEED_HEAD:
        raise LedgerError("after its target time, a prediction is imported only from the pinned seed")


def _written_at(line: dict[str, Any]) -> datetime:
    return parse_instant(line["recorded_at"] if line["type"] == "prediction" else line["resolved_at"])


@dataclass
class PredictionStore:
    """One writer per file, which the caller must ensure (the live spine locks its root).

    As a safety net, a store whose file changed size underneath it refuses to write. Reads return copies, so a caller cannot edit the record in memory.
    """

    path: Path
    _lines: list[dict[str, Any]] = field(default_factory=list, init=False)
    _preds: dict[str, dict[str, Any]] = field(default_factory=dict, init=False)
    _res: dict[str, dict[str, Any]] = field(default_factory=dict, init=False)
    _size: int = field(default=0, init=False)  # bytes of the file as this store knows it
    _failed: bool = field(default=False, init=False)
    _lock: threading.RLock = field(default_factory=threading.RLock, init=False, repr=False)

    def __post_init__(self) -> None:
        self.path = Path(self.path)
        if not self.path.exists():
            return
        data = self.path.read_bytes()
        self._size = len(data)
        try:
            raws = data.decode("utf-8").replace("\r\n", "\n").split("\n")
            self._lines = [json.loads(raw) for raw in raws[:-1]]
            if raws[-1]:
                raise ValueError("the last line was not finished")
        except ValueError as error:
            raise LedgerError(f"ledger has an unreadable line: {error}") from error
        if any(_dump(line) != raw for line, raw in zip(self._lines, raws)):
            raise LedgerError("ledger has a line this code did not write (its bytes differ from its content)")
        problems = self.verify()
        if problems:
            raise LedgerError("ledger chain is broken: " + "; ".join(problems[:3]))
        for line in self._lines:
            self._index(line)

    def _index(self, line: dict[str, Any]) -> None:
        if line["type"] == "prediction":
            self._preds[line["prediction_id"]] = line["prediction"]
        else:
            self._res[line["prediction_id"]] = line

    # -- writing ------------------------------------------------------------------------------
    def _append(self, event: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            if self._failed:
                raise LedgerWriteError("an earlier write failed; open the ledger again")
            if self._lines and _written_at(event) < _written_at(self._lines[-1]):
                raise LedgerError("an event cannot be written behind a later one")
            if (self.path.stat().st_size if self.path.exists() else 0) != self._size:
                raise LedgerError("the ledger file was changed by someone else; open it again")
            line = {"seq": len(self._lines), "prev": self.head, **event}
            line = json.loads(_dump(line))  # hash and hold exactly what the file will give back
            line["hash"] = sha256(_canon(line)).hexdigest()
            raw = _dump(line)
            data = (raw + "\n").encode("utf-8")
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with self.path.open("ab") as fh:
                    fh.write(data)
                    fh.flush()
                    os.fsync(fh.fileno())
            except OSError as error:
                self._failed = True  # the line may or may not be on disk
                raise LedgerWriteError(f"the ledger write failed: {error}") from error
            self._size += len(data)
            self._lines.append(line)
            self._index(line)
            return copy.deepcopy(line)

    def add(self, prediction: Prediction, *, recorded_at: str) -> str:
        """Record a prediction once. Re-adding the same prediction is a no-op, never a second entry.

        It must be recorded before its target time: a "prediction" written down afterwards is a
        backtest and is refused.
        """
        pid = prediction.prediction_id
        if pid not in self._preds:
            _check_recorded(prediction, recorded_at)
            self._append({"type": "prediction", "prediction_id": pid, "recorded_at": recorded_at,
                          "prediction": prediction.body()})
        return pid

    def import_from(self, other: "PredictionStore", *, now: str) -> int:
        """Copy the predictions of another verified ledger that this one lacks.

        Each is entered at ``now`` and names the line it came from and when that line was recorded,
        so an imported prediction never looks as if it had been written here at the time. After its
        target time, a prediction is taken only from the pinned seed: any other ledger could have
        been written yesterday.
        """
        n = 0
        for line in other.events("prediction"):
            if line["prediction_id"] in self._preds:
                continue
            first = line.get("imported", {}).get("recorded_at", line["recorded_at"])
            imported = {"recorded_at": first, "hash": line["hash"], "head": other.head}
            _check_import(Prediction.from_body(line["prediction"]), now, imported)
            self._append({"type": "prediction", "prediction_id": line["prediction_id"], "recorded_at": now,
                          "imported": imported, "prediction": line["prediction"]})
            n += 1
        return n

    def resolve(self, prediction_id: str, *, resolved_at: str, outcome: dict[str, Any],
                source: dict[str, Any]) -> dict[str, Any]:
        """Write the outcome once. The scores are computed here, never supplied."""
        pred = self._preds.get(prediction_id)
        if pred is None:
            raise LedgerError(f"unknown prediction {prediction_id[:12]}")
        if prediction_id in self._res:
            raise LedgerError(f"prediction {prediction_id[:12]} is already resolved")
        if parse_instant(resolved_at) < parse_instant(pred["valid_at"]):
            raise LedgerError("a prediction cannot be resolved before valid_at")
        if not source.get("source"):
            raise LedgerError("a resolution names the source of its outcome")
        _check_outcome(pred["forecast"]["kind"], outcome)
        return self._append({"type": "resolution", "prediction_id": prediction_id, "resolved_at": resolved_at,
                             "outcome": outcome, "scores": score(pred["forecast"], outcome), "source": source})

    # -- reading ------------------------------------------------------------------------------
    def events(self, kind: Literal["prediction", "resolution"] | None = None) -> Iterator[dict[str, Any]]:
        for line in tuple(self._lines):
            if kind is None or line["type"] == kind:
                yield copy.deepcopy(line)

    def predictions(self) -> dict[str, dict[str, Any]]:
        with self._lock:
            return copy.deepcopy(self._preds)

    def resolutions(self) -> dict[str, dict[str, Any]]:
        with self._lock:
            return copy.deepcopy(self._res)

    def records(self) -> list[dict[str, Any]]:
        """One row per prediction: when it was recorded, where it was imported from, and its resolution or None."""
        with self._lock:
            lines, res = list(self.events("prediction")), self.resolutions()
        return [{"prediction_id": (pid := x["prediction_id"]), **x["prediction"], "recorded_at": x["recorded_at"],
                 "imported": x.get("imported"), "resolved": pid in res, "resolution": res.get(pid)} for x in lines]

    def verify(self) -> list[str]:
        out: list[str] = []
        prev, seen, resolved = GENESIS, {}, set()
        for i, line in enumerate(self._lines):
            try:
                body = {k: v for k, v in line.items() if k != "hash"}
                if line.get("seq") != i:
                    out.append(f"line {i}: seq {line.get('seq')}")
                if line.get("prev") != prev:
                    out.append(f"line {i}: prev does not name the line before")
                if sha256(_canon(body)).hexdigest() != line.get("hash"):
                    out.append(f"line {i}: hash does not match its content")
                if i and _written_at(line) < _written_at(self._lines[i - 1]):
                    out.append(f"line {i}: written behind a later event")
                pid = line["prediction_id"]
                if line["type"] == "prediction":
                    pred = Prediction.from_body(line["prediction"])
                    if pred.prediction_id != pid:
                        out.append(f"line {i}: prediction id does not match its body")
                    if pid in seen:
                        out.append(f"line {i}: prediction recorded twice")
                    if "imported" in line:
                        _check_import(pred, line["recorded_at"], line["imported"])
                    else:
                        _check_recorded(pred, line["recorded_at"])
                    seen[pid] = pred
                elif line["type"] == "resolution":
                    if pid not in seen:
                        out.append(f"line {i}: resolves a prediction recorded later or never")
                    else:
                        if parse_instant(line["resolved_at"]) < parse_instant(seen[pid].valid_at):
                            out.append(f"line {i}: resolved before valid_at")
                        _check_outcome(seen[pid].forecast["kind"], line["outcome"])
                        if not _same_scores(line["scores"], score(seen[pid].forecast, line["outcome"])):
                            out.append(f"line {i}: scores do not follow from the forecast and the outcome")
                    if pid in resolved:
                        out.append(f"line {i}: second resolution")
                    resolved.add(pid)
                else:
                    out.append(f"line {i}: unknown event type {line['type']!r}")
                prev = line.get("hash")
            except (KeyError, TypeError, AttributeError, ValueError) as error:
                out.append(f"line {i}: malformed ({type(error).__name__}: {error})")
                prev = line.get("hash") if isinstance(line, dict) else None
        return out

    @property
    def head(self) -> str:
        return self._lines[-1]["hash"] if self._lines else GENESIS
