"""Target and causal features.

r_t = ln(1 + R_t), R_t the daily simple total return (decimal).
Target at origin t (after the close of session t):
    RV_fwd(t) = sqrt( (252 / 20) * sum_{i=1..20} r_{t+i}^2 )      annualized volatility, decimal
    y_t       = RV_fwd(t)^2                                        annualized variance (QLIKE scale)
Trailing:  RV_trail(t; w) = sqrt( (252 / w) * sum_{i=0..w-1} r_{t-i}^2 ), so RV_fwd(t) = RV_trail(t + 20; 20).
Feature cutoff: every feature at origin t uses r_0..r_t only.
"""

from __future__ import annotations

import numpy as np

from .spec import ANNUALIZATION, HORIZON, WARMUP


def trailing_variance(r: np.ndarray, window: int) -> np.ndarray:
    """Annualized trailing variance; NaN until ``window`` returns exist."""
    sq = np.square(np.asarray(r, dtype=float))
    csum = np.concatenate(([0.0], np.cumsum(sq)))
    out = np.full(len(sq), np.nan)
    if len(sq) >= window:
        out[window - 1:] = (csum[window:] - csum[:-window]) * ANNUALIZATION / window
    return out


def forward_variance(r: np.ndarray, horizon: int = HORIZON) -> np.ndarray:
    """y_t for every t; NaN where t + horizon is beyond the sample."""
    trail = trailing_variance(r, horizon)
    out = np.full(len(r), np.nan)
    out[: len(r) - horizon] = trail[horizon:]
    return out


def forward_vol(r: np.ndarray, horizon: int = HORIZON) -> np.ndarray:
    return np.sqrt(forward_variance(r, horizon))


def admissible_origins(n_returns: int, horizon: int = HORIZON, warmup: int = WARMUP) -> np.ndarray:
    return np.arange(warmup, n_returns - horizon)


def ewma_variance(r: np.ndarray, lam: float = 0.94, seed_window: int = 22) -> np.ndarray:
    sq = np.square(np.asarray(r, dtype=float)) * ANNUALIZATION
    out = np.empty(len(sq))
    out[0] = sq[: seed_window].mean()
    for i in range(1, len(sq)):
        out[i] = lam * out[i - 1] + (1 - lam) * sq[i]
    return out


def har_features(r: np.ndarray) -> np.ndarray:
    """[RV_d, RV_w, RV_m] on the annualized variance scale (Corsi 2009 lags 1, 5, 22)."""
    return np.column_stack([trailing_variance(r, 1), trailing_variance(r, 5), trailing_variance(r, 22)])


def gbt_features(r: np.ndarray) -> np.ndarray:
    r = np.asarray(r, dtype=float)
    eps = 1e-8
    cols = [np.log(trailing_variance(r, w) + eps) for w in (1, 5, 22, 60, 120)]
    neg = np.where(r < 0, r, 0.0)
    five = np.concatenate((np.full(4, np.nan), np.convolve(r, np.ones(5), "valid")))
    return np.column_stack(cols + [r, np.log(ANNUALIZATION * neg ** 2 + eps), five])
