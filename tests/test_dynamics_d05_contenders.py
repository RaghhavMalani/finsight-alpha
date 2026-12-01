"""Every preregistered contender fits and forecasts on SYNTHETIC series, causally."""

from __future__ import annotations

import numpy as np
import pytest

from src.dynamics_d05 import spec
from src.dynamics_d05.contenders import build
from src.dynamics_d05.runner import run_fold, synthetic_returns
from src.dynamics_d05.splits import make_plan
from src.dynamics_d05.target import forward_variance, trailing_variance

R = synthetic_returns(2400, seed=7)
PLAN = make_plan(2400, initial=700, folds=3, holdout=250)
FOLD = PLAN.folds[0]


@pytest.mark.parametrize("family,config", spec.all_configs(), ids=lambda v: str(v))
def test_contender_fits_forecasts_and_is_causal(family, config):
    r_fit = R[: FOLD.max_label_index + 1]
    model = build(family, config).fit(r_fit, FOLD.train, forward_variance(r_fit)[FOLD.train])
    horizon_end = int(FOLD.test.max()) + 1
    f = model.predict(R[:horizon_end], FOLD.test)
    assert f.shape == FOLD.test.shape and np.all(np.isfinite(f)) and np.all(f > 0)
    # prefix invariance: scrambling returns after an origin cannot change its forecast
    probe = FOLD.test[: len(FOLD.test) // 2]
    cut = int(probe.max()) + 1
    scrambled = R[:horizon_end].copy()
    scrambled[cut:] = np.random.default_rng(0).normal(0, 0.05, horizon_end - cut)
    np.testing.assert_allclose(model.predict(scrambled, probe), model.predict(R[:horizon_end], probe), rtol=1e-9)


# ----------------------------------------------------------------------------- theory persistence

def _origins(n):
    return np.arange(259, n - 21)  # every admissible origin: fits use all forward pairs


def _block_process(n_blocks=1200, phi=0.6, seed=1):
    """Log variance AR(1) across 20-session blocks; i.i.d. normal returns within a block."""
    rng = np.random.default_rng(seed)
    lv = np.zeros(n_blocks)
    for k in range(1, n_blocks):
        lv[k] = phi * lv[k - 1] + np.sqrt(1 - phi ** 2) * rng.normal()
    return (rng.normal(0, 1, (n_blocks, 20)) * np.sqrt(1e-4 * np.exp(lv))[:, None]).ravel()


def _population_log_slope():
    """Estimand for the log-state fits: the all-pairs OLS slope of ln y_t on ln RV_trail(t; 20)^2 under
    the block process, from 30,000 independent blocks. Pairs straddle block edges at every offset, so
    this is an offset-average, attenuated relative to phi by within-block chi-square noise."""
    r = _block_process(30_000, seed=99)
    t = np.arange(19, len(r) - 21)
    x = np.log(trailing_variance(r, 20)[t])
    y = np.log(forward_variance(r)[t])
    return float(np.polyfit(x, y, 1)[0])


THEORY_CONFIGS = [("heston", {"proxy": "rv22"}), ("heston", {"proxy": "ewma94"}), ("ou", {"transform": "log"}),
                  ("ou", {"transform": "level"}), ("sindy", {"degree": 2, "threshold": 0.005}),
                  ("sindy", {"degree": 3, "threshold": 0.05}), ("hawkes", {"quantile": 0.9})]


def _fit(family, config, r):
    origins = _origins(len(r))
    return build(family, config).fit(r[: origins[-1] + 21], origins, forward_variance(r)[origins])


@pytest.mark.parametrize("family,config", THEORY_CONFIGS, ids=lambda v: str(v))
def test_theory_persistence_is_zero_on_iid_returns(family, config):
    """No rolling-window artefact on i.i.d. returns. 24,000 returns give about 1,200 independent
    20-session windows, so the HAC SE of the slope is about 0.03; tolerance 0.10 is about 3 SEs."""
    model = _fit(family, config, np.random.default_rng(5).normal(0, 0.01, 24_000))
    assert abs(model.persistence) < 0.10, model.persistence
    if hasattr(model, "persistence_se_hac"):
        assert 0 < model.persistence_se_hac < 0.05, model.persistence_se_hac


@pytest.fixture(scope="module")
def population_log_slope():
    return _population_log_slope()


@pytest.mark.parametrize("offset", [0, 7, 13])
@pytest.mark.parametrize("family,config", THEORY_CONFIGS, ids=lambda v: str(v))
def test_theory_recovers_known_mean_reversion_at_any_grid_offset(family, config, offset, population_log_slope):
    """Block log-variance AR(1), phi = 0.6, sample shifted by `offset` sessions so the fit grid is not
    aligned with the blocks. Log-state OU and SINDy must recover the all-pairs population slope within
    0.08. Level states and the Hawkes branching ratio have no closed form here; they must show clear
    persistence, in (0.25, 0.85)."""
    model = _fit(family, config, _block_process()[offset:])
    if family in ("ou", "sindy") and config.get("transform", "log") == "log":
        assert abs(model.persistence - population_log_slope) < 0.08, (model.persistence, population_log_slope)
    else:
        assert 0.25 < model.persistence < 0.85, model.persistence


@pytest.mark.parametrize("family", sorted(spec.GRIDS))
def test_run_fold_scores_each_family(family):
    config = spec.grid_configs(family)[0]
    out = run_fold(R[: PLAN.dev_last_return_index + 1], FOLD, family, config)
    assert out["status"] == "OK", out.get("error")
    assert np.all(out["lo"] <= out["f"]) and np.all(out["f"] <= out["hi"])
    assert out["cpu_seconds"] >= 0
