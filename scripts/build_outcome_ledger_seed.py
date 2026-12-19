"""Build the U9 seed ledger and the Learn view from frozen D0.5 evidence.

    python scripts/build_outcome_ledger_seed.py           # write eval/outcome_ledger/{seed.jsonl,learn-view.json}
    python scripts/build_outcome_ledger_seed.py --check   # rebuild and compare bytes

The seed carries each published D0.5 holdout result forward to the registered prospective window:
the series verdict, and whether each finalist has a lower mean QLIKE than the benchmark. The
registration declared models, metrics and dates but no probability, so none is written: these are
label forecasts, scored hit or miss, with no Brier score. They were written down on ISSUED_AT, not
at the registration. The Learn view also holds a SYNTHETIC ledger that shows what resolved
predictions look like; it is seeded random data about no market.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from hashlib import sha256
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.outcome_ledger import Prediction, PredictionStore, default_sources, parse_instant, reliability, resolve_due  # noqa: E402
from src.outcome_ledger.resolver import D05_SOURCE  # noqa: E402

OUT = ROOT / "eval/outcome_ledger"
D05 = ROOT / "eval/dynamics_d05"
ISSUED_AT = "2026-12-18T18:27:59Z"
VALID_AT = "2028-01-01T00:00:00Z"  # the registered targets are complete after 2027-12-31
DIMENSIONS = ("model", "agent_architecture", "tool", "source")
DEMO_SEED = 909


def _lf(path: Path) -> bytes:
    return path.read_bytes().replace(b"\r\n", b"\n")


def _ref(path: Path, pointer: str) -> dict[str, str]:
    return {"path": path.relative_to(ROOT).as_posix(), "sha256": sha256(_lf(path)).hexdigest(), "pointer": pointer}


def d05_predictions() -> list[Prediction]:
    reg_path, rep_path = D05 / "prospective-registration.json", D05 / "holdout-report.json"
    reg = json.loads(_lf(reg_path))
    verdicts = json.loads(_lf(rep_path))["final"]["verdicts"]
    if reg["status"] != "REGISTERED_NOT_SCORED":
        raise SystemExit("the D0.5 registration is already scored; nothing can be seeded from it")
    out = []
    for sid, s in sorted(reg["series"].items()):
        hold_path = D05 / f"holdout-{sid}.json"
        results = json.loads(_lf(hold_path))["results"]
        base = {"source": D05_SOURCE, "registration_sha256": reg["registration_sha256"], "series": sid,
                "vintage_rule": s["vintage_rule"], "vintage_last_session_min": reg["scoring"]["targets_complete_after"]}
        common = {"issued_at": ISSUED_AT, "valid_at": VALID_AT, "tool": "dynamics-d0.5",
                  "source": "Kenneth R. French data library" if sid == "us_market" else "IIMA data library",
                  "labels": ("EXPLORATORY",)}
        window = "the registered prospective window (origins to 2027-11-30)"
        out.append(Prediction(
            claim=f"{s['label']}: the published D0.5 holdout verdict holds again over {window}",
            forecast={"kind": "label", "expected": verdicts[sid]["label"], "probability": None},
            target={**base, "quantity": "verdict"}, model="finalist panel",
            evidence_refs=(_ref(reg_path, f"/series/{sid}"), _ref(rep_path, f"/final/verdicts/{sid}/label")),
            note="Carries the exploratory holdout verdict forward. The registration declared no probability.", **common))
        bench = s["benchmark"]
        for family, config in sorted(s["finalists"].items()):
            if config == bench:
                continue
            lower = results[config]["qlike"] < results[bench]["qlike"]
            out.append(Prediction(
                claim=f"{s['label']}: {config} has a {'lower' if lower else 'no lower'} mean QLIKE than {bench} over {window}",
                forecast={"kind": "label", "expected": "LOWER_LOSS" if lower else "NOT_LOWER_LOSS", "probability": None},
                target={**base, "quantity": "qlike_vs_benchmark", "config_id": config, "benchmark": bench}, model=family,
                evidence_refs=(_ref(reg_path, f"/series/{sid}/models"), _ref(hold_path, "/results")),
                note="Carries the sign of the holdout loss difference forward; it is not a significance claim.", **common))
    return out


def build_seed(path: Path) -> PredictionStore:
    store = PredictionStore(path)
    for p in d05_predictions():
        store.add(p, recorded_at=ISSUED_AT)
    return store


def build_demo(path: Path) -> PredictionStore:
    """Seeded SYNTHETIC forecasters: one calibrated, one overconfident, one with too-narrow
    intervals, and one that names outcomes without a probability, as the D0.5 seed does."""
    rng = np.random.default_rng(DEMO_SEED)
    store = PredictionStore(path)
    issued, valid = "2025-01-01T00:00:00Z", "2025-02-01T00:00:00Z"
    common = {"issued_at": issued, "valid_at": valid, "target": {"source": "synthetic"}, "labels": ("SYNTHETIC",),
              "source": "seeded generator"}

    outcomes: list[tuple[str, dict]] = []

    def put(i: int, forecast: dict, outcome: dict, **who: str) -> None:
        pid = store.add(Prediction(claim=f"synthetic event {i} ({who['model']})", forecast=forecast, **who, **common),
                        recorded_at=issued)
        if i % 10:  # one in ten stays pending
            outcomes.append((pid, outcome))

    for i in range(400):
        truth = float(rng.beta(1.6, 1.6))
        y = bool(rng.random() < truth)
        over = truth**2.5 / (truth**2.5 + (1 - truth) ** 2.5)
        put(i, {"kind": "probability", "p": round(truth, 4)}, {"occurred": y}, model="synthetic-calibrated",
            agent_architecture="single", tool="tool-a")
        put(i, {"kind": "probability", "p": round(over, 4)}, {"occurred": y}, model="synthetic-overconfident",
            agent_architecture="debate", tool="tool-b")
    for i in range(150):
        mu, x = float(rng.normal()), float(rng.normal())
        put(i, {"kind": "interval", "lower": round(mu - 0.9, 4), "upper": round(mu + 0.9, 4), "nominal": 0.8},
            {"value": round(mu + x, 4)}, model="synthetic-narrow-interval", agent_architecture="single", tool="tool-c")
    for i in range(150):
        put(i, {"kind": "label", "expected": "UP", "probability": None}, {"label": "UP" if rng.random() < 0.6 else "DOWN"},
            model="synthetic-label-only", agent_architecture="single", tool="tool-d")
    for pid, outcome in outcomes:  # every prediction is written before the first outcome
        store.resolve(pid, resolved_at=valid, outcome=outcome, source={"source": "synthetic"})
    return store


def _round(x):
    if isinstance(x, float):
        return round(x, 10)
    if isinstance(x, dict):
        return {k: _round(v) for k, v in x.items()}
    return [_round(v) for v in x] if isinstance(x, (list, tuple)) else x


def _tables(store: PredictionStore) -> dict:
    recs = store.records()
    return {"predictions": len(recs), "resolved": sum(r["resolved"] for r in recs),
            "pending": sum(not r["resolved"] for r in recs),
            "by": {d: [{"component": k, **v} for k, v in reliability(recs, by=d).items()] for d in DIMENSIONS}}


def build() -> dict[Path, bytes]:
    with tempfile.TemporaryDirectory() as tmp:
        seed = build_seed(Path(tmp) / "seed.jsonl")
        seed_bytes = (Path(tmp) / "seed.jsonl").read_bytes()
        demo = build_demo(Path(tmp) / "demo.jsonl")
        waits = {p["prediction_id"]: p for p in
                 resolve_due(seed, default_sources(ROOT), now=parse_instant(ISSUED_AT))["pending"]}
        view = {
            "schema": "outcome-ledger-view/1",
            "generator": "scripts/build_outcome_ledger_seed.py",
            "note": ("Predictions are written before the fact and scored once their outcome is published. "
                     "Nothing in the seed has an outcome yet, so it has no score."),
            "seed": {"label": "EXPLORATORY", "source": "eval/outcome_ledger/seed.jsonl",
                     "sha256": sha256(seed_bytes).hexdigest(), "head": seed.head, "issued_at": ISSUED_AT,
                     **_tables(seed),
                     "records": [{k: r[k] for k in ("prediction_id", "claim", "issued_at", "valid_at", "forecast", "target",
                                                    "model", "tool", "source", "labels", "note", "resolved", "world_hash",
                                                    "evidence_refs")}
                                 | {"state": waits[r["prediction_id"]]["state"]} for r in seed.records()]},
            "synthetic_demo": {"label": "SYNTHETIC", "seed": DEMO_SEED,
                               "note": "Seeded random forecasts and outcomes. They describe no market and no real model.",
                               **_tables(demo)},
        }
    text = json.dumps(_round(view), indent=1, sort_keys=True, allow_nan=False) + "\n"
    return {OUT / "seed.jsonl": seed_bytes, OUT / "learn-view.json": text.encode()}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    files = build()
    if args.check:
        bad = [p for p, b in files.items() if not p.is_file() or p.read_bytes() != b]
        for p in bad:
            print(f"differs: {p.relative_to(ROOT)}")
        print("outcome ledger " + ("DIFFERS" if bad else "rebuilds byte-identically"))
        return 1 if bad else 0
    for p, b in files.items():
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b)
        print(f"wrote {p.relative_to(ROOT)} ({len(b)} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
