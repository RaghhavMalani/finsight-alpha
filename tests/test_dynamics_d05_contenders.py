"""Every preregistered contender fits and forecasts on SYNTHETIC series, causally."""

from __future__ import annotations

import numpy as np
import pytest

from src.dynamics_d05 import spec
from src.dynamics_d05.contenders import build
from src.dynamics_d05.runner import run_fold, synthetic_returns
from src.dynamics_d05.splits import make_plan
from src.dynamics_d05.target import forward_variance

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


@pytest.mark.parametrize("family", sorted(spec.GRIDS))
def test_run_fold_scores_each_family(family):
    config = spec.grid_configs(family)[0]
    out = run_fold(R[: PLAN.dev_last_return_index + 1], FOLD, family, config)
    assert out["status"] == "OK", out.get("error")
    assert np.all(out["lo"] <= out["f"]) and np.all(out["f"] <= out["hi"])
    assert out["cpu_seconds"] >= 0
