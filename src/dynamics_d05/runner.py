"""Tournament runner: development walk-forward, selection, one-time public holdout, decisions.

Real-data runs require the preregistration seal on origin/main (after a fresh fetch) and the
recorded preregistration hash. The holdout opens in two phases: ``open-holdout`` writes the
fixed-path marker, which must be committed and pushed; ``holdout`` refuses to forecast until
the marker is on the remote and no holdout report exists. ``dry_run`` exercises the identical
path on SYNTHETIC data with a temporary seal and an in-memory remote.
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
from .ledger import CALIBRATION_ITEMS, SENSITIVITY_ITEMS, STABILITY_ITEMS, HypothesisLedger
from .metrics import (coverage, fold_stability, holm, interval_from_residuals, model_confidence_set, qlike,
                      rmse_vol, spa_vs_benchmark)
from .preregistration import HoldoutGuard, InMemoryGit, require_on_main
from .splits import Fold, Plan, label_overlap, make_plan
from .target import forward_variance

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


def _summary(parts: list[dict[str, Any]], *, ci: bool = False, reps: int = spec.BOOTSTRAP_REPS) -> dict[str, Any]:
    y = np.concatenate([p["y"] for p in parts])
    f = np.concatenate([p["f"] for p in parts])
    lo = np.concatenate([p["lo"] for p in parts])
    hi = np.concatenate([p["hi"] for p in parts])
    return {"n": int(len(y)), "qlike": float(np.mean(qlike(y, f))), "rmse_vol": rmse_vol(y, f),
            "coverage": coverage(y, lo, hi, ci=ci, reps=reps),
            "cpu_seconds": float(sum(p["cpu_seconds"] for p in parts))}


def development(series_id: str, r: np.ndarray, plan: Plan, ledger: HypothesisLedger,
                configs: Iterable[tuple[str, dict[str, Any]]] | None = None, *,
                reps: int = spec.BOOTSTRAP_REPS) -> dict[str, Any]:
    r = np.asarray(r)[: plan.dev_last_return_index + 1]  # holdout returns are physically absent
    configs = list(configs or spec.all_configs())
    results, losses = {}, {}
    for family, cfg in configs:
        cid = spec.config_id(family, cfg)
        parts = [run_fold(r, fold, family, cfg) for fold in plan.folds]
        if any(p["status"] != "OK" for p in parts):
            ledger.record(series_id, "forecast", cid, "development", "FIT_FAILED")
            results[cid] = {"family": family, "config": cfg, "status": "FIT_FAILED",
                            "errors": [p.get("error") for p in parts if p["status"] != "OK"]}
            continue
        ledger.record(series_id, "forecast", cid, "development", "EVALUATED")
        results[cid] = {"family": family, "config": cfg, "status": "OK", **_summary(parts),
                        "fold_qlike": {fold.name: float(np.mean(qlike(p["y"], p["f"])))
                                       for fold, p in zip(plan.folds, parts)},
                        "fold_cpu_seconds": {fold.name: p["cpu_seconds"] for fold, p in zip(plan.folds, parts)}}
        losses[cid] = np.concatenate([qlike(p["y"], p["f"]) for p in parts])
    bench = spec.config_id(*spec.BENCHMARK)
    for row in results.values():
        if row["status"] == "OK" and results.get(bench, {}).get("status") == "OK":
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
        status = "EVALUATED"
    else:
        status = "NOT_AVAILABLE"
    for item in ("mcs_all_configs", "spa_all_configs"):
        ledger.record(series_id, "dev_descriptive", item, "development", status)
    return out


def holdout(series_id: str, r: np.ndarray, plan: Plan, dev: dict[str, Any], ledger: HypothesisLedger,
            clearance: Any, *, prereg_sha256: str | None = None, reps: int = spec.BOOTSTRAP_REPS) -> dict[str, Any]:
    """One series of the holdout pass. ``clearance`` must confirm the marker is on the remote first."""
    cleared = clearance.require_pushed(prereg_sha256=prereg_sha256)  # before any holdout forecast
    finalists = dict(dev["selected"])
    bench = dev["benchmark"]
    ids = list(dict.fromkeys(list(finalists.values()) + [bench]))
    rows, losses = {}, {}
    for cid in ids:
        family, cfg = dev["results"][cid]["family"], dev["results"][cid]["config"]
        part = run_fold(np.asarray(r), plan.holdout, family, cfg)
        if part["status"] != "OK":
            rows[cid] = {"status": "FIT_FAILED", "error": part["error"]}
            continue
        rows[cid] = {"family": family, "config": cfg, "status": "OK", **_summary([part], ci=True, reps=reps)}
        losses[cid] = qlike(part["y"], part["f"])
    frame = pd.DataFrame(losses)
    mcs = model_confidence_set(frame, reps=reps)
    spa = spa_vs_benchmark(frame[bench].to_numpy(), frame.drop(columns=[bench]), reps=reps)
    sensitivity = {}
    for block in spec.SENSITIVITY_BLOCKS:
        if block == spec.BOOTSTRAP_BLOCK:
            continue
        sensitivity[f"mcs@{block}"] = model_confidence_set(frame, reps=reps, block=block)
        sensitivity[f"spa@{block}"] = spa_vs_benchmark(frame[bench].to_numpy(), frame.drop(columns=[bench]),
                                                       reps=reps, block=block)
    for item in SENSITIVITY_ITEMS:
        ledger.record(series_id, "sensitivity", item, "holdout", "REPORTED_NOT_DECISIVE")
    labels = secondary_labels(dev, finalists, rows, mcs)
    ledger.record(series_id, "theory_label", "theory_vs_har", "holdout", labels["theory_vs_har"])
    for family in STABILITY_ITEMS:
        ledger.record(series_id, "stability_label", family, "holdout", labels["stability"].get(family, "NOT_AVAILABLE"))
    for item in CALIBRATION_ITEMS:
        ledger.record(series_id, "calibration_label", item, "holdout", labels["calibration"].get(item, "NOT_AVAILABLE"))
    return {"series_id": series_id, "stage": "holdout", "cleared": cleared, "finalists": finalists,
            "benchmark": bench, "results": rows, "mcs": mcs, "spa": spa, "sensitivity": sensitivity,
            "labels": labels}


def secondary_labels(dev, finalists, rows, mcs) -> dict[str, Any]:
    """Descriptive labels (not multiplicity-adjusted across series; each is counted in the ledger)."""
    bench = dev["benchmark"]
    inside = set(mcs["included"])
    theory_in = [finalists[f] for f in spec.THEORY if f in finalists and finalists[f] in inside]
    har_in = finalists.get("har") in inside
    theory = ("THEORY_ADDS_VALUE_OVER_HAR" if theory_in and not har_in
              else "HAR_DOMINATES_THEORY" if har_in and not theory_in else "UNSEPARATED")
    stability = {}
    for family, cid in finalists.items():
        wins = dev["results"][cid].get("fold_stability", {}).get("beats_benchmark_folds", 0)
        stability[family] = "STABLE" if wins >= spec.STABLE_MIN_FOLDS else "UNSTABLE"
    calibration = {}
    for key, cid in [("finalist:" + f, c) for f, c in finalists.items()] + [("benchmark", bench)]:
        row = rows.get(cid, {})
        calibration[key] = (("CALIBRATED" if row["coverage"]["calibrated"] else "MISCALIBRATED")
                            if row.get("status") == "OK" else "NOT_AVAILABLE")
    return {"theory_vs_har": theory, "stability": stability, "calibration": calibration,
            "stability_note": "STABLE uses the same development folds that selected the finalist",
            "multiplicity": "descriptive; not adjusted across series"}


def finalize(results: dict[str, dict[str, Any]], ledger: HypothesisLedger, scope: str) -> dict[str, Any]:
    """Holm across the scope's series for the decisive SPA + MCS verdicts, then the general rule."""
    spa_p = {s: h["spa"]["pvalues"]["consistent"] for s, h in results.items()}
    mcs_p = {s: h["mcs"]["pvalues"].get(h["benchmark"], 1.0) for s, h in results.items()}
    spa_adj, mcs_adj = holm(spa_p), holm(mcs_p)
    verdicts = {}
    for s in results:
        reject = spa_adj[s] < spec.SPA_ALPHA
        excluded = mcs_adj[s] < spec.MCS_ALPHA
        label = ("BEATS_PERSISTENCE" if reject and excluded
                 else "EVIDENCE_AGAINST_PERSISTENCE_UNSEPARATED" if reject else "NO_EVIDENCE_BEYOND_PERSISTENCE")
        verdicts[s] = {"label": label, "spa_p": spa_p[s], "spa_p_holm": spa_adj[s],
                       "benchmark_mcs_p": mcs_p[s], "benchmark_mcs_p_holm": mcs_adj[s],
                       "superior_set": results[s]["mcs"]["included"],
                       "superior_set_basis": "per-series 90% MCS, not Holm-adjusted; the label uses the Holm-adjusted "
                                             "benchmark MCS p-value, so the two can differ for the benchmark",
                       "claim_flags": dict(CLAIM_FLAGS)}
        ledger.record(s, "verdict", "spa_mcs_holm", "holdout", label, scope=scope)
    beats = [s for s, v in verdicts.items() if v["label"] == "BEATS_PERSISTENCE"]
    general = ("GENERAL_BEATS_PERSISTENCE" if verdicts and len(beats) == len(verdicts)
               else "SERIES_SPECIFIC" if beats else "NONE")
    ledger.record("*", "general", "cross_series_rule", "holdout", general, scope=scope)
    return {"verdicts": verdicts, "general": general,
            "general_rule": "GENERAL only if BEATS_PERSISTENCE (Holm-adjusted) on every series in the scope",
            "claim_flags": dict(CLAIM_FLAGS)}


# ----------------------------------------------------------------------------- real data

def holdout_guard(out_dir: Path | None = None, git: Any = None) -> HoldoutGuard:
    """The published guard. ``out_dir`` is accepted and ignored: the marker path is fixed in the repo."""
    return HoldoutGuard(git=git)


def run_real(stage: str, *, local_only: bool = False, open_holdout: bool = False,
             prereg_sha256: str | None = None, out_dir: Path | None = None, git: Any = None) -> dict[str, Any]:
    from .data import FREEZE_DIR, ROOT, data_root, load_local_only, load_published
    from .preregistration import HOLDOUT_REPORT, SEAL_PATH, load_seal, verify_seal

    require_on_main(SEAL_PATH, git=git)
    seal = load_seal()
    verify_seal(seal, check_environment=True)
    if prereg_sha256 != seal["preregistration_sha256"]:
        raise PermissionError("Real-data runs need the recorded preregistration hash")
    scope = "local-only" if local_only else "published"
    series_ids = list(spec.LOCAL_ONLY_SERIES if local_only else spec.SERIES)
    guard = holdout_guard(out_dir, git)
    if local_only:
        if not HOLDOUT_REPORT.exists():
            raise PermissionError("The LOCAL-ONLY replication runs only after the published holdout report exists")
        out_dir = Path(out_dir or data_root() / "local-only-results")
        if out_dir.resolve() == ROOT or ROOT in out_dir.resolve().parents:
            raise PermissionError("LOCAL-ONLY results never go inside the repository")
        clearance = _PublishedHoldoutDone(guard)
    else:
        out_dir = FREEZE_DIR  # published results always go to the freeze target
        clearance = guard
    if stage == "open-holdout":
        if local_only:
            raise ValueError("only the published holdout is opened; local-only follows it")
        return {"stage": stage, "marker": guard.open(open_holdout=open_holdout, prereg_sha256=prereg_sha256)}
    ledger_path = out_dir / f"ledger-{scope}.json"
    ledger = (HypothesisLedger.load(ledger_path) if stage == "holdout"
              else HypothesisLedger.preregistered())
    report = {"version": spec.VERSION, "stage": stage, "scope": scope, "spec_sha256": spec.spec_sha256(),
              "seal_sha256": seal["seal_sha256"], "local_only": local_only, "series": {}}
    if local_only:
        report["badges"] = {}  # each local-only series carries its own source badge
    held = {}
    for sid in series_ids:
        series = load_local_only(sid) if local_only else load_published(sid)
        r = series.log_returns
        if local_only:
            report["badges"][sid] = series.badge
        plan = make_plan(len(r))
        dev_path = out_dir / f"development-{sid.replace(':', '_')}.json"
        if stage == "development":
            dev = development(sid, r, plan, ledger)
            _write(dev_path, dev)
            report["series"][sid] = {"selected": dev["selected"]}
        elif stage == "holdout":
            dev = json.loads(dev_path.read_text(encoding="utf-8"))
            held[sid] = holdout(sid, r, plan, dev, ledger, clearance, prereg_sha256=prereg_sha256)
            clearance = _Cleared(held[sid]["cleared"])  # one clearance covers the pass
            _write(out_dir / f"holdout-{sid.replace(':', '_')}.json", held[sid])
        else:
            raise ValueError("stage must be development, open-holdout or holdout")
    if stage == "holdout":
        report["final"] = finalize(held, ledger, scope)
        report["ledger_unrecorded"] = ledger.unrecorded(scope)
    report["ledger"] = ledger.summary()
    ledger.save(ledger_path)
    _write((HOLDOUT_REPORT if stage == "holdout" and not local_only else out_dir / f"{stage}-report.json"), report)
    return report


class _Cleared:
    def __init__(self, cleared):
        self.cleared = cleared

    def require_pushed(self, **_: Any) -> dict[str, Any]:
        return self.cleared


class _PublishedHoldoutDone:
    """Local-only replication: the published holdout marker must be public and its report present."""

    def __init__(self, guard):
        self.guard = guard

    def require_pushed(self, **_: Any) -> dict[str, Any]:
        self.guard.git.fetch()
        from .preregistration import PUBLIC_REF

        if self.guard.git.show(PUBLIC_REF, self.guard._rel(self.guard.marker_path)) is None:
            raise PermissionError("Published holdout marker is not on origin/main")
        return {"after_published_holdout": True}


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
    if isinstance(value, np.bool_):
        return bool(value)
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


class _SyntheticGuard(HoldoutGuard):
    """Same flag / hash / fetch / public-marker / once checks; the synthetic seal is checked against itself."""

    def _verify(self, seal: dict[str, Any]) -> None:
        body = {k: v for k, v in seal.items() if k != "seal_sha256"}
        if not seal.get("synthetic") or canonical_hash(body) != seal.get("seal_sha256"):
            raise PermissionError("synthetic seal altered")


def synthetic_guard(out_dir: Path, git: InMemoryGit | None = None) -> tuple[_SyntheticGuard, str]:
    from .preregistration import SEAL_SCHEMA, normalized_sha256

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    doc = out_dir / "synthetic-prereg.md"
    doc.write_text("SYNTHETIC dry-run preregistration stand-in\n", encoding="utf-8")
    digest = normalized_sha256(doc)
    body = {"schema": SEAL_SCHEMA, "synthetic": True, "preregistration_sha256": digest}
    seal = out_dir / "synthetic-seal.json"
    seal.write_text(json.dumps(body | {"seal_sha256": canonical_hash(body)}), encoding="utf-8")
    guard = _SyntheticGuard(seal, doc, git=git or InMemoryGit(), root=out_dir,
                            marker_path=out_dir / "eval/holdout-opened.json",
                            report_path=out_dir / "eval/holdout-report.json")
    return guard, digest


def dry_run(out_dir: Path, *, n: int = 3200, small: bool = True, reps: int = 500,
            configs: Iterable[tuple[str, dict[str, Any]]] | None = None) -> dict[str, Any]:
    """End-to-end SYNTHETIC run: dev folds, selection, two-phase public holdout, Holm verdict, ledger."""
    out_dir = Path(out_dir)
    r = synthetic_returns(n)
    plan = make_plan(n, initial=600, folds=4, holdout=300) if small else make_plan(n)
    ledger = HypothesisLedger.preregistered(["synthetic"], [])
    dev = development("synthetic", r, plan, ledger, configs, reps=reps)
    guard, digest = synthetic_guard(out_dir)
    guard.open(open_holdout=True, prereg_sha256=digest)
    rel = guard._rel(guard.marker_path)
    guard.git.push("origin/main", rel, guard.marker_path.read_bytes())  # stands in for commit + push
    hold = holdout("synthetic", r, plan, dev, ledger, guard, prereg_sha256=digest, reps=reps)
    final = finalize({"synthetic": hold}, ledger, "published")
    report = {"SYNTHETIC": True, "development": dev, "holdout": hold, "final": final,
              "ledger": ledger.summary(), "ledger_unrecorded": ledger.unrecorded(),
              "plan": {"folds": len(plan.folds), "holdout_origins": len(plan.holdout.test)}}
    _write(guard.report_path, report)
    return report
