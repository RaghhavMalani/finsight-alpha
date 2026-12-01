"""Tournament runner: development walk-forward, selection, one-time holdout, decisions.

Real-data runs require the preregistration seal on origin/main; the holdout additionally
requires ``open_holdout=True`` and the recorded preregistration hash (HoldoutGuard).
``dry_run`` exercises the identical path on SYNTHETIC data with a temporary seal.
"""

from __future__ import annotations

import json
import math
import time
from pathlib import Path
from typing import Any, Iterable

import numpy as np
import pandas as pd

from src.truth.contracts import canonical_hash

from . import spec
from .contenders import build
from .ledger import HypothesisLedger
from .metrics import (coverage, fold_stability, interval_from_residuals, model_confidence_set, qlike,
                      rmse_vol, spa_vs_benchmark)
from .preregistration import HoldoutGuard, require_on_main
from .splits import Fold, Plan, label_overlap, make_plan
from .target import forward_variance

THEORY = ("heston", "hawkes", "ou", "sindy")
CLAIM_FLAGS = {"etf_level_claim": False, "predictive_validity": False, "economic_utility": False,
               "causal_identification": False}


def run_fold(r: np.ndarray, fold: Fold, family: str, config: dict[str, Any]) -> dict[str, Any]:
    if label_overlap(fold.train, fold.test):
        raise AssertionError("purge violated: train label overlaps test label")
    start = time.process_time()
    r_fit = r[: fold.max_label_index + 1]
    y_train = forward_variance(r_fit)[fold.train]
    # Interval residuals come from a purged inner fit scored on the last CALIBRATION_ORIGINS
    # training origins, so flexible models do not get in-sample (optimistic) intervals.
    cal = fold.train[-spec.CALIBRATION_ORIGINS:]
    inner = fold.train[fold.train <= cal[0] - spec.PURGE - spec.EMBARGO - 1]
    r_inner = r[: int(inner.max()) + spec.HORIZON + 1]
    try:
        probe = build(family, config).fit(r_inner, inner, forward_variance(r_inner)[inner])
        cal_resid = np.log(y_train[-len(cal):]) - np.log(probe.predict(r_fit[: int(cal.max()) + 1], cal))
        model = build(family, config).fit(r_fit, fold.train, y_train)
        f = model.predict(r[: int(fold.test.max()) + 1], fold.test)
        if not np.all(np.isfinite(f)) or np.any(f <= 0) or not np.all(np.isfinite(cal_resid)):
            raise FloatingPointError("non-positive or non-finite forecast")
    except Exception as error:  # recorded, never imputed
        return {"status": "FIT_FAILED", "error": type(error).__name__ + ": " + str(error)[:200],
                "cpu_seconds": time.process_time() - start}
    cpu = time.process_time() - start
    y = forward_variance(r)[fold.test]
    lo, hi = interval_from_residuals(cal_resid, f)
    if cpu > spec.COMPUTE_BUDGET["max_cpu_seconds_per_fit"]:
        return {"status": "FIT_FAILED", "error": "compute budget breach", "cpu_seconds": cpu}
    return {"status": "OK", "origins": fold.test, "y": y, "f": f, "lo": lo, "hi": hi, "cpu_seconds": cpu}


def _summary(parts: list[dict[str, Any]]) -> dict[str, Any]:
    y = np.concatenate([p["y"] for p in parts])
    f = np.concatenate([p["f"] for p in parts])
    lo = np.concatenate([p["lo"] for p in parts])
    hi = np.concatenate([p["hi"] for p in parts])
    return {"n": int(len(y)), "qlike": float(np.mean(qlike(y, f))), "rmse_vol": rmse_vol(y, f),
            "coverage": coverage(y, lo, hi), "cpu_seconds": float(sum(p["cpu_seconds"] for p in parts))}


def development(series_id: str, r: np.ndarray, plan: Plan, ledger: HypothesisLedger,
                configs: Iterable[tuple[str, dict[str, Any]]] | None = None, *, reps: int = spec.BOOTSTRAP_REPS) -> dict[str, Any]:
    r = np.asarray(r)[: plan.dev_last_return_index + 1]  # holdout returns are physically absent
    configs = list(configs or spec.all_configs())
    results, losses = {}, {}
    for family, cfg in configs:
        cid = spec.config_id(family, cfg)
        parts = [run_fold(r, fold, family, cfg) for fold in plan.folds]
        if any(p["status"] != "OK" for p in parts):
            ledger.record(series_id, family, cfg, "development", "FIT_FAILED")
            results[cid] = {"family": family, "config": cfg, "status": "FIT_FAILED",
                            "errors": [p.get("error") for p in parts if p["status"] != "OK"]}
            continue
        ledger.record(series_id, family, cfg, "development", "EVALUATED")
        results[cid] = {"family": family, "config": cfg, "status": "OK", **_summary(parts),
                        "fold_qlike": {fold.name: float(np.mean(qlike(p["y"], p["f"])))
                                       for fold, p in zip(plan.folds, parts)},
                        "fold_cpu_seconds": {fold.name: p["cpu_seconds"] for fold, p in zip(plan.folds, parts)}}
        losses[cid] = np.concatenate([qlike(p["y"], p["f"]) for p in parts])
    bench = spec.config_id(*spec.BENCHMARK)
    for row in results.values():
        if row["status"] == "OK" and bench in results:
            row["fold_stability"] = fold_stability(row["fold_qlike"], results[bench]["fold_qlike"])
    selected = {}
    for family in dict.fromkeys(f for f, _ in configs):
        ok = [(row["qlike"], row["cpu_seconds"], cid) for cid, row in results.items()
              if row["family"] == family and row["status"] == "OK"]
        if ok:
            selected[family] = min(ok)[2]
    frame = pd.DataFrame(losses)
    out = {"series_id": series_id, "stage": "development", "results": results, "selected": selected,
           "benchmark": bench}
    if bench in frame and frame.shape[1] > 1:
        out["mcs_all_configs"] = model_confidence_set(frame, reps=reps)
        out["spa_all_configs"] = spa_vs_benchmark(frame[bench].to_numpy(), frame.drop(columns=[bench]), reps=reps)
    return out


def holdout(series_id: str, r: np.ndarray, plan: Plan, dev: dict[str, Any], ledger: HypothesisLedger,
            guard: HoldoutGuard, *, open_holdout: bool = False, prereg_sha256: str | None = None,
            reps: int = spec.BOOTSTRAP_REPS) -> dict[str, Any]:
    opened = guard.open(open_holdout=open_holdout, prereg_sha256=prereg_sha256)
    finalists = dict(dev["selected"])
    bench = dev["benchmark"]
    ids = list(dict.fromkeys(list(finalists.values()) + [bench]))
    rows, losses = {}, {}
    for cid in ids:
        family, cfg = dev["results"][cid]["family"], dev["results"][cid]["config"]
        part = run_fold(np.asarray(r), plan.holdout, family, cfg)
        ledger.record(series_id, family, cfg, "holdout", "EVALUATED" if part["status"] == "OK" else "FIT_FAILED")
        if part["status"] != "OK":
            rows[cid] = {"status": "FIT_FAILED", "error": part["error"]}
            continue
        rows[cid] = {"family": family, "config": cfg, "status": "OK", **_summary([part])}
        losses[cid] = qlike(part["y"], part["f"])
    frame = pd.DataFrame(losses)
    mcs = model_confidence_set(frame, reps=reps)
    spa = spa_vs_benchmark(frame[bench].to_numpy(), frame.drop(columns=[bench]), reps=reps)
    return {"series_id": series_id, "stage": "holdout", "opened": opened, "finalists": finalists,
            "results": rows, "mcs": mcs, "spa": spa, "decision": decide(dev, finalists, rows, mcs, spa)}


def decide(dev, finalists, rows, mcs, spa) -> dict[str, Any]:
    bench = dev["benchmark"]
    inside = set(mcs["included"])
    if spa["reject_benchmark_not_inferior"] and bench not in inside:
        label = "BEATS_PERSISTENCE"
    elif spa["reject_benchmark_not_inferior"]:
        label = "EVIDENCE_AGAINST_PERSISTENCE_UNSEPARATED"
    else:
        label = "NO_EVIDENCE_BEYOND_PERSISTENCE"
    theory_in = [finalists[f] for f in THEORY if f in finalists and finalists[f] in inside]
    har_in = finalists.get("har") in inside
    theory = ("THEORY_ADDS_VALUE_OVER_HAR" if theory_in and not har_in
              else "HAR_DOMINATES_THEORY" if har_in and not theory_in else "UNSEPARATED")
    stability = {cid: ("STABLE" if dev["results"][cid].get("fold_stability", {}).get("beats_benchmark_folds", 0) >= 6
                       else "UNSTABLE") for cid in finalists.values() if cid != bench}
    calibration = {cid: ("CALIBRATED" if 0.75 <= row["coverage"]["empirical"] <= 0.85 else "MISCALIBRATED")
                   for cid, row in rows.items() if row.get("status") == "OK"}
    return {"label": label, "superior_set": sorted(inside), "theory_vs_har": theory,
            "stability": stability, "calibration": calibration, "claim_flags": dict(CLAIM_FLAGS)}


def cross_series(decisions: dict[str, dict[str, Any]]) -> dict[str, Any]:
    labels = [d["label"] for d in decisions.values()]
    top = max(set(labels), key=labels.count) if labels else None
    return {"modal_label": top, "agreeing_series": labels.count(top) if top else 0,
            "general": bool(top and labels.count(top) >= min(3, len(labels))), "claim_flags": dict(CLAIM_FLAGS)}


# ----------------------------------------------------------------------------- real data

def run_real(stage: str, series_ids: Iterable[str] = spec.SERIES, *, local_only: bool = False,
             open_holdout: bool = False, prereg_sha256: str | None = None, out_dir: Path | None = None) -> dict[str, Any]:
    from .data import FREEZE_DIR, ROOT, data_root, load_local_only, load_published
    from .preregistration import SEAL_PATH, load_seal, verify_seal

    series_ids = list(series_ids)
    require_on_main(SEAL_PATH)
    seal = load_seal()
    verify_seal(seal)
    if prereg_sha256 != seal["preregistration_sha256"]:
        raise PermissionError("Real-data runs need the recorded preregistration hash")
    if local_only and not (FREEZE_DIR / "holdout-opened.json").exists():
        raise PermissionError("The LOCAL-ONLY replication runs only after the published holdout is opened")
    out_dir = Path(out_dir or (data_root() / "local-only-results" if local_only else FREEZE_DIR))
    if local_only and (out_dir.resolve() == ROOT or ROOT in out_dir.resolve().parents):
        raise PermissionError("LOCAL-ONLY results never go inside the repository")
    ledger = HypothesisLedger.preregistered(series_ids)
    report = {"version": spec.VERSION, "stage": stage, "spec_sha256": spec.spec_sha256(),
              "seal_sha256": seal["seal_sha256"], "local_only": local_only, "series": {}}
    if local_only:
        from .data import LOCAL_ONLY_BADGE
        report["badge"] = LOCAL_ONLY_BADGE
    guard = HoldoutGuard(marker_path=out_dir / "holdout-opened.json")
    for sid in series_ids:
        series = load_local_only(sid) if local_only else load_published(sid)
        r = series.log_returns
        plan = make_plan(len(r))
        dev_path = out_dir / f"development-{sid}.json"
        if stage == "development":
            dev = development(sid, r, plan, ledger)
            _write(dev_path, dev)
            report["series"][sid] = {"selected": dev["selected"]}
        elif stage == "holdout":
            dev = json.loads(dev_path.read_text(encoding="utf-8"))
            if sid != series_ids[0]:
                guard = _Opened(guard)  # one opening covers the whole holdout pass
            hold = holdout(sid, r, plan, dev, ledger, guard, open_holdout=open_holdout, prereg_sha256=prereg_sha256)
            _write(out_dir / f"holdout-{sid}.json", hold)
            report["series"][sid] = hold["decision"]
        else:
            raise ValueError("stage must be development or holdout")
    if stage == "holdout":
        report["cross_series"] = cross_series(report["series"])
    report["ledger"] = ledger.summary()
    _write(out_dir / f"{stage}-report.json", report)
    return report


class _Opened:
    def __init__(self, guard):
        self.guard = guard

    def open(self, **_: Any) -> dict[str, Any]:
        return {"opened_in_same_pass": True}


def _jsonable(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, np.ndarray):
        return [_jsonable(v) for v in value.tolist()]
    if isinstance(value, (np.floating, float)):
        return None if not math.isfinite(float(value)) else round(float(value), 12)
    if isinstance(value, np.integer):
        return int(value)
    return value


def _write(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(_jsonable(payload), indent=2, sort_keys=True), encoding="utf-8")


# ----------------------------------------------------------------------------- synthetic dry run

def synthetic_returns(n: int, seed: int = spec.SEEDS["synthetic"]) -> np.ndarray:
    """SYNTHETIC GARCH(1,1)-t returns with a slow Heston-like level shift. Not market data."""
    rng = np.random.default_rng(seed)
    omega, alpha, beta = 2e-6, 0.08, 0.90
    level = np.exp(np.cumsum(rng.normal(0, 0.01, n)) * 0.5)
    h, out = omega / (1 - alpha - beta), np.empty(n)
    for i in range(n):
        z = rng.standard_t(6) / math.sqrt(6 / 4)
        out[i] = math.sqrt(h * level[i]) * z
        h = omega + alpha * out[i] ** 2 / level[i] + beta * h
    return out


def dry_run(out_dir: Path, *, n: int = 3200, small: bool = True, reps: int = 500,
            configs: Iterable[tuple[str, dict[str, Any]]] | None = None) -> dict[str, Any]:
    """End-to-end SYNTHETIC run: dev folds, selection, guarded holdout, decisions, ledger."""
    from .preregistration import SEAL_SCHEMA, normalized_sha256

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    r = synthetic_returns(n)
    plan = make_plan(n, initial=600, folds=4, holdout=300) if small else make_plan(n)
    ledger = HypothesisLedger.preregistered(["synthetic"])
    dev = development("synthetic", r, plan, ledger, configs, reps=reps)
    doc = out_dir / "synthetic-prereg.md"
    doc.write_text("SYNTHETIC dry-run preregistration stand-in\n", encoding="utf-8")
    digest = normalized_sha256(doc)
    seal_body = {"schema": SEAL_SCHEMA, "synthetic": True, "preregistration_sha256": digest}
    seal = out_dir / "synthetic-seal.json"
    seal.write_text(json.dumps(seal_body | {"seal_sha256": canonical_hash(seal_body)}), encoding="utf-8")
    guard = _SyntheticGuard(seal, doc, out_dir / "synthetic-holdout-opened.json")
    hold = holdout("synthetic", r, plan, dev, ledger, guard, open_holdout=True, prereg_sha256=digest, reps=reps)
    report = {"SYNTHETIC": True, "development": dev, "holdout": hold, "ledger": ledger.summary(),
              "plan": {"folds": len(plan.folds), "holdout_origins": len(plan.holdout.test)}}
    _write(out_dir / "dry-run-report.json", report)
    return report


class _SyntheticGuard(HoldoutGuard):
    """Same flag / hash / open-once checks; the synthetic seal is checked against itself only."""

    def _verify(self, seal: dict[str, Any]) -> None:
        body = {k: v for k, v in seal.items() if k != "seal_sha256"}
        if not seal.get("synthetic") or canonical_hash(body) != seal.get("seal_sha256"):
            raise PermissionError("synthetic seal altered")
