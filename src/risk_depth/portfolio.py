"""Drawdowns, joint tails, factor and liquidity risk, and contagion for a portfolio."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from scipy import optimize, special, stats

from .tails import clean


def max_drawdown(log_returns: np.ndarray) -> np.ndarray:
    """Largest peak-to-trough loss along the last axis, as a decimal of the peak; the start is a peak."""
    path = np.cumsum(log_returns, axis=-1)
    path = np.concatenate([np.zeros((*path.shape[:-1], 1)), path], axis=-1)
    return 1 - np.exp((path - np.maximum.accumulate(path, axis=-1)).min(axis=-1))


def drawdown_probability(log_returns: Any, horizon: int, losses: tuple[float, ...], *, block: int = 20, reps: int = 10_000,
                         seed: int = 0) -> dict[str, Any]:
    """P(drawdown of at least each loss within ``horizon`` sessions), by stationary block bootstrap.

    It assumes that the future is made of blocks like the past ones. ``se`` is simulation error only.
    """
    x = clean(log_returns)
    if len(x) < 10 * block or horizon < 1:
        return {"probabilities": None, "reason": f"needs at least {10 * block} returns"}
    rng = np.random.default_rng(seed)
    deepest = np.empty(reps)
    for a in range(0, reps, 1000):
        m = min(1000, reps - a)
        jump = rng.random((m, horizon)) < 1 / block
        jump[:, 0] = True
        start = rng.integers(0, len(x), (m, horizon))
        at = np.maximum.accumulate(np.where(jump, np.arange(horizon), 0), axis=1)
        idx = (np.take_along_axis(start, at, axis=1) + np.arange(horizon) - at) % len(x)
        deepest[a: a + m] = max_drawdown(x[idx])
    out = []
    for loss in losses:
        p = float((deepest >= loss).mean())
        out.append({"loss": loss, "p": p, "se": math.sqrt(p * (1 - p) / reps)})
    return {"probabilities": out, "median": float(np.median(deepest)), "horizon": horizon, "block": block, "reps": reps}


# -- joint tails ----------------------------------------------------------------------------------
def _t_copula_ll(z: np.ndarray, corr: np.ndarray, nu: float) -> float:
    k = z.shape[1]
    chol = np.linalg.cholesky(corr)
    q = (np.linalg.solve(chol, z.T) ** 2).sum(axis=0)
    joint = (special.gammaln((nu + k) / 2) - special.gammaln(nu / 2) - k / 2 * math.log(nu * math.pi)
             - np.log(np.diag(chol)).sum() - (nu + k) / 2 * np.log1p(q / nu))
    return float((joint - stats.t.logpdf(z, nu).sum(axis=1)).sum())


def copula(returns: Any) -> dict[str, Any]:
    """Gaussian against Student t dependence, whatever the margins look like.

    Correlations come from Kendall's tau; only the t copula's degrees of freedom are then fitted. A
    Gaussian copula says joint crashes vanish in the limit. ``tail_dependence`` is the chance, under
    the t copula, that one asset crashes given that another does.
    """
    x = np.asarray(returns, dtype=float)
    if x.ndim != 2 or x.shape[1] < 2 or not np.isfinite(x).all():
        raise ValueError("returns must be a complete (sessions, assets) table with two or more assets")
    n, k = x.shape
    u = stats.rankdata(x, axis=0) / (n + 1)
    corr = np.eye(k)
    for i in range(k):
        for j in range(i):
            corr[i, j] = corr[j, i] = math.sin(math.pi / 2 * stats.kendalltau(x[:, i], x[:, j]).statistic)
    w, vectors = np.linalg.eigh(corr)
    if w.min() < 1e-6:  # pairwise estimates need not form a correlation matrix
        corr = vectors @ np.diag(np.maximum(w, 1e-6)) @ vectors.T
        corr /= np.sqrt(np.outer(np.diag(corr), np.diag(corr)))
    g = stats.norm.ppf(u)
    sign, logdet = np.linalg.slogdet(corr)
    gaussian = float(-0.5 * n * logdet - 0.5 * ((g @ (np.linalg.inv(corr) - np.eye(k))) * g).sum())
    fit = optimize.minimize_scalar(lambda s: -_t_copula_ll(stats.t.ppf(u, 1 / s), corr, 1 / s), bounds=(0.005, 0.49), method="bounded")
    nu, student = 1 / float(fit.x), -float(fit.fun)
    tail = 2 * stats.t.cdf(-np.sqrt((nu + 1) * (1 - corr) / (1 + corr + 1e-15)), nu + 1)
    pairs = np.tril_indices(k, -1)
    return {"correlation": corr, "nu": nu, "loglik_gaussian": gaussian, "loglik_t": student, "delta_bic": 2 * (gaussian - student) + math.log(n),
            "tail_dependence": tail, "mean_tail_dependence": float(tail[pairs].mean()), "n": n}


# -- factors, liquidity, contagion ----------------------------------------------------------------
def factor_split(asset_returns: Any, weights: Any, factors: Any) -> dict[str, Any]:
    """Portfolio variance split into the part its factor exposures explain and the rest. Parts add up."""
    x, w, f = np.asarray(asset_returns, dtype=float), np.asarray(weights, dtype=float), np.asarray(factors, dtype=float)
    f = f[:, None] if f.ndim == 1 else f
    if x.shape[1] != len(w) or len(x) != len(f) or not (np.isfinite(x).all() and np.isfinite(f).all() and np.isfinite(w).all()):
        raise ValueError("returns, weights and factors must line up and be complete")
    design = np.column_stack([np.ones(len(f)), f])
    beta = np.linalg.lstsq(design, x, rcond=None)[0][1:]
    residual = x - x.mean(axis=0) - (f - f.mean(axis=0)) @ beta
    exposure = beta @ w
    cov_f = np.atleast_2d(np.cov(f.T, ddof=0))
    by_factor = exposure * (cov_f @ exposure)
    specific = float(w @ np.cov(residual.T, ddof=0) @ w)
    total = float(np.var(x @ w))
    marginal = np.cov(x.T, ddof=0) @ w / total
    return {"exposure": exposure, "factor_share": by_factor / total, "specific_share": specific / total, "variance": total,
            "asset_share": w * marginal, "betas": beta.T}


def liquidity_cost(position_value: float, half_spread: float | None, daily_volume_value: float | None, daily_sd: float | None, *,
                   participation: float = 0.10, impact: float = 1.0) -> dict[str, Any]:
    """Days to sell at a share of volume, and the cost: half the spread plus square-root market impact.

    Without a spread, a volume and a volatility there is no estimate: an unknown cost is not a free exit.
    """
    missing = [n for n, v in (("half_spread", half_spread), ("daily_volume_value", daily_volume_value), ("daily_sd", daily_sd))
               if v is None or not math.isfinite(v) or v < 0 or (n == "daily_volume_value" and v == 0)]
    if missing:
        return {"days": None, "cost": None, "cost_share": None, "missing": missing}
    size = abs(position_value)
    days = size / (participation * daily_volume_value)
    # Spread over d days, each day's slice trades at the participation rate.
    share = half_spread + impact * daily_sd * math.sqrt(participation if days > 1 else size / daily_volume_value)
    return {"days": days, "cost": size * share, "cost_share": share, "missing": []}


def contagion(links: Any, shock: Any, *, rounds: int = 50) -> dict[str, Any]:
    """Losses passed along a network: ``links[i, j]`` is the share of i's loss that reaches j.

    Each node passes on only new losses and cannot lose more than everything.
    """
    a, hit = np.asarray(links, dtype=float), np.asarray(shock, dtype=float)
    if a.shape != (len(hit), len(hit)) or not (np.isfinite(a).all() and (a >= 0).all() and ((hit >= 0) & (hit <= 1)).all()):
        raise ValueError("links must be a square non-negative matrix and shocks lie in [0, 1]")
    loss, fresh, used = hit.copy(), hit.copy(), 0
    for used in range(1, rounds + 1):
        new = np.minimum(1.0, loss + fresh @ a)
        fresh, loss = new - loss, new
        if fresh.max(initial=0.0) < 1e-9:
            break
    return {"loss": loss, "added": loss - hit, "rounds": used, "settled": bool(fresh.max(initial=0.0) < 1e-9)}
