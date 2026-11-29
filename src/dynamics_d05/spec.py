"""The frozen D0.5 specification. docs/dynamics-d0-5-preregistration.md mirrors these values.

Changing anything here changes ``spec_sha256`` and breaks the preregistration seal.
"""

from __future__ import annotations

from itertools import product
from typing import Any

from src.truth.contracts import canonical_hash

VERSION = "dynamics-d0.5"
ANNUALIZATION = 252
HORIZON = 20  # sessions in the forward realized-volatility window
WARMUP = 252  # first admissible origin index (sessions of history before it)
PURGE = 20  # >= HORIZON: train label windows end strictly before the test block
EMBARGO = 5  # extra sessions removed on each side of a test block
INITIAL_TRAIN_ORIGINS = 1260
DEV_FOLDS = 8
HOLDOUT_ORIGINS = 504  # most recent admissible origins; opened once
WINDOW_START = "2000-01-01"
CALIBRATION_ORIGINS = 252  # last training origins scored by a purged inner fit (interval residuals)
GBT_SMEAR_BLOCKS = 5  # purged out-of-fold blocks for the LightGBM log-scale smearing factor
NOMINAL_COVERAGE = 0.80  # central interval from the 10% and 90% inner-calibration log-residual quantiles
INTERVAL_QUANTILES = (0.10, 0.90)
MCS_ALPHA = 0.10
MCS_METHOD = "R"
SPA_ALPHA = 0.05
BOOTSTRAP = "stationary"
BOOTSTRAP_BLOCK = 20
BOOTSTRAP_REPS = 10_000
SEEDS = {"lightgbm": 50_501, "mcs": 50_502, "spa": 50_503, "synthetic": 50_504}
COMPUTE_BUDGET = {
    "threads": 1,
    "max_cpu_seconds_per_fit": 600,
    "max_total_cpu_hours": 4,
    "on_budget_breach": "record FIT_FAILED for that fold/config; the loss is not imputed",
}
BENCHMARK = ("naive", {"window": 20})
SERIES = ("us_market", "us_hitec", "us_small", "in_market")

# Every model x parameter combination below is one hypothesis per series.
GRIDS: dict[str, dict[str, tuple[Any, ...]]] = {
    "naive": {"window": (5, 20, 60)},
    "har": {"scale": ("level", "log")},
    "garch": {"dist": ("normal", "t")},
    "heston": {"proxy": ("ewma94", "rv22")},
    "hawkes": {"quantile": (0.90, 0.95)},
    "ou": {"transform": ("log", "level")},
    "sindy": {"degree": (2, 3), "threshold": (0.001, 0.01)},
    "lightgbm": {"num_leaves": (7, 31), "n_estimators": (200, 500)},
}
FIXED = {
    "garch": {"mean": "Zero", "p": 1, "q": 1, "scale": 100.0, "forecast": "analytic"},
    "heston": {"estimator": "Euler quasi-likelihood weighted least squares", "dt_years": 1 / 252},
    "hawkes": {"estimator": "src.dynamics.hawkes_identifiability.fit_exponential_hawkes", "time_unit": "session"},
    "ou": {"state": "trailing 20-session variance", "dt": 1, "estimator": "src.dynamics.ou_theory likelihood"},
    "sindy": {"state": "standardized log trailing 20-session variance", "library": "polynomial", "optimizer": "STLSQ", "model": "discrete-time map z_{t+1} = Theta(z_t) xi", "iteration": "20 map steps, clipped to training range +/- 0.5"},
    "lightgbm": {"learning_rate": 0.03, "min_child_samples": 50, "subsample": 1.0, "colsample_bytree": 1.0, "objective": "l2 on log target variance", "deterministic": True, "n_jobs": 1},
    "har": {"features": "RV_d, RV_w (5), RV_m (22) on the variance scale", "estimator": "OLS"},
}


def grid_configs(family: str) -> list[dict[str, Any]]:
    keys = sorted(GRIDS[family])
    return [dict(zip(keys, values)) for values in product(*(GRIDS[family][k] for k in keys))]


def config_id(family: str, config: dict[str, Any]) -> str:
    return family + "[" + ",".join(f"{k}={config[k]}" for k in sorted(config)) + "]"


def all_configs() -> list[tuple[str, dict[str, Any]]]:
    return [(family, cfg) for family in GRIDS for cfg in grid_configs(family)]


def spec_payload() -> dict[str, Any]:
    return {
        "version": VERSION,
        "annualization": ANNUALIZATION,
        "horizon": HORIZON,
        "warmup": WARMUP,
        "purge": PURGE,
        "embargo": EMBARGO,
        "initial_train_origins": INITIAL_TRAIN_ORIGINS,
        "calibration_origins": CALIBRATION_ORIGINS,
        "gbt_smear_blocks": GBT_SMEAR_BLOCKS,
        "dev_folds": DEV_FOLDS,
        "holdout_origins": HOLDOUT_ORIGINS,
        "window_start": WINDOW_START,
        "nominal_coverage": NOMINAL_COVERAGE,
        "interval_quantiles": list(INTERVAL_QUANTILES),
        "mcs": {"alpha": MCS_ALPHA, "method": MCS_METHOD},
        "spa_alpha": SPA_ALPHA,
        "bootstrap": {"kind": BOOTSTRAP, "block": BOOTSTRAP_BLOCK, "reps": BOOTSTRAP_REPS},
        "seeds": SEEDS,
        "compute_budget": COMPUTE_BUDGET,
        "benchmark": [BENCHMARK[0], BENCHMARK[1]],
        "series": list(SERIES),
        "grids": {f: {k: list(v) for k, v in g.items()} for f, g in GRIDS.items()},
        "fixed": FIXED,
    }


def spec_sha256() -> str:
    return canonical_hash(spec_payload())
