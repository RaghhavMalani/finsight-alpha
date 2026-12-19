"""``finsight watch``: evidence that stays valid however often you look."""
import json
import math

import numpy as np
import pandas as pd
import pytest

from finsight import __main__ as cli
from finsight.grade import InputError
from finsight.watch import evidence, median_wait, watch


def _returns(sharpe, n, seed, spread=0.01):
    return np.clip(np.random.default_rng(seed).normal(sharpe * spread / math.sqrt(252), spread, n), -0.1, 0.1)


def _garch(n, seed):
    e, x, v = np.random.default_rng(seed).standard_t(5, n) / math.sqrt(5 / 3), np.empty(n), 1e-4
    for i in range(n):
        x[i] = np.clip(math.sqrt(v) * e[i], -0.1, 0.1)
        v = 2e-6 + 0.1 * x[i] ** 2 + 0.88 * v
    return x


def test_looking_every_day_for_ten_years_rarely_calls_luck_an_edge():
    looks, ours, usual = np.arange(1, 2521), 0, 0
    for seed in range(400):
        x = _returns(0, 2520, seed)
        ours += evidence(x, 0.1).max() >= 20
        mean = np.cumsum(x) / looks
        z = mean / np.sqrt(np.cumsum(x ** 2) / looks - mean ** 2 + 1e-18) * np.sqrt(looks)
        usual += (z[19:] > 1.645).any()
    assert ours <= 28  # 5% of 400 is 20; 28 is two standard errors above
    assert usual > 120  # the ordinary test, looked at daily, is wrong in more than 30%


def test_the_bet_does_not_grow_on_average_without_an_edge():
    final = [evidence(_garch(250, s), 0.1)[-1] for s in range(2000)]
    assert np.mean(final) < 1 + 3 * np.std(final) / math.sqrt(2000)
    assert np.mean([evidence(_garch(1260, s), 0.1).max() >= 20 for s in range(300)]) <= 0.08


def test_a_real_edge_is_found_and_a_better_one_sooner():
    when = {s: [watch(_returns(s, 2520, seed), worst_loss=0.1)["edge"]["reached_at"] or 9999 for seed in range(40)] for s in (2, 3)}
    assert sum(w < 9999 for w in when[2]) >= 38
    assert np.median(when[3]) < np.median(when[2])


def test_a_day_changes_nothing_before_it_and_its_own_return_does_not_set_its_stake():
    x = _returns(2, 400, 1)
    y = x.copy()
    y[200:] = -0.05
    assert np.array_equal(evidence(x, 0.1)[:200], evidence(y, 0.1)[:200])
    stakes = []
    for today in (0.03, -0.03, 0.001):  # the same stake whatever the sign or the size of the day
        y = x[:201].copy()
        y[200] = today
        value = evidence(y, 0.1)
        stakes.append((value[200] / value[199] - 1) / today)
    assert stakes[0] > 0 and stakes == pytest.approx([stakes[0]] * 3)


def test_the_declared_worst_loss_never_ends_the_bet():
    x = np.r_[np.full(100, 0.05), -0.1]
    assert evidence(x, 0.1)[-1] == pytest.approx(0.25 * evidence(x, 0.1)[-2])


def test_a_loss_beyond_the_declared_worst_voids_the_bet():
    with pytest.raises(InputError, match="period 3 lost more"):
        watch([0.01, 0.02, -0.11], worst_loss=0.1)
    with pytest.raises(InputError, match="period 2 gained more"):
        watch([0.01, 0.2], worst_loss=0.1, promised=0.1, best_gain=0.1)
    with pytest.raises(InputError, match="period 1 lost more"):
        watch([-0.2, 0.01, 0.01], worst_loss=0.1)


def test_a_strategy_that_keeps_its_promise_is_rarely_called_below_it_and_a_dead_one_is_caught():
    def share(sharpe, n, seeds, spread=0.01, per_year=252, limit=0.1):
        out = []
        size = spread * math.sqrt(per_year)
        promise = math.expm1(2 * size - size ** 2 / 2)  # what a true ratio of 2 compounds to
        for seed in range(seeds):
            x = np.random.default_rng(seed).normal(sharpe * spread / math.sqrt(per_year), spread, n).clip(-limit, limit)
            out.append(watch(x, worst_loss=limit, promised=promise, best_gain=limit, per_year=per_year)["verdict"])
        return np.mean([v == "BELOW_PROMISE" for v in out])
    assert share(2, 2520, 300) <= 0.08
    assert share(2, 120, 300, spread=0.03, per_year=12, limit=0.15) <= 0.08  # monthly
    assert share(0, 1260, 40) >= 0.6


def test_the_promise_is_a_compound_return():
    for promised, spread in ((0.40, 0.0075), (0.60, 0.01)):
        called = 0
        for seed in range(200):  # strategies whose growth is exactly the promise
            x = np.expm1(np.random.default_rng(seed).normal(math.log1p(promised) / 252, spread, 2520)).clip(-0.1, 0.1)
            called += watch(x, worst_loss=0.1, promised=promised, best_gain=0.1)["verdict"] == "BELOW_PROMISE"
        assert called <= 16


def test_falling_volatility_does_not_break_the_second_bet():
    called = 0
    for seed in range(200):
        x = np.random.default_rng(seed).normal(0.0008, np.r_[np.full(600, 0.02), np.full(1200, 0.004)]).clip(-0.1, 0.1)
        called += watch(x, worst_loss=0.1, promised=math.expm1(0.0006 * 252), best_gain=0.1)["decay"]["reached_at"] is not None
    assert called <= 16


def test_the_second_bet_is_the_first_one_turned_round():
    x = _returns(-1, 1000, 2)
    w = watch(x, worst_loss=0.1, promised=math.expm1(0.12), best_gain=math.expm1(0.08), per_year=240, watched=3)["decay"]
    value = evidence(0.0005 - np.log1p(x), 0.08 - 0.0005)
    assert (w["highest"], w["now"], w["needed"]) == (pytest.approx(value.max()), pytest.approx(value[-1]), pytest.approx(60))
    late = np.r_[_returns(0, 100, 1), np.full(900, -0.01)]
    k = watch(late, worst_loss=0.1, promised=0.1, best_gain=0.1)["decay"]["reached_at"]
    assert watch(late[:k], worst_loss=0.1, promised=0.1, best_gain=0.1)["decay"]["reached_at"] == k
    assert watch(late[:k - 1], worst_loss=0.1, promised=0.1, best_gain=0.1)["decay"]["reached_at"] is None


def test_watching_more_strategies_asks_for_more():
    x = _returns(3, 1260, 4)
    one, ten = (watch(x, worst_loss=0.1, watched=k)["edge"] for k in (1, 10))
    assert (one["needed"], ten["needed"]) == (pytest.approx(20), pytest.approx(200)) and ten["reached_at"] > one["reached_at"]


def test_the_median_wait_is_that_of_the_ideal_bet():
    rng, waits = np.random.default_rng(0), []
    for _ in range(1000):  # a true ratio of 2, four steps a trading day
        path = np.cumsum(rng.normal(2 / 1008, 2 / math.sqrt(1008), 1008 * 12))
        hit = np.flatnonzero(path >= math.log(20))
        waits.append((hit[0] + 1) / 1008 if len(hit) else 99)
    assert median_wait(2) == pytest.approx(np.median(waits), rel=0.12)
    assert median_wait(1) == pytest.approx(4 * median_wait(2))


def test_the_command(tmp_path, capsys):
    days = pd.bdate_range("2024-01-01", periods=1260).strftime("%Y-%m-%d")
    path, out = tmp_path / "live.csv", tmp_path / "w.json"
    pd.DataFrame({"date": days, "mine": _returns(3, 1260, 4)}).to_csv(path, index=False)
    assert cli.main(["watch", str(path), "--worst-loss", "0.1", "--json", str(out)]) == 0
    assert json.loads(out.read_text())["verdict"] == "EDGE_SHOWN"
    pd.DataFrame({"mine": [0.01, -0.005]}).to_csv(path, index=False)
    assert cli.main(["watch", str(path), "--worst-loss", "0.1"]) == 3
    assert "This is not evidence that there is no edge" in capsys.readouterr().out
    assert cli.main(["watch", str(path), "--worst-loss", "0.1", "--json", str(tmp_path / "no" / "x.json")]) == 2
    good_then_dead = np.r_[np.full(300, 0.004), np.full(700, -0.004)]
    pd.DataFrame({"mine": good_then_dead}).to_csv(path, index=False)
    both = ["watch", str(path), "--worst-loss", "0.1", "--promised", "0.5", "--best-gain", "0.1"]
    assert cli.main(both[:4]) == 0 and cli.main(both) == 1  # a broken promise outranks an edge once shown
    assert "only if no period could lose more than 10% or gain more than 10%" in capsys.readouterr().out
    assert cli.main(["watch", str(path), "--worst-loss", "0.0041", "--promised", "0.1", "--best-gain", "0.0055"]) == 1
    assert "lose more than 0.41% or gain more than 0.55%" in capsys.readouterr().out
    pd.DataFrame({"mine": np.full(3000, 0.05)}).to_csv(path, index=False)
    assert cli.main([*both[:4], "--json", str(out)]) == 0 and json.loads(out.read_text())["edge"]["now"] < float("inf")
    pd.DataFrame({"a": [0.01], "b": [0.01]}).to_csv(path, index=False)
    assert cli.main(["watch", str(path), "--worst-loss", "0.1"]) == 2
    for wrong in (dict(worst_loss=0), dict(worst_loss=2), dict(worst_loss=0.1, watched=0), dict(worst_loss=0.1, promised=1),
                  dict(worst_loss=0.1, best_gain=0.1), dict(worst_loss=0.1, promised=1e12, best_gain=0.1),
                  dict(worst_loss=0.1, promised=0.1, best_gain=float("inf")), dict(worst_loss=float("nan"))):
        with pytest.raises(InputError):
            watch([0.01], **wrong)
