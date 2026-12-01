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
CALIBRATION_ORIGINS = 252  # last training origins scored by a purged inner fit (~12 independent windows)
GBT_SMEAR_BLOCKS = 5  # purged out-of-fold blocks for the LightGBM log-scale smearing factor
NOMINAL_COVERAGE = 0.80  # central interval from the 10% and 90% inner-calibration log-residual quantiles
INTERVAL_QUANTILES = (0.10, 0.90)
COVERAGE_CI = 0.90  # stationary-bootstrap percentile CI of holdout coverage (block BOOTSTRAP_BLOCK)
MCS_ALPHA = 0.10
MCS_METHOD = "R"
SPA_ALPHA = 0.05
MULTIPLICITY = "Holm across published series (SPA consistent p and benchmark MCS p)"
BOOTSTRAP = "stationary"
BOOTSTRAP_BLOCK = 60  # mean block, fixed a priori: target overlap (20) plus volatility clustering
SENSITIVITY_BLOCKS = (20, 60, 120)  # reported, never decisive
BOOTSTRAP_REPS = 10_000
STABLE_MIN_FOLDS = 6  # of DEV_FOLDS; same folds that selected the finalist
SEEDS = {"lightgbm": 50_501, "mcs": 50_502, "spa": 50_503, "synthetic": 50_504, "coverage": 50_505}
COMPUTE_BUDGET = {
    "threads": 1,
    "max_cpu_seconds_per_fit": 600,
    "max_total_cpu_hours": 6,
    "on_budget_breach": "record FIT_FAILED for that fold/config; the loss is not imputed",
}
BENCHMARK = ("naive", {"window": 20})
SERIES = ("us_market", "in_market")  # published, licensed proxies
LOCAL_ONLY_SERIES = (  # replication only; licence unclear; never published
    "local:yf_spy", "local:yf_qqq", "local:yf_iwm", "local:yf_nsei", "local:fr_hitec", "local:fr_small",
)
THEORY = ("heston", "hawkes", "ou", "sindy")
PROSPECTIVE = {
    "origins": "every admissible origin dated after the 2026-11-29 capture, through 2027-11-30",
    "vintages": {
        "us_market": "first Kenneth R. French daily FF3 file whose last session is >= 2027-12-31 (expected about 2028-02)",
        "in_market": "first IIMA daily file whose last session is >= 2027-12-31 (expected vintage label 2027-12; the "
                     "2025-12 file was the latest on 2026-11-29, so scoring is not expected before late 2028)",
    },
    "scoring_date": "the capture date of the qualifying vintage, per series; India may be scored after the US",
    "models": "stage-2 holdout finalists and benchmark, parameters frozen at stage 2 (no refit)",
    "metrics": "same as holdout; Holm across published series; block 60",
    "status": "registered now; scored later in a separate versioned artifact, not part of stage 2",
}

# Every model x parameter combination below is one hypothesis per series.
GRIDS: dict[str, dict[str, tuple[Any, ...]]] = {
    "naive": {"window": (5, 20, 60)},
    "har": {"scale": ("level", "log")},
    "garch": {"dist": ("normal", "t")},
    "heston": {"proxy": ("ewma94", "rv22")},
    "hawkes": {"quantile": (0.90, 0.95)},
    "ou": {"transform": ("log", "level")},
    "sindy": {"degree": (2, 3), "threshold": (0.005, 0.05)},
    "lightgbm": {"num_leaves": (7, 31), "n_estimators": (200, 500)},
}
TRANSITION = "all forward (x_t, x_{t+20}) pairs, one per training origin; HAC (Newey-West, 20 lags) for any SE"
FIXED = {
    "naive": {"name": "naive persistence of trailing variance"},
    "garch": {"mean": "Zero", "p": 1, "q": 1, "scale": 100.0, "forecast": "analytic"},
    "heston": {"name": "Heston/CIR integrated-variance mean", "fit": TRANSITION,
               "estimator": "WLS (weights 1/v) of y_t on v_t; slope = (1-exp(-kappa tau))/(kappa tau)",
               "tau_years": 20 / 252, "xi": "not estimated (does not enter the mean forecast)"},
    "hawkes": {"estimator": "src.dynamics.hawkes_identifiability.fit_exponential_hawkes", "time_unit": "session"},
    "ou": {"name": "OU on 20-session-sampled trailing variance", "state": "trailing 20-session variance",
           "fit": TRANSITION, "dt": 20, "estimator": "src.dynamics.ou_theory likelihood"},
    "sindy": {"name": "SINDy-selected sparse polynomial 20-session map; may reduce to linear AR(1)",
              "state": "standardized log trailing 20-session variance", "library": "polynomial",
              "optimizer": "STLSQ", "fit": TRANSITION, "model": "z_{t+20} = Theta(z_t) xi (one map step)"},
    "lightgbm": {"learning_rate": 0.03, "min_child_samples": 50, "subsample": 1.0, "colsample_bytree": 1.0,
                 "objective": "l2 on log target variance", "deterministic": True, "n_jobs": 1},
    "har": {"name": "HAR on daily squared returns (not intraday RV)",
            "features": "RV_d, RV_w (5), RV_m (22) on the variance scale", "estimator": "OLS"},
}
LIBRARIES = ("arch", "lightgbm", "pysindy", "numpy", "scipy", "pandas")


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
        "coverage_ci": COVERAGE_CI,
        "mcs": {"alpha": MCS_ALPHA, "method": MCS_METHOD},
        "spa_alpha": SPA_ALPHA,
        "multiplicity": MULTIPLICITY,
        "bootstrap": {"kind": BOOTSTRAP, "block": BOOTSTRAP_BLOCK, "sensitivity_blocks": list(SENSITIVITY_BLOCKS),
                      "reps": BOOTSTRAP_REPS},
        "stable_min_folds": STABLE_MIN_FOLDS,
        "seeds": SEEDS,
        "compute_budget": COMPUTE_BUDGET,
        "benchmark": [BENCHMARK[0], BENCHMARK[1]],
        "series": list(SERIES),
        "local_only_series": list(LOCAL_ONLY_SERIES),
        "theory": list(THEORY),
        "prospective": PROSPECTIVE,
        "grids": {f: {k: list(v) for k, v in g.items()} for f, g in GRIDS.items()},
        "fixed": FIXED,
        "libraries": list(LIBRARIES),
    }


def spec_sha256() -> str:
    return canonical_hash(spec_payload())
