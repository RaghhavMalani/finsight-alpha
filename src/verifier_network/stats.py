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


def sharpe(returns: np.ndarray) -> float:
    """Per-period Sharpe. Returns with no spread have none (NaN), not an infinite one."""
    sd = float(np.std(returns, ddof=1)) if len(returns) > 1 else 0.0
    return float(np.mean(returns)) / sd if sd > 1e-12 * max(1.0, float(np.abs(returns).max())) else math.nan


def expected_max_sharpe(n_trials: int, t: int) -> float:
    """SR0: the largest Sharpe to expect from ``n_trials`` skill-less trials (Bailey and López de Prado 2014).

    They read the spread of Sharpes from the trials themselves. That counts genuinely bad trials as
    luck and lets near-copies of one strategy shrink it. The spread here is what sampling alone gives
    ``t`` returns without skill, 1/(t - 1), so SR0 depends on nothing the search can choose but N.
    """
    if n_trials < 2:
        return 0.0  # one trial: no selection, nothing to deflate
    z1 = stats.norm.ppf(1 - 1 / n_trials)
    z2 = stats.norm.ppf(1 - 1 / (n_trials * math.e))
    return ((1 - EULER_GAMMA) * z1 + EULER_GAMMA * z2) / math.sqrt(t - 1)


def deflated_sharpe(returns: np.ndarray, n_trials: int) -> dict[str, float]:
    """Probability that the true Sharpe exceeds SR0, given skew, kurtosis and sample length."""
    r = np.asarray(returns, dtype=float)
    t, sr = len(r), sharpe(r)
    skew = float(stats.skew(r, bias=False))
    kurt = float(stats.kurtosis(r, fisher=False, bias=False))
    sr0 = expected_max_sharpe(n_trials, t)
    z = (sr - sr0) * math.sqrt(t - 1) / math.sqrt(max(1 - skew * sr + (kurt - 1) / 4 * sr**2, 1e-12))
    return {"dsr": float(stats.norm.cdf(z)), "sharpe": sr, "sr0": sr0, "skew": skew, "kurtosis": kurt, "t": t}


def mean_test(d: np.ndarray, horizon: int = 1) -> dict[str, float]:
    """Mean of a dependent series with an equal-weighted-cosine long-run variance and t critical values.

    Lazarus, Lewis, Stock and Watson (2018), B = 0.4 n^(2/3) cosine terms, but at most n/(2h): with
    forecasts that overlap by h origins the low frequencies must be read below 1/h. Newey-West with
    normal or t(n-1) critical values rejects a true null 9 to 18% of the time here; this, 5 to 6%.
    """
    d = np.asarray(d, dtype=float)
    n = len(d)
    terms = max(1, min(int(0.4 * n ** (2 / 3)), n // (2 * horizon)))
    cosines = math.sqrt(2) * np.cos(math.pi * np.outer(np.arange(1, terms + 1), (np.arange(n) + 0.5) / n))
    variance = float(((cosines @ d) ** 2).mean()) / n**2
    mean = float(d.mean())
    stat = mean / math.sqrt(variance) if variance > 0 else math.nan
    return {"mean": mean, "se": math.sqrt(variance), "stat": stat, "df": terms}


def enough_origins(n: int, horizon: int) -> bool:
    """Twenty non-overlapping windows and 50 origins: below this the size above was not checked."""
    return n >= max(50, 20 * horizon)


def diebold_mariano(model: np.ndarray, baseline: np.ndarray, horizon: int = 1) -> dict[str, float]:
    """One-sided Diebold-Mariano test that the model's mean loss is lower."""
    t = mean_test(np.asarray(model, dtype=float) - np.asarray(baseline, dtype=float), horizon)
    return {"stat": t["stat"], "p": float(stats.t.cdf(t["stat"], t["df"])), "mean_diff": t["mean"], "df": t["df"]}


def equivalence(x: np.ndarray, smallest_effect: float, horizon: int = 1) -> dict[str, float]:
    """Two one-sided tests that |mean| is below ``smallest_effect`` standard deviations (Schuirmann 1987)."""
    t = mean_test(x, horizon)
    bound = smallest_effect * float(np.std(x, ddof=1))
    worst = max((t["mean"] - bound) / t["se"], (-bound - t["mean"]) / t["se"]) if t["se"] > 0 else math.nan
    return {"p": float(stats.t.cdf(worst, t["df"])), "mean": t["mean"], "bound": bound, "df": t["df"]}


def spa_pvalue(benchmark: np.ndarray, models: np.ndarray, *, horizon: int = 1, block: int, reps: int = 2000, seed: int = 0) -> float:
    """Hansen's (2005) test that no model beats the benchmark, with his consistent recentring.

    Each loss difference is first divided by its own standard error. Without that the noisiest model
    sets the critical value, and one useless model can hide a good one. That error is not estimated
    again in each resample, so the test is liberal; it may only add a reason to refuse.
    """
    from arch.bootstrap import SPA

    worse = np.asarray(models, dtype=float) - np.asarray(benchmark, dtype=float)[:, None]
    floor = 1e-9 * np.abs(worse).max(axis=0)  # a constant difference has no spread but rounding error
    se = np.maximum([mean_test(d, horizon)["se"] for d in worse.T], floor)
    worse = worse[:, se > 0] / se[se > 0]  # a copy of the benchmark is no improvement
    if not worse.shape[1]:
        return 1.0
    spa = SPA(np.zeros(len(worse)), worse, block_size=block, reps=reps, bootstrap="stationary", seed=seed)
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
