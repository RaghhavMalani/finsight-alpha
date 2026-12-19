"""Value at risk, expected shortfall and extreme-value tails, with the backtests that grade them.

Returns are decimals; losses are positive. A number that the sample cannot support is None, never zero.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from scipy import optimize, stats

MIN_TAIL = 10  # fewer losses than this beyond the quantile and ES is an anecdote


def clean(returns: Any) -> np.ndarray:
    x = np.asarray(returns, dtype=float)
    if x.ndim != 1 or not np.isfinite(x).all():
        raise ValueError("returns must be one-dimensional with no missing values")
    return x


def historical(returns: Any, level: float = 0.975) -> dict[str, float | int | None]:
    """VaR is the ceil(n(1-level))-th worst loss; ES is the mean of the losses from there on."""
    x = np.sort(-clean(returns))[::-1]
    k = math.ceil(len(x) * (1 - level) - 1e-9)
    if k < MIN_TAIL:
        return {"var": None, "es": None, "tail_losses": k}
    return {"var": float(x[k - 1]), "es": float(x[:k].mean()), "tail_losses": k}


def _gpd_nll(q: np.ndarray, y: np.ndarray) -> float:
    xi, beta = q[0], math.exp(q[1])
    z = 1 + xi * y / beta
    if z.min() <= 0:
        return math.inf
    if abs(xi) < 1e-8:
        return len(y) * q[1] + float(y.sum()) / beta
    return len(y) * q[1] + (1 + 1 / xi) * float(np.log(z).sum())


def _gpd_fit(y: np.ndarray, xi: float | None = None) -> tuple[float, float, float]:
    """(shape, scale, negative log-likelihood); ``xi`` holds the shape fixed for a profile."""
    s = math.log(y.mean())
    if xi is None:
        best = min((optimize.minimize(_gpd_nll, (x0, s), args=(y,), method="Nelder-Mead", options={"xatol": 1e-6, "fatol": 1e-8})
                    for x0 in (0.05, 0.3)), key=lambda o: o.fun)
        return float(best.x[0]), math.exp(best.x[1]), float(best.fun)
    lo = max(s - 4, math.log(-xi * y.max()) + 1e-9) if xi < 0 else s - 4
    best = optimize.minimize_scalar(lambda b: _gpd_nll(np.array([xi, b]), y), bounds=(lo, max(s, lo) + 4), method="bounded")
    return xi, math.exp(best.x), float(best.fun)


def extreme_value(returns: Any, level: float = 0.99, threshold: float = 0.95) -> dict[str, Any]:
    """Peaks over threshold: a generalised Pareto tail beyond the ``threshold`` loss quantile.

    The shape carries a 95% profile-likelihood interval. At a shape of 1 or more the mean of the
    tail does not exist, so ES is None if the interval reaches it.
    """
    x = -clean(returns)
    u = float(np.quantile(x, threshold))
    y = x[x > u] - u
    out: dict[str, Any] = {"threshold": u, "exceedances": len(y), "shape": None, "shape_interval": None, "scale": None, "var": None, "es": None}
    if len(y) < 50 or level <= threshold:
        return out
    xi, beta, nll = _gpd_fit(y)
    cut = stats.chi2.ppf(0.95, 1) / 2

    def edge(direction: int) -> float | None:
        def gap(v: float) -> float:
            return _gpd_fit(y, v)[2] - nll - cut

        for step in (0.1, 0.2, 0.4, 0.8, 1.6):
            if gap(xi + direction * step) > 0:
                return float(optimize.brentq(gap, *sorted((xi, xi + direction * step)), xtol=1e-4))
        return None

    ratio = len(x) * (1 - level) / len(y)
    var = u + (beta / xi * (ratio ** -xi - 1) if abs(xi) > 1e-8 else -beta * math.log(ratio))
    interval = (edge(-1), edge(1))
    es = (var + beta - xi * u) / (1 - xi) if xi < 1 and interval[1] is not None and interval[1] < 1 else None
    return out | {"shape": xi, "shape_interval": interval, "scale": beta, "var": var, "es": es}


# -- backtests ------------------------------------------------------------------------------------
def coverage_test(breaches: Any, level: float) -> dict[str, float | int | None]:
    """Kupiec's test of how often VaR was broken and Christoffersen's of whether breaks cluster."""
    b = np.asarray(breaches, dtype=bool)
    n, k, p = len(b), int(b.sum()), 1 - level

    def ll(successes: int, total: int, q: float) -> float:
        return (successes * math.log(q) if successes else 0.0) + ((total - successes) * math.log(1 - q) if total > successes else 0.0)

    kupiec = -2 * (ll(k, n, p) - ll(k, n, k / n)) if n else math.nan
    after = [int((b[1:] & (b[:-1] == prev)).sum()) for prev in (False, True)]
    total = [int((b[:-1] == prev).sum()) for prev in (False, True)]
    cluster = None
    if k >= 5 and min(total) > 0:  # with fewer breaks there is nothing to see clustering in
        pooled = sum(after) / sum(total)
        cluster = -2 * (ll(sum(after), sum(total), pooled) - sum(ll(a, t, a / t) for a, t in zip(after, total)))
    return {"n": n, "breaches": k, "expected": n * p, "p_coverage": float(stats.chi2.sf(kupiec, 1)) if n else None,
            "p_independence": None if cluster is None else float(stats.chi2.sf(max(cluster, 0.0), 1))}


def shortfall_test(returns: Any, var: Any, es: Any, level: float, *, reps: int = 4000, seed: int = 0) -> dict[str, float]:
    """Acerbi and Szekely's second test: were losses beyond VaR larger, or more frequent, than ES said?

    Zero is expected and negative is worse than forecast. The p-value resamples tails with the
    forecast breach rate and the observed tail shape rescaled to the forecast ES.
    """
    x, v, e = clean(returns), np.asarray(var, dtype=float), np.asarray(es, dtype=float)
    n, p = len(x), 1 - level
    hit = -x > v
    z = 1 - float((-x[hit] / e[hit]).sum()) / (n * p)
    excess = (-x[hit] - v[hit]) / (e[hit] - v[hit])
    if hit.sum() < MIN_TAIL:
        return {"z": z, "p": None, "breaches": int(hit.sum())}
    rng = np.random.default_rng(seed)
    shape = excess / excess.mean()  # mean one: exactly the forecast ES
    draws = np.empty(reps)
    for i in range(reps):
        h = np.flatnonzero(rng.random(n) < p)
        draws[i] = 1 - float(((v[h] + rng.choice(shape, len(h)) * (e[h] - v[h])) / e[h]).sum()) / (n * p)
    return {"z": z, "p": float((1 + (draws <= z).sum()) / (reps + 1)), "breaches": int(hit.sum())}


def filtered(returns: Any, window: int = 1000, level: float = 0.975, decay: float = 0.94) -> dict[str, np.ndarray]:
    """One-day-ahead filtered historical simulation: past shocks in units of their own day's volatility,
    rescaled to the volatility known at the close. Entry t uses returns before t only."""
    x = clean(returns)
    v = np.empty(len(x))  # v[t] is the variance forecast for day t, made at t-1
    v[0] = float(np.mean(x[:22] ** 2))
    for t in range(1, len(x)):
        v[t] = decay * v[t - 1] + (1 - decay) * x[t - 1] ** 2
    sd = np.sqrt(v)
    shocks = x / sd
    var, es = np.full(len(x), np.nan), np.full(len(x), np.nan)
    first = window + 22  # the start-up value of v reads the first 22 returns
    for t in range(first, len(x)):
        h = historical(shocks[t - window: t], level)
        if h["var"] is not None:
            var[t], es[t] = h["var"] * sd[t], h["es"] * sd[t]
    return {"var": var, "es": es, "sd": sd}
