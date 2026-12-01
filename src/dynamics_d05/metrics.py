"""Losses, interval calibration, fold stability, and MCS / Hansen SPA wrappers (arch.bootstrap)."""

from __future__ import annotations

from typing import Any, Mapping

import numpy as np
import pandas as pd

from . import spec


def qlike(y: np.ndarray, f: np.ndarray) -> np.ndarray:
    """QLIKE on the variance scale: y/f - ln(y/f) - 1 (0 at f = y).

    Robust in Patton's (2011) sense: with a conditionally unbiased but noisy variance proxy it
    ranks forecasts as the true conditional variance would. It does not remove the proxy noise.
    """
    ratio = np.asarray(y, dtype=float) / np.asarray(f, dtype=float)
    return ratio - np.log(ratio) - 1.0


def rmse_vol(y: np.ndarray, f: np.ndarray) -> float:
    """RMSE on the annualized volatility scale (decimal)."""
    return float(np.sqrt(np.mean(np.square(np.sqrt(y) - np.sqrt(f)))))


def interval_from_residuals(train_log_resid: np.ndarray, f: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    lo_q, hi_q = np.quantile(train_log_resid[np.isfinite(train_log_resid)], spec.INTERVAL_QUANTILES)
    return f * np.exp(lo_q), f * np.exp(hi_q)


def coverage(y: np.ndarray, lo: np.ndarray, hi: np.ndarray, *, ci: bool = True, reps: int = spec.BOOTSTRAP_REPS,
             block: int = spec.BOOTSTRAP_BLOCK, seed: int = spec.SEEDS["coverage"]) -> dict[str, Any]:
    """Empirical coverage plus a stationary-bootstrap percentile CI (overlapping targets are dependent)."""
    from arch.bootstrap import StationaryBootstrap

    inside = ((y >= lo) & (y <= hi)).astype(float)
    cov = float(np.mean(inside))
    if not ci:
        return {"nominal": spec.NOMINAL_COVERAGE, "empirical": cov, "abs_error": abs(cov - spec.NOMINAL_COVERAGE),
                "mean_width_vol": float(np.mean(np.sqrt(hi) - np.sqrt(lo)))}
    ci = StationaryBootstrap(block, inside, seed=seed).conf_int(
        np.mean, reps=reps, method="percentile", size=spec.COVERAGE_CI).ravel()
    lo_ci, hi_ci = float(ci[0]), float(ci[1])
    return {"nominal": spec.NOMINAL_COVERAGE, "empirical": cov, "abs_error": abs(cov - spec.NOMINAL_COVERAGE),
            "ci": [lo_ci, hi_ci], "ci_level": spec.COVERAGE_CI, "block": block,
            "calibrated": bool(lo_ci <= spec.NOMINAL_COVERAGE <= hi_ci),
            "mean_width_vol": float(np.mean(np.sqrt(hi) - np.sqrt(lo)))}


def holm(pvalues: Mapping[str, float]) -> dict[str, float]:
    """Holm step-down adjusted p-values."""
    order = sorted(pvalues, key=lambda k: pvalues[k])
    m, running, out = len(order), 0.0, {}
    for i, key in enumerate(order):
        running = max(running, min(1.0, (m - i) * float(pvalues[key])))
        out[key] = running
    return out


def fold_stability(fold_qlike: Mapping[str, float], benchmark_fold_qlike: Mapping[str, float]) -> dict[str, Any]:
    folds = sorted(fold_qlike)
    own = np.array([fold_qlike[k] for k in folds])
    bench = np.array([benchmark_fold_qlike[k] for k in folds])
    return {"folds": len(folds), "beats_benchmark_folds": int(np.sum(own < bench)),
            "fold_qlike_std": float(np.std(own, ddof=1)) if len(own) > 1 else 0.0,
            "fold_qlike_cv": float(np.std(own, ddof=1) / np.mean(own)) if len(own) > 1 and np.mean(own) > 0 else None}


def model_confidence_set(losses: pd.DataFrame, *, alpha: float = spec.MCS_ALPHA,
                         reps: int = spec.BOOTSTRAP_REPS, block: int = spec.BOOTSTRAP_BLOCK,
                         seed: int = spec.SEEDS["mcs"]) -> dict[str, Any]:
    from arch.bootstrap import MCS

    unique, aliases = _dedupe(losses)
    if unique.shape[1] == 1:
        only = unique.columns[0]
        return {"alpha": alpha, "included": sorted(aliases[only]), "excluded": [], "pvalues": {m: 1.0 for m in aliases[only]},
                "aliases": aliases, "method": spec.MCS_METHOD, "note": "all loss series identical"}
    mcs = MCS(unique, size=alpha, reps=reps, block_size=block, method=spec.MCS_METHOD,
              bootstrap=spec.BOOTSTRAP, seed=seed)
    mcs.compute()
    pvalues = {str(k): float(v) for k, v in mcs.pvalues["Pvalue"].to_dict().items()}
    expand = lambda names: sorted(m for n in names for m in aliases[n])  # noqa: E731
    return {"alpha": alpha, "included": expand(mcs.included), "excluded": expand(mcs.excluded),
            "pvalues": {m: pvalues[n] for n in pvalues for m in aliases[n]}, "aliases": aliases,
            "method": spec.MCS_METHOD, "bootstrap": spec.BOOTSTRAP, "block": block, "reps": reps, "seed": seed}


def _dedupe(losses: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, list[str]]]:
    """Byte-identical loss series (e.g. grid points that yield the same model) enter once."""
    seen: dict[bytes, str] = {}
    aliases: dict[str, list[str]] = {}
    for column in losses.columns:
        key = np.ascontiguousarray(losses[column].to_numpy(dtype=float)).tobytes()
        head = seen.setdefault(key, str(column))
        aliases.setdefault(head, []).append(str(column))
    return losses[[c for c in losses.columns if str(c) in aliases]], aliases


def spa_vs_benchmark(benchmark: np.ndarray, models: pd.DataFrame, *, reps: int = spec.BOOTSTRAP_REPS,
                     block: int = spec.BOOTSTRAP_BLOCK, seed: int = spec.SEEDS["spa"]) -> dict[str, Any]:
    """Hansen SPA. H0: no model has lower expected loss than the benchmark."""
    from arch.bootstrap import SPA

    benchmark = np.asarray(benchmark, dtype=float)
    distinct = [c for c in models.columns if not np.array_equal(models[c].to_numpy(dtype=float), benchmark)]
    models, aliases = _dedupe(models[distinct])
    spa = SPA(benchmark, models, reps=reps, block_size=block, bootstrap=spec.BOOTSTRAP,
              studentize=True, nested=False, seed=seed)
    spa.compute()
    p = spa.pvalues
    return {"pvalues": {k: float(p[k]) for k in ("lower", "consistent", "upper")},
            "decision_pvalue": "consistent", "alpha": spec.SPA_ALPHA,
            "reject_benchmark_not_inferior": bool(p["consistent"] < spec.SPA_ALPHA),
            "better_models": sorted(m for b in spa.better_models(spec.SPA_ALPHA, "consistent")
                                    for m in aliases[str(models.columns[b]) if isinstance(b, (int, np.integer)) else str(b)]),
            "aliases": aliases,
            "bootstrap": spec.BOOTSTRAP, "block": block, "reps": reps, "seed": seed}
