"""Small, cited statistics used by the verifiers. Library calls where a vetted one exists."""

from __future__ import annotations

import math
import warnings
from typing import Mapping, Sequence

import numpy as np
from scipy import stats

EULER_GAMMA = 0.5772156649015329
# Quandt likelihood-ratio (sup-F, F-form) 5% critical values, 15% trimming, by number of
# restrictions q. Andrews (2003, Econometrica 71(1), corrigendum), as tabulated in Stock and Watson,
# Introduction to Econometrics, 3rd edition, table 14.5 (the table number differs by edition).
QLR_CRIT_5PCT = {1: 8.68, 2: 5.86, 3: 4.71, 4: 4.09, 5: 3.66, 6: 3.37, 7: 3.15}


def holm(p: Mapping[str, float]) -> dict[str, float]:
    order = sorted(p, key=lambda k: p[k])
    m, run, out = len(order), 0.0, {}
    for i, key in enumerate(order):
        run = max(run, min(1.0, (m - i) * float(p[key])))
        out[key] = run
    return out


def bh_qvalues(p: Mapping[str, float]) -> dict[str, float]:
    """Benjamini–Hochberg adjusted p-values (q-values)."""
    order = sorted(p, key=lambda k: p[k])
    m = len(order)
    out: dict[str, float] = {}
    run = 1.0
    for rank in range(m, 0, -1):
        key = order[rank - 1]
        run = min(run, float(p[key]) * m / rank)
        out[key] = min(1.0, run)
    return out


def expected_max_sharpe(trial_sharpes: Sequence[float], n_trials: int) -> float:
    """SR0: the expected maximum Sharpe of ``n_trials`` skill-less trials (Bailey and López de Prado 2014)."""
    if n_trials < 2:
        return 0.0  # one trial: no selection, nothing to deflate
    if len(trial_sharpes) < 2:
        raise ValueError("SR0 needs the Sharpe of at least two trials; missing is not zero")
    v = float(np.var(np.asarray(trial_sharpes, dtype=float), ddof=1))
    if v <= 0:
        return 0.0  # every trial identical: no dispersion to select from
    z1 = stats.norm.ppf(1 - 1 / n_trials)
    z2 = stats.norm.ppf(1 - 1 / (n_trials * math.e))
    return math.sqrt(v) * ((1 - EULER_GAMMA) * z1 + EULER_GAMMA * z2)


def deflated_sharpe(sharpe: float, trial_sharpes: Sequence[float], n_trials: int, returns: np.ndarray) -> dict[str, float]:
    """Probability that the true Sharpe exceeds SR0, given skew, kurtosis and sample length."""
    r = np.asarray(returns, dtype=float)
    t = len(r)
    skew = float(stats.skew(r, bias=False))
    kurt = float(stats.kurtosis(r, fisher=False, bias=False))
    sr0 = expected_max_sharpe(trial_sharpes, n_trials)
    denom = 1 - skew * sharpe + (kurt - 1) / 4 * sharpe**2
    z = (sharpe - sr0) * math.sqrt(t - 1) / math.sqrt(max(denom, 1e-12))
    return {"dsr": float(stats.norm.cdf(z)), "sr0": sr0, "skew": skew, "kurtosis": kurt, "t": t}


def newey_west_var(d: np.ndarray, lags: int) -> float:
    """Long-run variance with Bartlett weights (positive by construction)."""
    d = d - d.mean()
    n = len(d)
    v = float(d @ d) / n
    for lag in range(1, lags + 1):
        w = 1 - lag / (lags + 1)
        v += 2 * w * float(d[lag:] @ d[:-lag]) / n
    return v


def diebold_mariano(model: np.ndarray, baseline: np.ndarray, horizon: int = 1) -> dict[str, float]:
    """One-sided DM test that the model's mean loss is lower, with the HLN small-sample correction.

    The long-run variance uses Bartlett (Newey-West) weights with max(h - 1, floor(n^(1/3))) lags,
    which is positive by construction. Harvey, Leybourne and Newbold derived their factor for the
    rectangular window at h - 1 lags; applying it to the Bartlett estimate is a common, slightly
    conservative approximation, not their exact statistic.
    """
    d = np.asarray(model, dtype=float) - np.asarray(baseline, dtype=float)
    n = len(d)
    lags = max(horizon - 1, int(math.floor(n ** (1 / 3))))
    var = newey_west_var(d, lags) / n
    if var <= 0:
        return {"stat": float("nan"), "p": float("nan"), "mean_diff": float(d.mean()), "lags": lags}
    stat = d.mean() / math.sqrt(var)
    h = horizon
    stat *= math.sqrt((n + 1 - 2 * h + h * (h - 1) / n) / n)
    return {"stat": float(stat), "p": float(stats.t.cdf(stat, df=n - 1)), "mean_diff": float(d.mean()), "lags": lags}


def spa_pvalue(benchmark: np.ndarray, models: np.ndarray, *, block: int, reps: int = 2000, seed: int = 0) -> float:
    """Hansen's SPA consistent p (White's Reality Check is its unstudentized special case)."""
    from arch.bootstrap import SPA

    spa = SPA(np.asarray(benchmark, dtype=float), np.asarray(models, dtype=float), block_size=block, reps=reps,
              bootstrap="stationary", seed=seed)
    spa.compute()
    return float(spa.pvalues["consistent"])


def unit_root(series: np.ndarray) -> dict[str, float]:
    from statsmodels.tsa.stattools import adfuller, kpss

    x = np.asarray(series, dtype=float)
    adf_p = float(adfuller(x, autolag="AIC")[1])
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # KPSS p is interpolated and clipped to [0.01, 0.10]
        kpss_p = float(kpss(x, regression="c", nlags="auto")[1])
    return {"adf_p": adf_p, "kpss_p": kpss_p}


def _ssr(y: np.ndarray, x: np.ndarray) -> float:
    beta, *_ = np.linalg.lstsq(x, y, rcond=None)
    e = y - x @ beta
    return float(e @ e)


def sup_f(y: np.ndarray, x: np.ndarray, trim: float = 0.15) -> dict[str, float]:
    """Quandt likelihood-ratio scan: the largest Chow F over break dates in the trimmed middle."""
    n, k = x.shape
    ssr_r = _ssr(y, x)
    lo, hi = int(math.ceil(trim * n)), int(math.floor((1 - trim) * n))
    best, where = -math.inf, -1
    for tau in range(max(lo, k + 1), min(hi, n - k - 1)):
        s = _ssr(y[:tau], x[:tau]) + _ssr(y[tau:], x[tau:])
        f = ((ssr_r - s) / k) / (s / (n - 2 * k))
        if f > best:
            best, where = f, tau
    return {"sup_f": float(best), "break_index": where, "q": k}


def cusum(y: np.ndarray, x: np.ndarray) -> float:
    from statsmodels.stats.diagnostic import breaks_cusumolsresid

    beta, *_ = np.linalg.lstsq(x, y, rcond=None)
    return float(breaks_cusumolsresid(y - x @ beta, ddof=x.shape[1])[1])
