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
    (lambda x: x[AT + 40], [40, 40]),  # one far row
    (lambda x: x[AT + 1: AT + 51].mean(), [1, 50]),  # the whole label window
])
def test_known_leaks_are_caught_and_located(leak, ahead):
    r = probe_lookahead(leak, X, AT)
    assert r["verdict"] == "LEAK" and r["moved"] >= 1
    if ahead:
        assert r["rows_ahead"] == ahead and r["every_row_tried"]
    assert r["modes_tried"] == ["amplify", "constant", "flip", "permute"]


PEAK = np.r_[X[: AT + 1], 0.05, X[AT + 2:]]  # the largest future value comes first


@pytest.mark.parametrize("only,leak", [
    ("permute", lambda f: np.abs(f).argmax()),
    ("flip", lambda f: np.sign(f[np.abs(f).argmax()])),
    ("amplify", lambda f: 0.1 < np.abs(f).max() < 0.5),
    ("constant", lambda f: len(np.unique(f)) == 1),
])
def test_each_kind_of_change_finds_a_leak_the_others_miss(only, leak):
    r = probe_lookahead(lambda x: x[AT] + leak(x[AT + 1:]), PEAK, AT)
    assert r["verdict"] == "LEAK" and r["modes_that_moved_it"] == [only]


def test_every_column_and_missing_answers_count():
    two = np.column_stack([X, X[::-1]])
    r = probe_lookahead(lambda x: x[AT + 2, 1], two, AT)
    assert r["verdict"] == "LEAK" and r["rows_ahead"] == [2, 2]
    r = probe_lookahead(lambda x: np.nan if np.ptp(x[AT + 1:]) == 0 else 1.0, X, AT)  # an answer that vanishes
    assert r["verdict"] == "LEAK" and r["largest_change"] is None
    r = probe_lookahead(lambda x: [np.nan, x[AT]], X, AT)  # an answer missing both times
    assert r["verdict"] == "NO_LEAK_FOUND"
    r = probe_lookahead(lambda x: x[AT] + (x[AT + 1:] < 0).any() * 7.0, np.abs(X), AT)
    assert r["largest_change"] == pytest.approx(7)


def test_rounding_is_not_a_leak_but_is_reported():
    def causal(x):  # a trailing mean through an FFT of the whole series
        n = 2 * len(x)
        return np.fft.irfft(np.fft.rfft(x, n) * np.fft.rfft(np.ones(5) / 5, n), n)[: AT + 1]

    r = probe_lookahead(causal, X, AT)
    assert r["verdict"] == "ONLY_ROUNDING" and 0 < r["rounding_change"] < 1e-14
    quiet = np.r_[np.zeros(AT + 1), X[AT + 1:]]  # an honest answer of exactly zero, with the same noise
    assert probe_lookahead(causal, quiet, AT)["verdict"] == "ONLY_ROUNDING"
    assert probe_lookahead(causal, X, AT, tol=0.0)["verdict"] == "LEAK"
    nudge = probe_lookahead(lambda x: x[AT] * (1 + 1e-9 * (x[AT + 1] != X[AT + 1])), X, AT)
    assert nudge["verdict"] == "LEAK"  # far above rounding, though small
    tiny = probe_lookahead(lambda x: 1e-9 * x[AT + 1], X, AT)  # a small answer is not a small change
    assert tiny["verdict"] == "LEAK"


def test_a_large_column_does_not_hide_a_leak_in_a_small_one():
    r = probe_lookahead(lambda x: np.column_stack([np.full(AT + 1, 3e12), x[1: AT + 2]]), X, AT)  # market cap beside next return
    assert r["verdict"] == "LEAK" and r["rows_ahead"] == [1, 1]
    wide = np.column_stack([np.full(300, 3e12), X])  # nor does a large column of the input
    for leak in (lambda x: x[AT + 1, 1], lambda x: float(x[AT + 1, 1] > 0), lambda x: x[AT + 1, 1] > X[AT + 1]):
        assert probe_lookahead(leak, wide, AT)["verdict"] == "LEAK"
    flat = probe_lookahead(lambda x: [1.7e18, x[AT + 1]], X, AT)  # one list of unlike things: not called clean
    assert flat["verdict"] == "ONLY_ROUNDING" and flat["rounding_change"] > 0.01


@pytest.mark.parametrize("scale", [1e-9, 1e-5, 1e-4, 1.0, 1e6])
def test_the_size_of_the_data_changes_no_verdict(scale):
    def average(x):  # a causal five-day average, computed by an FFT over the whole series
        n = 2 * len(x)
        return np.fft.irfft(np.fft.rfft(x, n) * np.fft.rfft(np.ones(5) / 5, n), n)[AT]

    for seed in range(20):
        x = np.random.default_rng(seed).normal(0, scale, 300)
        assert probe_lookahead(average, x, AT, seed=seed)["verdict"] in ("ONLY_ROUNDING", "NO_LEAK_FOUND")
        assert probe_lookahead(lambda x: x[AT + 1], x, AT, seed=seed)["rows_ahead"] == [1, 1]


def test_no_value_is_left_unaltered_by_the_row_search():
    x = X.copy()
    x[AT + 1:] = 3.0
    x[AT + 3] = 1.0  # -2 * 1 + 3 is 1 again
    assert probe_lookahead(lambda x: x[AT + 3], x, AT)["rows_ahead"] == [3, 3]


def test_a_long_future_says_that_not_every_row_was_tried():
    r = probe_lookahead(lambda x: x[10:].mean(), np.random.default_rng(3).normal(size=2000), 10)
    assert r["rows_ahead"] == [1, 1989] and not r["every_row_tried"]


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
    measured = {}

    def features(x):
        close = 100 * np.exp(np.cumsum(x[:, 0]))
        frame = pd.DataFrame({"Date": days, "Open": close * 0.999, "High": close * 1.01, "Low": close * 0.99,
                              "Close": close, "Volume": 1e6 * np.exp(x[:, 1])})
        out = create_signal_research_features(frame, frame.assign(Close=100 * np.exp(np.cumsum(x[:, 2]))))
        numeric = out.select_dtypes("number").columns
        targets = [c for c in numeric if "target" in c or "future" in c or "forward" in c]
        out = out[numeric.difference(targets)].iloc[: 341]
        measured["all"] = out.notna().any().all()  # a column with no values would pass without being tested
        return out.to_numpy(float)

    x = np.random.default_rng(2).normal(0, [0.01, 0.2, 0.01], (420, 3))
    r = probe_lookahead(features, x, 340, trials=4)
    assert measured["all"]
    assert r["verdict"] == "NO_LEAK_FOUND", r
