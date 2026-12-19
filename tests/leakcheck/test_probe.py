import numpy as np
import pytest

from src.dynamics_d05 import contenders, spec
from src.dynamics_d05.runner import synthetic_returns
from src.dynamics_d05.target import forward_variance
from src.leakcheck import probe_lookahead

X = np.random.default_rng(0).normal(0, 0.01, 300)
AT = 200


@pytest.mark.parametrize("leak,ahead", [
    (lambda x: x[: AT + 1].sum() + x[AT + 3], [3, 3]),  # one stray index
    (lambda x: x[AT - 2: AT + 3].mean(), [1, 2]),  # a centred window
    (lambda x: (x[: AT + 1] / np.abs(x).max())[-1], None),  # scaled by a full-sample maximum
    (lambda x: (x[: AT + 1] - x.mean())[-1], [1, 99]),  # demeaned with the full sample
])
def test_known_leaks_are_caught_and_located(leak, ahead):
    r = probe_lookahead(leak, X, AT)
    assert r["verdict"] == "LEAK" and r["moved"] >= 1
    if ahead:
        assert r["rows_ahead"] == ahead


def test_one_kind_of_change_is_not_enough():
    """The full-sample spread does not move when the future is only reordered."""
    r = probe_lookahead(lambda x: x[: AT + 1].sum() + x.std(), X, AT, tol=1e-12)
    assert r["verdict"] == "LEAK" and "permute" not in r["modes_that_moved_it"]


def test_an_honest_function_passes_but_is_not_proved():
    r = probe_lookahead(lambda x: np.convolve(x[: AT + 1], np.ones(5) / 5)[: AT + 1], X, AT)
    assert r["verdict"] == "NO_LEAK_FOUND" and r["trials"] == 8 and r["rows_ahead"] is None


def test_a_random_function_is_not_judged():
    rng = np.random.default_rng(1)
    assert probe_lookahead(lambda x: x[AT] + rng.normal(), X, AT)["verdict"] == "NOT_REPEATABLE"


def test_a_leak_that_truncation_misses():
    """It looks ahead only when the row is there, so running it on a shorter series shows nothing."""
    def sneaky(x):
        return x[AT] if len(x) <= AT + 1 else x[AT + 1]

    assert sneaky(X[: AT + 1]) == X[AT]
    assert probe_lookahead(sneaky, X, AT)["rows_ahead"] == [1, 1]


def test_refusals():
    with pytest.raises(ValueError, match="two rows"):
        probe_lookahead(np.sum, X, len(X) - 2)
    with pytest.raises(ValueError, match="no trial"):
        probe_lookahead(np.sum, np.zeros(10), 5, trials=1)


@pytest.mark.parametrize("family", ["naive", "har", "garch", "heston", "hawkes", "ou", "sindy", "lightgbm"])
def test_no_d05_contender_reads_past_the_origin(family):
    """Fit once on the past, then change everything after the forecast origin."""
    r = synthetic_returns(900)
    model = contenders.build(family, spec.grid_configs(family)[0])
    origins = np.arange(300, 560)
    model.fit(r[:600], origins, forward_variance(r)[origins])
    at = 700
    out = probe_lookahead(lambda x: model.predict(x, np.array([650, at])), r, at, trials=4)
    assert out["verdict"] == "NO_LEAK_FOUND", (family, out)


def test_no_signal_feature_reads_a_later_session():
    import pandas as pd

    from src.ml.signal_features import create_signal_research_features

    days = pd.bdate_range("2022-01-03", periods=420)

    def features(x):
        close = 100 * np.exp(np.cumsum(x[:, 0]))
        frame = pd.DataFrame({"Date": days, "Open": close * 0.999, "High": close * 1.01, "Low": close * 0.99,
                              "Close": close, "Volume": 1e6 * np.exp(x[:, 1])})
        out = create_signal_research_features(frame)
        numeric = out.select_dtypes("number").columns
        targets = [c for c in numeric if "target" in c or "future" in c or "forward" in c]
        return out[numeric.difference(targets)].to_numpy(float)[: 341]

    x = np.random.default_rng(2).normal(0, [0.01, 0.2], (420, 2))
    r = probe_lookahead(features, x, 340, trials=4, tol=1e-9)
    assert r["verdict"] == "NO_LEAK_FOUND", r
