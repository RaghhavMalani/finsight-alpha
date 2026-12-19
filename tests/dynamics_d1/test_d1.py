"""The D1-D3 machinery, checked against exact laws and synthetic series. No captured market data is read here."""

import math

import numpy as np
import pytest
from scipy import integrate, stats

from src.dynamics_d1 import density, ising, spec, transfer
from src.leakcheck import probe_lookahead

MERTON = {"mu": 0.0006, "sigma": 0.008, "lam": 0.05, "m": -0.01, "delta": 0.02}
HESTON = {"mu": 0.0004, "kappa": 0.05, "theta": 1e-4, "xi": 0.0015, "rho": -0.6, "v0": 2e-4}


def test_merton_series_is_a_density_with_the_right_moments():
    sd = math.sqrt(density.merton_variance(MERTON) * 20)
    x = np.linspace(-15 * sd, 15 * sd, 20001)
    f = np.exp(density.merton_logpdf(x, MERTON, 20))
    mean = np.trapezoid(x * f, x)
    assert np.trapezoid(f, x) == pytest.approx(1, abs=1e-8)
    assert mean == pytest.approx(20 * (MERTON["mu"] + MERTON["lam"] * MERTON["m"]), abs=1e-8)
    assert np.trapezoid((x - mean) ** 2 * f, x) == pytest.approx(sd ** 2, rel=1e-6)


def test_fokker_planck_agrees_with_the_merton_series():
    x, f = density.fokker_planck_merton(MERTON, 20)
    exact = np.exp(density.merton_logpdf(x, MERTON, 20))
    assert np.abs(f - exact).sum() * (x[1] - x[0]) < 5e-3


def test_fokker_planck_agrees_with_the_exact_variance_law():
    v, f = density.fokker_planck_cir(HESTON, 20)
    exact = density.cir_law(HESTON, 20).pdf(v / density.cir_scale(HESTON, 20)) / density.cir_scale(HESTON, 20)
    assert f.sum() * (v[1] - v[0]) == pytest.approx(1, abs=1e-3)
    assert np.abs(f - exact).sum() * (v[1] - v[0]) < 1e-2


def test_heston_density_matches_a_direct_fourier_integral_and_the_exact_mean():
    mean, iv = density.heston_mean_var(HESTON, 20)
    for x in (mean, mean - 2 * math.sqrt(iv), mean + math.sqrt(iv)):
        direct = integrate.quad(lambda u: (np.exp(-1j * u * x) * density.heston_cf(np.array([u]), HESTON, 20)[0]).real,
                                0, 60 / math.sqrt(iv), limit=800)[0] / math.pi
        assert density.heston_logpdf(x, HESTON, 20) == pytest.approx(math.log(direct), abs=1e-4)


def test_heston_characteristic_function_matches_simulation():
    rng, n, steps = np.random.default_rng(1), 40_000, 2000
    dt, v, x = 20 / steps, np.full(n, HESTON["v0"]), np.zeros(n)
    for _ in range(steps):
        a, b = rng.standard_normal((2, n)) * math.sqrt(dt)
        pos = np.maximum(v, 0)
        x += HESTON["mu"] * dt + np.sqrt(pos) * (HESTON["rho"] * a + math.sqrt(1 - HESTON["rho"] ** 2) * b)
        v += HESTON["kappa"] * (HESTON["theta"] - pos) * dt + HESTON["xi"] * np.sqrt(pos) * a
    u = np.array([10.0, 25.0, 40.0])
    seen = np.exp(1j * u[:, None] * x).mean(axis=1)
    assert np.abs(seen - density.heston_cf(u, HESTON, 20)).max() < 5 / math.sqrt(n)


def test_rescaling_keeps_the_shape_and_sets_the_variance():
    p = density.scaled_to(MERTON, 4e-4)
    assert density.merton_variance(p) == pytest.approx(4e-4)
    assert p["lam"] == MERTON["lam"] and p["delta"] / p["sigma"] == pytest.approx(MERTON["delta"] / MERTON["sigma"])


def _jumpy(n, seed=0):
    rng = np.random.default_rng(seed)
    jumps = rng.random(n) < 0.05
    return 0.0004 + 0.007 * rng.standard_normal(n) + jumps * rng.normal(-0.01, 0.025, n)


def test_merton_fit_recovers_a_jump_process():
    p = density.fit_merton(_jumpy(8000))
    assert p["sigma"] == pytest.approx(0.007, rel=0.05)
    assert p["lam"] == pytest.approx(0.05, rel=0.4)
    assert p["delta"] == pytest.approx(0.025, rel=0.3)


def test_density_scores_never_read_past_their_origin():
    r = _jumpy(1100)

    def scores(x):
        # The realised return is the target, so only the last fit's own inputs are compared.
        past = x[: 1000]
        v = density.ewma_variance(x)[: 1000]
        return np.array([*density.fit_merton(past).values(), *density.fit_heston(past, v).values()])

    assert probe_lookahead(scores, r, 999, trials=1)["verdict"] == "NO_LEAK_FOUND"


def test_scoring_covers_every_origin_once():
    out = density.score_origins(_jumpy(1100))
    assert out["n_origins"] == len(out["rows"]) + len(out["failures"]) == len(range(999, 1080, 20))
    assert all(math.isfinite(row[k]) for row in out["rows"] for k in ("normal", *spec.DENSITY_MODELS))


# -- D2 -----------------------------------------------------------------------------------------
def _gibbs(J, n, seed=0):
    rng, k = np.random.default_rng(seed), len(J)
    s, out = rng.choice([-1.0, 1.0], k), np.empty((n, k))
    for t in range(n):
        for _ in range(4):
            for i in range(k):
                s[i] = 1.0 if rng.random() < 1 / (1 + math.exp(-2 * J[i] @ s)) else -1.0
        out[t] = s
    return out


def test_pseudo_likelihood_recovers_the_couplings():
    J = np.zeros((5, 5))
    J[0, 1] = J[1, 0] = 0.6
    J[2, 3] = J[3, 2] = -0.4
    fit = ising.fit_couplings(_gibbs(J, 4000))
    assert np.allclose(fit, fit.T)
    assert fit[0, 1] == pytest.approx(0.6, abs=0.12) and fit[2, 3] == pytest.approx(-0.4, abs=0.12)
    assert abs(fit[0, 4]) < 0.08


def _panel(n=3000, seed=3, k=10):
    rng = np.random.default_rng(seed)
    market = rng.standard_t(5, n) * 0.008
    return market[:, None] * rng.uniform(0.7, 1.3, k) + rng.normal(0, 0.006, (n, k)), market


def test_trailing_windows_match_numpy():
    x = np.random.default_rng(0).normal(size=(80, 2))
    assert np.allclose(ising.trailing(x, 20, "sd")[50], x[31:51].std(axis=0, ddof=1))
    assert np.allclose(ising.trailing(x, 20, "mean")[19], x[:20].mean(axis=0))
    assert np.isnan(ising.trailing(x, 20, "sd")[18]).all()


def test_beta_is_estimated_before_the_day_it_adjusts():
    x, m = _panel(400)
    e = ising.market_adjusted(x, m)
    w = spec.BETA_WINDOW
    b, a = np.polyfit(m[100: 100 + w], x[100: 100 + w, 3], 1)
    assert e[100 + w, 3] == pytest.approx(x[100 + w, 3] - a - b * m[100 + w], abs=1e-10)


def test_order_parameters_and_events_never_read_the_future():
    x, m = _panel(700)
    both = np.column_stack([x, m])

    def past(z):
        op = ising.order_parameters(z[:, :10], z[:, 10])
        return np.column_stack([op["m"], op["chi"], op["coupling"], op["abs_m"], ising.risk_off(z[:, :10])])[:601]

    assert probe_lookahead(past, both, 600, trials=1)["verdict"] == "NO_LEAK_FOUND"


def test_the_outcome_covers_exactly_the_next_twenty_sessions():
    event = np.zeros(60, dtype=bool)
    event[30] = True
    y = ising.outcome(event)
    assert y[9] == 0 and y[10] == 1 and y[29] == 1 and y[30] == 0
    assert np.isnan(y[40:]).all() and not np.isnan(y[39])


def test_event_days_close_together_are_one_cluster():
    event = np.zeros(200, dtype=bool)
    event[[10, 15, 30, 100, 121]] = True
    assert ising.clusters(event) == 3
    assert ising.clusters(np.zeros(5, dtype=bool)) == 0


def test_holm_by_hand():
    assert ising.holm({"a": 0.01, "b": 0.04, "c": 0.03}) == pytest.approx({"a": 0.03, "c": 0.06, "b": 0.06})


def test_no_warning_is_found_in_independent_days():
    out = ising.run_test(*_panel(3500))["result"]
    assert out["n_test"] > 0 and all(v["label"] != "RISES_BEFORE_RISK_OFF" for v in out["predictors"].values())


# -- D3 -----------------------------------------------------------------------------------------
def test_transfer_entropy_matches_the_definition():
    rng = np.random.default_rng(5)
    y, x = rng.integers(0, 3, 500), rng.integers(0, 3, 500)
    a, b, c = y[1:], y[:-1], x[:-1]
    te = 0.0
    for i in range(3):
        for j in range(3):
            for k in range(3):
                p = np.mean((a == i) & (b == j) & (c == k))
                if p:
                    te += p * math.log2(p * np.mean(b == j) / (np.mean((b == j) & (c == k)) * np.mean((a == i) & (b == j))))
    assert transfer.transfer_entropy(y, x[:, None])[0] == pytest.approx(te, abs=1e-12)


def test_a_planted_link_is_found_in_its_direction_only():
    rng = np.random.default_rng(6)
    z = rng.normal(size=(2500, 2))
    z[1:, 1] += 0.4 * z[:-1, 0]
    p = transfer.p_values(transfer.symbols(z), [(0, 1), (1, 0)], rng, 999)
    assert p[0, 1]["p"] == pytest.approx(0.001) and p[1, 0]["p"] > 0.05


def test_the_surrogate_test_has_the_right_size_with_persistent_series():
    rng = np.random.default_rng(7)
    rejections = 0
    for _ in range(200):
        e = rng.normal(size=(1500, 2))
        for t in range(1, 1500):
            e[t] += 0.3 * e[t - 1]
        rejections += transfer.p_values(transfer.symbols(e), [(0, 1)], rng, 199)[0, 1]["p"] <= 0.05
    assert rejections <= stats.binom.ppf(0.999, 200, 0.05)


def test_an_independent_panel_confirms_nothing():
    out = transfer.run_test(*_panel(2500), n=1999)
    assert out["n_pairs"] == 90 and out["n_confirmed"] == 0


# -- D4 -----------------------------------------------------------------------------------------
def test_every_industry_equation_is_graded_against_all_nine_hypotheses():
    from src.dynamics_d05.runner import synthetic_returns
    from src.dynamics_d1 import equations

    r = np.column_stack([synthetic_returns(3000, seed=100 + j) for j in range(10)])
    out = equations.run_test(r)
    assert out["n_hypotheses"] == 9 and not out["failed"] and "HiTec" not in out["industries"]
    for row in out["industries"].values():
        by = {v["verifier"]: v for v in row["verifiers"]["results"]}
        provenance = next(c for c in by["ledger_provenance"]["checks"] if c["code"] == "registered_scope")
        assert provenance["details"]["n_hypotheses"] == 9
        for mandatory in ("ledger_provenance", "multiple_testing", "baseline_dominance", "theory_complexity"):
            assert by[mandatory]["status"] != "NOT_MEASURED", by[mandatory]
