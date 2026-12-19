"""Risk numbers against closed forms, hand calculations and simulated truth."""

import math

import numpy as np
import pytest
from scipy import stats

from src.leakcheck import probe_lookahead
from src.risk_depth import portfolio, tails


def test_historical_var_and_es_by_hand():
    r = -np.arange(1, 401) / 1000  # losses 0.001 to 0.400
    out = tails.historical(r, 0.975)
    assert out == {"var": pytest.approx(0.391), "es": pytest.approx(0.3955), "tail_losses": 10}


def test_a_tail_too_thin_to_measure_is_missing_not_zero():
    assert tails.historical(np.zeros(399) - 0.01, 0.975)["tail_losses"] == 10
    assert tails.historical(np.zeros(300), 0.975) == {"var": None, "es": None, "tail_losses": 8}
    assert tails.extreme_value(np.random.default_rng(0).normal(size=500))["es"] is None
    with pytest.raises(ValueError):
        tails.historical([0.1, math.nan])


def test_extreme_value_tail_recovers_a_student_t():
    # A t with 4 degrees of freedom has tail shape 1/4 and a known 99.9% quantile.
    r = np.random.default_rng(1).standard_t(4, 40_000)
    out = tails.extreme_value(r, 0.999)
    lo, hi = out["shape_interval"]
    assert lo < 0.25 < hi and hi - lo < 0.2
    assert out["var"] == pytest.approx(stats.t.ppf(0.999, 4), rel=0.06)
    u, shape, scale = out["threshold"], out["shape"], out["scale"]  # the mean excess of a Pareto tail over its VaR
    assert out["es"] == pytest.approx(out["var"] + (scale + shape * (out["var"] - u)) / (1 - shape))
    assert out["es"] == pytest.approx(stats.t.expect(lambda x: x, (4,), lb=stats.t.ppf(0.999, 4), conditional=True), rel=0.12)


def test_shape_interval_covers_the_truth_about_95_percent_of_the_time():
    rng, inside = np.random.default_rng(2), 0
    for _ in range(100):
        y = stats.genpareto.rvs(0.2, size=200, random_state=rng)
        r = -np.r_[y, np.linspace(-1, -1e-6, 3800)]  # exactly the losses above zero are Pareto
        lo, hi = tails.extreme_value(r, 0.99)["shape_interval"]
        inside += lo < 0.2 < hi
    assert inside >= 88


def test_no_shortfall_is_given_when_its_mean_may_not_exist():
    out = tails.extreme_value(-np.abs(np.random.default_rng(3).standard_cauchy(2000)))
    assert out["shape_interval"][1] >= 1 and out["es"] is None and out["var"] > 0


def test_kupiec_and_christoffersen():
    b = np.zeros(1000, dtype=bool)
    b[::40] = True
    ok = tails.coverage_test(b, 0.975)
    assert ok["breaches"] == 25 and ok["p_coverage"] == pytest.approx(1)
    n, k, p = 1000, 50, 0.025
    b[:] = False
    b[:50] = True
    bad = tails.coverage_test(b, 0.975)
    lr = -2 * (k * math.log(p) + (n - k) * math.log(1 - p) - k * math.log(k / n) - (n - k) * math.log(1 - k / n))
    assert bad["p_coverage"] == pytest.approx(stats.chi2.sf(lr, 1)) and bad["p_independence"] < 1e-6
    assert tails.coverage_test(np.zeros(1000, bool), 0.975)["p_independence"] is None
    # 200 days in which 10 of 20 breaks follow a break: 10/20 after a break, 10/179 after a quiet day.
    b = np.zeros(200, dtype=bool)
    for i in range(10):
        b[20 * i + 1: 20 * i + 3] = True
    lone = lambda s, t: s * math.log(s / t) + (t - s) * math.log(1 - s / t)  # noqa: E731
    lr = 2 * (lone(10, 20) + lone(10, 179) - lone(20, 199))
    assert tails.coverage_test(b, 0.9)["p_independence"] == pytest.approx(stats.chi2.sf(lr, 1))


def test_the_shortfall_test_has_its_size_and_sees_an_understated_tail():
    r = np.r_[np.full(20, -0.03), np.zeros(380)]  # 20 breaks of 3% where 10 of 2% were forecast
    assert tails.shortfall_test(r, np.full(400, 0.01), np.full(400, 0.02), 0.975, reps=9)["z"] == pytest.approx(1 - 20 * 1.5 / 10)
    # 14 breaks exactly as large as forecast: only their number is unusual, and that is binomial.
    r = np.r_[np.full(14, -0.02), np.zeros(386)]
    p = tails.shortfall_test(r, np.full(400, 0.01), np.full(400, 0.02), 0.975)["p"]
    assert p == pytest.approx(stats.binom.sf(13, 400, 0.025), abs=0.02)
    # 11 small breaks and one huge one: resampled tails must be as uneven as the observed ones.
    r = -np.r_[np.full(11, 0.011), 0.15, np.zeros(388)]
    shape = np.r_[np.full(11, 0.001), 0.14]
    draw, rng = shape / shape.mean(), np.random.default_rng(12)
    sums = np.array([(0.01 + rng.choice(draw, rng.binomial(400, 0.025)) * 0.01).sum() for _ in range(4000)])
    want = (sums >= -r[:12].sum() - 1e-12).mean()
    assert tails.shortfall_test(r, np.full(400, 0.01), np.full(400, 0.02), 0.975)["p"] == pytest.approx(want, abs=0.03)
    rng, sd, rejected = np.random.default_rng(4), 0.01, 0
    v, e = 1.95996 * sd, sd * stats.norm.pdf(1.95996) / 0.025
    for i in range(100):
        out = tails.shortfall_test(rng.normal(0, sd, 1000), np.full(1000, v), np.full(1000, e), 0.975, reps=400, seed=i)
        rejected += out["p"] is not None and out["p"] <= 0.05
    assert rejected <= 11
    bad = tails.shortfall_test(rng.standard_t(3, 1000) * sd, np.full(1000, v), np.full(1000, e), 0.975, reps=999)
    assert bad["z"] < 0 and bad["p"] < 0.01


def test_filtered_var_uses_only_the_past_and_covers():
    r = np.random.default_rng(5).standard_t(5, 3000) * 0.01
    out = tails.filtered(r, 500)
    ok = np.isfinite(out["var"])
    assert ok.sum() == 3000 - 522
    assert tails.coverage_test(-r[ok] > out["var"][ok], 0.975)["p_coverage"] > 0.01

    def forecast(x):  # the forecast for day 701 may use day 700 and nothing later
        f = tails.filtered(x, 500)
        return np.r_[f["var"][522:702], f["es"][522:702]]

    assert probe_lookahead(forecast, r[:760], 700, trials=2)["verdict"] == "NO_LEAK_FOUND"
    crash = r.copy()
    crash[700] = -0.5  # it must not be in its own forecast, and must be in the next day's
    after = tails.filtered(crash, 500)
    assert (after["var"][700], after["es"][700]) == (out["var"][700], out["es"][700])
    assert after["es"][701] > 2 * out["es"][701]


def test_drawdown_by_hand_and_against_brownian_motion():
    assert portfolio.max_drawdown(np.log([1.1, 0.8, 1.05, 0.9])) == pytest.approx(1 - 0.8 * 1.05 * 0.9)
    assert portfolio.max_drawdown(np.log([0.9, 1.2])) == pytest.approx(0.1)
    # With no drift, the drop below the running maximum is reflected Brownian motion; its expected
    # maximum over [0, T] is sqrt(pi T / 2) (Magdon-Ismail and others 2004), less the discrete steps.
    r = np.random.default_rng(6).normal(0, 0.001, 20_000)
    r -= r.mean()
    out = portfolio.drawdown_probability(r, 1000, (0.0, 0.5), reps=4000)
    assert out["probabilities"][0]["p"] == 1 and out["probabilities"][1]["p"] == 0
    assert out["median"] == pytest.approx(math.sqrt(math.pi * 1000 / 2) * 0.001, rel=0.12)


def test_drawdown_keeps_runs_of_bad_days_together():
    rng, x = np.random.default_rng(11), np.zeros(5000)
    for t in range(1, 5000):
        x[t] = 0.9 * x[t - 1] + rng.normal(0, 0.001)
    runs = [portfolio.drawdown_probability(x, 250, (0.1,), block=b, reps=1000)["median"] for b in (1, 50)]
    assert runs[1] > 2 * runs[0]


def test_drawdown_needs_history():
    assert portfolio.drawdown_probability(np.zeros(199), 10, (0.1,))["probabilities"] is None


def _t_sample(nu, rho, n, seed):
    rng = np.random.default_rng(seed)
    z = rng.multivariate_normal([0, 0], [[1, rho], [rho, 1]], n)
    return z if math.isinf(nu) else z / np.sqrt(rng.chisquare(nu, n) / nu)[:, None]


def test_copula_recovers_dependence_whatever_the_margins():
    x = _t_sample(4, 0.6, 5000, 7)
    out = portfolio.copula(np.column_stack([np.exp(x[:, 0]), x[:, 1] ** 3]))  # monotone changes leave it alone
    assert out["nu"] == pytest.approx(4, rel=0.25) and out["correlation"][0, 1] == pytest.approx(0.6, abs=0.04)
    assert out["tail_dependence"][0, 1] == pytest.approx(2 * stats.t.cdf(-math.sqrt(5 * 0.4 / 1.6), 5), abs=0.06)
    nu, rho = out["nu"], out["correlation"][0, 1]
    assert out["tail_dependence"][0, 1] == pytest.approx(2 * stats.t.cdf(-math.sqrt((nu + 1) * (1 - rho) / (1 + rho)), nu + 1))
    assert out["delta_bic"] < -10
    assert portfolio.copula(_t_sample(math.inf, 0.6, 5000, 8))["delta_bic"] > 0


def test_t_copula_density_matches_scipy():
    z, corr = _t_sample(5, 0.3, 50, 9), np.array([[1, 0.3], [0.3, 1]])
    want = stats.multivariate_t([0, 0], corr, 5).logpdf(z).sum() - stats.t.logpdf(z, 5).sum()
    assert portfolio._t_copula_ll(z, corr, 5) == pytest.approx(want)


def test_factor_parts_add_up_to_the_variance():
    rng = np.random.default_rng(10)
    f = rng.normal(size=(2000, 2)) @ np.array([[1, 0.4], [0, 1]]) * 0.01
    x = f @ np.array([[1, 0.5, 0], [0, 1, 0.2]]) + rng.normal(0, 0.005, (2000, 3))
    w = np.array([0.5, 0.3, 0.2])
    out = portfolio.factor_split(x, w, f)
    assert out["factor_share"].sum() + out["specific_share"] == pytest.approx(1)
    cov = np.cov(x.T, ddof=0)
    assert out["asset_share"] == pytest.approx([w[i] * sum(cov[i, j] * w[j] for j in range(3)) / (w @ cov @ w) for i in range(3)])
    assert out["variance"] == pytest.approx(np.var(x @ w))
    assert out["exposure"] == pytest.approx([0.65, 0.34], abs=0.03)


def test_liquidity_by_hand_and_when_unknown():
    out = portfolio.liquidity_cost(-2_000_000, 0.0005, 1_000_000, 0.02)
    assert out["days"] == pytest.approx(20) and out["cost_share"] == pytest.approx(0.0005 + 0.02 * math.sqrt(0.1))
    assert portfolio.liquidity_cost(10_000, 0.0005, 1_000_000, 0.02)["cost_share"] == pytest.approx(0.0005 + 0.02 * 0.1)
    for volume in (None, 0, math.nan):
        assert portfolio.liquidity_cost(1e6, 0.0005, volume, 0.02) == {
            "days": None, "cost": None, "cost_share": None, "missing": ["daily_volume_value"]}


def test_contagion_by_hand():
    chain = np.array([[0, 0.5, 0], [0, 0, 0.5], [0, 0, 0]])
    out = portfolio.contagion(chain, [0.4, 0, 0])
    assert out["loss"] == pytest.approx([0.4, 0.2, 0.1]) and out["settled"]
    ring = portfolio.contagion(np.array([[0, 2.0], [2.0, 0]]), [0.4, 0])
    assert (ring["loss"] == 1).all() and ring["settled"]
    assert portfolio.contagion(np.zeros((2, 2)), [0.3, 0])["added"] == pytest.approx([0, 0])
    with pytest.raises(ValueError):
        portfolio.contagion(-chain, [0.4, 0, 0])


def test_the_published_example_says_only_what_it_may():
    import json
    from pathlib import Path

    raw = (Path(__file__).resolve().parents[2] / "eval/risk_depth/report.json").read_text(encoding="utf-8")
    r = json.loads(raw)
    assert r["status"] == "EXAMPLE_PORTFOLIO" and not any(r["claim_flags"].values())
    assert r["liquidity"]["cost"] is None and "daily_volume_value" in r["liquidity"]["missing"]
    assert "last_day_return" not in raw
    breaks = {k: v["breaches"] for k, v in r["backtest"].items() if k != "_days"}
    assert breaks == {"normal with moving volatility": 300, "last 1,000 days": 230, "past shocks at today's volatility": 203}
    assert r["factors"]["factor_share"][0] + r["factors"]["specific_share"] == pytest.approx(1, abs=1e-5)
    doubled = r["forks"]["every daily move doubled"]
    assert doubled["es"] == pytest.approx(2 * r["forks"]["as measured"]["es"], rel=1e-4)
