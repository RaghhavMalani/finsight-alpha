"""``finsight watch``: evidence that stays valid however often you look."""
import json
import math

import numpy as np
import pandas as pd
import pytest

from finsight import __main__ as cli
from finsight.grade import InputError
from finsight.watch import evidence, typical_wait, watch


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
    up, down = x.copy(), x.copy()
    up[200], down[200] = 0.03, -0.03
    before = evidence(x, 0.1)[199]
    gain, loss = evidence(up, 0.1)[200] / before - 1, evidence(down, 0.1)[200] / before - 1
    assert gain == pytest.approx(-loss) and gain > 0  # the same stake either way


def test_the_declared_worst_loss_never_ends_the_bet():
    x = np.r_[np.full(100, 0.05), -0.1]
    assert evidence(x, 0.1)[-1] == pytest.approx(0.25 * evidence(x, 0.1)[-2])


def test_a_loss_beyond_the_declared_worst_voids_the_bet():
    with pytest.raises(InputError, match="period 3 lost more"):
        watch([0.01, 0.02, -0.11], worst_loss=0.1)
    with pytest.raises(InputError, match="period 2 gained more"):
        watch([0.01, 0.2], worst_loss=0.1, expected_sharpe=1, best_gain=0.1)


def test_a_strategy_that_keeps_its_promise_is_rarely_called_below_it_and_a_dead_one_is_caught():
    def share(sharpe, n, seeds):
        return np.mean([watch(_returns(sharpe, n, s), worst_loss=0.1, expected_sharpe=2, best_gain=0.1)["decay"]["reached_at"] is not None
                        for s in range(seeds)])
    assert share(2, 1260, 300) <= 0.08
    assert share(-0.5, 1260, 40) >= 0.9


def test_watching_more_strategies_asks_for_more():
    x = _returns(3, 1260, 4)
    one, ten = (watch(x, worst_loss=0.1, watched=k)["edge"] for k in (1, 10))
    assert (one["needed"], ten["needed"]) == (pytest.approx(20), pytest.approx(200)) and ten["reached_at"] > one["reached_at"]


def test_the_wait_is_the_growth_of_a_perfect_bet():
    assert typical_wait(1) == pytest.approx(5.99, abs=0.01) and typical_wait(2) == pytest.approx(typical_wait(1) / 4)


def test_the_command(tmp_path, capsys):
    days = pd.bdate_range("2024-01-01", periods=1260).strftime("%Y-%m-%d")
    path, out = tmp_path / "live.csv", tmp_path / "w.json"
    pd.DataFrame({"date": days, "mine": _returns(3, 1260, 4)}).to_csv(path, index=False)
    assert cli.main(["watch", str(path), "--worst-loss", "0.1", "--json", str(out)]) == 0
    assert json.loads(out.read_text())["verdict"] == "EDGE_SHOWN"
    pd.DataFrame({"mine": [0.01, -0.005]}).to_csv(path, index=False)
    assert cli.main(["watch", str(path), "--worst-loss", "0.1"]) == 3
    assert "This is not evidence that there is no edge" in capsys.readouterr().out
    pd.DataFrame({"a": [0.01], "b": [0.01]}).to_csv(path, index=False)
    assert cli.main(["watch", str(path), "--worst-loss", "0.1"]) == 2
    for wrong in (dict(worst_loss=0), dict(worst_loss=2), dict(worst_loss=0.1, watched=0), dict(worst_loss=0.1, expected_sharpe=1)):
        with pytest.raises(InputError):
            watch([0.01], **wrong)
