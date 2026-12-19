"""D2: industry spins, Ising couplings, and whether susceptibility rises before broad risk-off sessions."""

from __future__ import annotations

from typing import Any

import numpy as np
from scipy import optimize, stats

from src.verifier_network.stats import diebold_mariano

from . import spec


def trailing(x: np.ndarray, window: int, how: str) -> np.ndarray:
    """Mean or standard deviation over the ``window`` rows that end at each row; NaN before that."""
    c = np.cumsum(np.vstack([np.zeros((1, *x.shape[1:])), x]), axis=0)
    out = np.full(x.shape, np.nan)
    mean = (c[window:] - c[:-window]) / window
    if how == "mean":
        out[window - 1:] = mean
        return out
    c2 = np.cumsum(np.vstack([np.zeros((1, *x.shape[1:])), x ** 2]), axis=0)
    out[window - 1:] = np.sqrt(np.maximum((c2[window:] - c2[:-window]) / window - mean ** 2, 0) * window / (window - 1))
    return out


def market_adjusted(industries: np.ndarray, market: np.ndarray) -> np.ndarray:
    """Return minus alpha minus beta times the market, with both estimated on the sessions before it."""
    w, m = spec.BETA_WINDOW, market[:, None]
    mm, mx = trailing(m, w, "mean"), trailing(industries, w, "mean")
    cov = trailing(industries * m, w, "mean") - mx * mm
    beta = cov / (trailing(m ** 2, w, "mean") - mm ** 2)
    alpha = mx - beta * mm
    out = np.full(industries.shape, np.nan)
    out[1:] = industries[1:] - alpha[:-1] - beta[:-1] * m[1:]
    return out


def fit_couplings(s: np.ndarray) -> np.ndarray:
    """Symmetric Ising couplings by L2-penalised pseudo-likelihood: P(s_i | rest) = sigmoid(2 s_i (h_i + J_i . s))."""
    n, k = s.shape
    J = np.zeros((k, k))
    for i in range(k):
        X = np.column_stack([np.ones(n), np.delete(s, i, axis=1)])
        y = s[:, i]

        def loss(q, X=X, y=y):
            z = -2 * y * (X @ q)
            p = 1 / (1 + np.exp(-z))
            return (np.logaddexp(0, z).mean() + spec.COUPLING_L2 * (q[1:] @ q[1:]),
                    -2 * (X * (y * p)[:, None]).mean(axis=0) + 2 * spec.COUPLING_L2 * np.r_[0.0, q[1:]])

        J[i, np.arange(k) != i] = optimize.minimize(loss, np.zeros(k), jac=True, method="L-BFGS-B").x[1:]
    return (J + J.T) / 2


def order_parameters(industries: np.ndarray, market: np.ndarray) -> dict[str, np.ndarray]:
    n, k = industries.shape
    e = market_adjusted(industries, market)
    ok = np.isfinite(e).all(axis=1)
    first = int(np.argmax(ok))
    s = np.where(e > 0, 1.0, -1.0)
    m = np.where(ok, s.mean(axis=1), np.nan)
    tail = m[first:, None]
    sd = trailing(tail, spec.CHI_WINDOW, "sd")[:, 0]
    pad = np.full(first, np.nan)
    chi = k * sd ** 2 * (spec.CHI_WINDOW - 1) / spec.CHI_WINDOW  # population variance
    coupling = np.full(n, np.nan)
    upper = np.triu_indices(k, 1)
    last = None
    for t in range(first + spec.COUPLING_WINDOW - 1, n):
        if last is None or (t - first - spec.COUPLING_WINDOW + 1) % spec.COUPLING_EVERY == 0:
            last = float(fit_couplings(s[t - spec.COUPLING_WINDOW + 1: t + 1])[upper].mean())
        coupling[t] = last
    return {"m": m, "chi": np.r_[pad, chi], "coupling": coupling,
            "abs_m": np.r_[pad, trailing(np.abs(tail), spec.CHI_WINDOW, "mean")[:, 0]], "spins": np.where(ok[:, None], s, np.nan)}


def risk_off(industries: np.ndarray) -> np.ndarray:
    sd = trailing(industries, spec.SD_WINDOW, "sd")
    falls = np.zeros(industries.shape, dtype=bool)
    falls[1:] = industries[1:] < -spec.EVENT_SD * sd[:-1]  # NaN compares false
    return falls.sum(axis=1) >= spec.EVENT_BREADTH


def outcome(event: np.ndarray, h: int = spec.EVENT_HORIZON) -> np.ndarray:
    """1 if an event falls in t+1..t+h, NaN where that window is not complete."""
    c = np.r_[0, np.cumsum(event)]
    out = np.full(len(event), np.nan)
    t = np.arange(len(event) - h)
    out[t] = (c[t + h + 1] - c[t + 1]) > 0
    return out


def clusters(event: np.ndarray, gap: int = spec.EVENT_HORIZON) -> int:
    days = np.flatnonzero(event)
    return int(len(days) > 0) + int((np.diff(days) > gap).sum())


def _logit(X: np.ndarray, y: np.ndarray) -> np.ndarray:
    def loss(q):
        z = X @ q
        p = 1 / (1 + np.exp(-z))
        return float((np.logaddexp(0, z) - y * z).mean()), X.T @ (p - y) / len(y)

    return optimize.minimize(loss, np.zeros(X.shape[1]), jac=True, method="L-BFGS-B").x


def holm(p: dict[str, float]) -> dict[str, float]:
    out, worst = {}, 0.0
    for rank, (k, v) in enumerate(sorted(p.items(), key=lambda kv: kv[1])):
        worst = max(worst, min(1.0, v * (len(p) - rank)))
        out[k] = worst
    return out


def run_test(industries: np.ndarray, market: np.ndarray) -> dict[str, Any]:
    op, event = order_parameters(industries, market), risk_off(industries)
    y = outcome(event)
    vol = {w: np.log(trailing(market[:, None], w, "sd")[:, 0]) for w in (20, 60)}
    with np.errstate(divide="ignore"):
        predictors = {"log_chi": np.log(op["chi"]), "coupling": op["coupling"], "abs_m": op["abs_m"]}
    columns = np.column_stack([vol[20], vol[60], *predictors.values()])
    usable = np.flatnonzero(np.isfinite(columns).all(axis=1) & np.isfinite(y))
    cut = int(len(usable) * spec.DEVELOPMENT_SHARE)
    dev = usable[:cut]
    test = usable[cut:][usable[cut:] > dev[-1] + spec.EVENT_HORIZON]
    mean, sd = columns[dev].mean(axis=0), columns[dev].std(axis=0)
    Z = np.column_stack([np.ones(len(columns)), (columns - mean) / sd])

    def losses(cols):
        q = _logit(Z[np.ix_(dev, cols)], y[dev])
        z = Z[np.ix_(test, cols)] @ q
        return np.logaddexp(0, z) - y[test] * z, q

    base, _ = losses([0, 1, 2])
    n_clusters = clusters(event[test[0] + 1: test[-1] + spec.EVENT_HORIZON + 1])
    rows = {}
    for j, name in enumerate(predictors):
        loss, q = losses([0, 1, 2, 3 + j])
        dm = diebold_mariano(loss, base, spec.LOG_LOSS_LAGS + 1)
        rows[name] = {"coefficient": float(q[-1]), "log_loss": float(loss.mean()), "stat": dm["stat"], "p": dm["p"], "lags": dm["lags"]}
    adjusted = holm({k: v["p"] for k, v in rows.items()})
    for k, v in rows.items():
        v["p_holm"] = adjusted[k]
        v["label"] = ("TOO_FEW_EVENTS" if n_clusters < spec.MIN_CLUSTERS else
                      "RISES_BEFORE_RISK_OFF" if v["p_holm"] <= spec.ALPHA and v["coefficient"] > 0 else "NO_EVIDENCE")
    rate = float(y[dev].mean())
    constant = float(-(y[test] * np.log(rate) + (1 - y[test]) * np.log(1 - rate)).mean())
    return {"order_parameters": op, "event": event, "dev": dev, "test": test,
            "result": {"predictors": rows, "baseline_log_loss": float(base.mean()), "constant_rate_log_loss": constant,
                       "n_development": len(dev), "n_test": len(test), "events_total": int(event.sum()),
                       "event_clusters_in_test": n_clusters, "development_rate": rate, "test_rate": float(y[test].mean())}}


__all__ = ["clusters", "fit_couplings", "holm", "market_adjusted", "order_parameters", "outcome", "risk_off", "run_test", "stats", "trailing"]
