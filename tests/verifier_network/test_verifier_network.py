"""Each verifier passes a sound claim and fails its sabotaged twin; noise does not get through the network."""

from __future__ import annotations

import math

import numpy as np
import pytest
from scipy import stats as sps

from src.verifier_network import (
    Claim,
    EconomicPlausibility,
    Equation,
    LedgerRegistry,
    Parameter,
    ParameterIdentifiability,
    PlausibilityRule,
    SelfGradingError,
    TheoryComplexity,
    TrialLedger,
    VerifierNetwork,
)
from src.verifier_network import stats
from src.verifier_network.ledger import Round
from src.verifier_network.verifiers import Evidence, MultipleTesting
from src.verifier_network.adapters import hawkes_parameters
from src.verifiers.core import VerificationStatus as S


def _rng(seed: int) -> np.random.Generator:
    """A generator per test, so results do not depend on which tests ran first."""
    return np.random.default_rng(seed)


def _search(trials: dict, *, baselines: dict | None = None, scope="s", family="lab", registry=None, horizon=1, effect=0.2, planned=None):
    """A closed search, planned at its own size unless ``planned`` says otherwise. ``trials`` maps a hypothesis to the keyword arguments of ``record``."""
    registry = registry or LedgerRegistry()
    new = all(L.family != family for L in registry.ledgers(list(registry._ledgers)))
    ledger = registry.open(scope, family, planned=planned or (max(1, len(trials)) if new else None), loss_horizon=horizon, smallest_effect=effect)
    for name, losses in (baselines or {}).items():
        ledger.record_baseline(name, losses)
    for key, facts in trials.items():
        ledger.record(key, **facts)
    ledger.close()
    return registry


def _grade(registry, key, scope="s", **kw):
    return VerifierNetwork(registry).run(Claim(key, kw.pop("produced_by", "researcher"), scope, **kw))


def _failed(report, verifier) -> set[str]:
    return {c.code for c in report.by_name()[verifier].checks if not c.passed}


def _status(report, verifier) -> S:
    return report.by_name()[verifier].status


# ------------------------------------------------------------------------------ calibration
@pytest.mark.parametrize("n,h", [(50, 1), (200, 10), (400, 20), (1000, 20)])
def test_the_mean_test_rejects_a_true_null_about_five_percent_of_the_time(n, h):
    rng = _rng(n)
    e = rng.standard_normal((4000, n + h - 1))
    c = np.cumsum(np.hstack([np.zeros((4000, 1)), e]), axis=1)
    overlapping = c[:, h:] - c[:, :-h]
    p = [stats.diebold_mariano(d, np.zeros(n), h)["p"] for d in overlapping]
    assert 0.035 < np.mean(np.array(p) < 0.05) < 0.07


def test_the_mean_test_finds_a_real_difference():
    d = _rng(1).normal(-0.2, 1, 1000)
    r = stats.diebold_mariano(d, np.zeros(1000), 1)
    assert r["p"] < 1e-4 and r["mean_diff"] == pytest.approx(d.mean())


def test_deflated_sharpe_by_hand():
    r = _rng(2).normal(0.1, 1, 500)
    sr, g3, g4 = r.mean() / r.std(ddof=1), sps.skew(r, bias=False), sps.kurtosis(r, fisher=False, bias=False)
    z = sr * math.sqrt(499) / math.sqrt(1 - g3 * sr + (g4 - 1) / 4 * sr**2)
    assert stats.deflated_sharpe(r, 1)["dsr"] == pytest.approx(sps.norm.cdf(z))
    z1, z2 = sps.norm.ppf(1 - 1 / 4), sps.norm.ppf(1 - 1 / (4 * math.e))
    assert stats.expected_max_sharpe(4, 500) == pytest.approx(((1 - stats.EULER_GAMMA) * z1 + stats.EULER_GAMMA * z2) / math.sqrt(499))
    noise = _rng(3).normal(size=(4000, 50, 250))  # the largest of 50 noise Sharpes, 4,000 times
    assert (noise.mean(2) / noise.std(2, ddof=1)).max(1).mean() == pytest.approx(stats.expected_max_sharpe(50, 250), rel=0.02)


def test_holm_and_bh_by_hand():
    p = {"a": 0.01, "b": 0.04, "c": 0.03}
    assert stats.holm(p) == pytest.approx({"a": 0.03, "c": 0.06, "b": 0.06})
    assert stats.bh_qvalues(p) == pytest.approx({"a": 0.03, "c": 0.04, "b": 0.04})


# ------------------------------------------------------------------------------ the ledger
def test_a_fact_is_written_once():
    ledger = TrialLedger("s", "lab")
    x = _rng(3).normal(size=60)
    ledger.record("a", p_value=0.2, losses=x)
    ledger.record("a", p_value=0.2, losses=x)  # the same again is harmless
    for other in ({"p_value": 0.01}, {"losses": x + 1}):
        with pytest.raises(ValueError, match="already recorded"):
            ledger.record("a", **other)
    ledger.record_baseline("naive", x)
    with pytest.raises(ValueError, match="already recorded"):
        ledger.record_baseline("naive", x * 1.5)
    assert ledger.n_hypotheses == 1


@pytest.mark.parametrize("bad", [np.nan, np.inf, -np.inf])
def test_a_missing_value_never_enters_the_ledger(bad):
    ledger, x = TrialLedger("s", "lab"), np.ones(60)
    x[7] = bad
    for kind in ("returns", "losses", "series"):
        with pytest.raises(ValueError, match="missing or infinite"):
            ledger.record("a", **{kind: x})
    with pytest.raises(ValueError, match="missing or infinite"):
        ledger.record_baseline("naive", x)


def test_the_ledger_refuses_what_it_cannot_mean():
    ledger = TrialLedger("s", "lab")
    ledger.record("a", losses=np.arange(60.0))
    for call in (lambda: ledger.record("b", losses=np.arange(59.0)), lambda: ledger.record_baseline("n", np.arange(59.0)),
                 lambda: ledger.record("b", outcome="abandoned"), lambda: ledger.record("b", "failed", p_value=0.5),
                 lambda: ledger.record("b", p_value=1.2), lambda: TrialLedger("s", ""),
                 *(lambda h=h: TrialLedger("s", "lab", loss_horizon=h) for h in (0, -5, 1.5, True)),
                 *(lambda d=d: TrialLedger("s", "lab", smallest_effect=d) for d in (0, -1, math.inf, math.nan))):
        with pytest.raises(ValueError):
            call()


def test_recorded_data_cannot_be_changed_afterwards():
    ledger, x = TrialLedger("s", "lab"), np.arange(60.0)
    ledger.record("a", losses=x)
    before = ledger.digest()
    x[0] = 99
    assert ledger.get("a", "losses")[0] == 0 and ledger.digest() == before
    with pytest.raises(ValueError):
        ledger.get("a", "losses")[0] = 99


def test_a_scope_opens_once_and_a_closed_one_takes_nothing():
    reg = _search({"a": {"p_value": 0.2}})
    with pytest.raises(ValueError, match="already has a ledger"):
        reg.open("s", "lab")
    for call in (lambda: reg.get("s").record("b", p_value=0.1), lambda: reg.get("s").record_baseline("n", [1.0])):
        with pytest.raises(ValueError, match="closed"):
            call()


# ------------------------------------------------------------------------------ N across searches
def test_one_family_is_one_search_however_it_is_split():
    reg = LedgerRegistry()
    for i in range(200):
        _search({"h": {"p_value": 0.004}}, scope=f"s{i}", registry=reg)
    report = _grade(reg, "h", "s0")
    assert report.verdict == "REJECTED" and _failed(report, "multiple_testing") == {"fwer"}


def test_rerunning_the_winner_elsewhere_inherits_every_try_behind_it():
    reg, rng = LedgerRegistry(), _rng(4)
    trials = [rng.normal(size=300) for _ in range(50)]
    for i, r in enumerate(trials):
        _search({"h": {"returns": r}}, scope=f"a{i}", family="A", registry=reg)
    # B re-runs A's winner at twice the leverage; C re-runs B's second trial. Both inherit A's 50.
    extra = rng.normal(size=300)
    _search({"w": {"returns": 2 * trials[7]}, "x": {"returns": extra}}, scope="b", family="B", registry=reg)
    _search({"w": {"returns": extra}}, scope="c", family="C", registry=reg)
    _search({"w": {"returns": rng.normal(size=300)}}, scope="d", family="D", registry=reg)
    n = {s: _grade(reg, "w", s).by_name()["ledger_provenance"].checks[0].details["n_hypotheses"] for s in "bcd"}
    assert n == {"b": 64, "c": 64, "d": 1}  # room for 53


def _adjusted(report) -> dict[str, float]:
    return {c.code: c.details["p_adjusted"] for c in report.by_name()["multiple_testing"].checks if "p_adjusted" in c.details}


def test_every_statistic_pays_for_tries_in_sibling_searches():
    rng = _rng(40)
    naive = rng.normal(1, 0.3, 400)
    facts = {"returns": rng.normal(0.1, 1, 400), "losses": naive - 0.006 + rng.normal(0, 0.1, 400)}
    alone = _grade(_search({"h": facts}, baselines={"naive": naive}), "h")
    reg = _search({"h": facts}, baselines={"naive": naive})
    for i in range(4):
        _search({"x": {"p_value": 0.5}}, scope=f"sibling{i}", registry=reg)
    sr0 = [c.details["sr0"] for a in (alone, _grade(reg, "h")) for c in a.by_name()["multiple_testing"].checks if c.code == "deflated_sharpe"]
    assert sr0[0] == 0 and sr0[1] == pytest.approx(stats.expected_max_sharpe(8, 400), rel=1e-4)  # room for 5
    alone, with_siblings = _adjusted(alone), _adjusted(_grade(reg, "h"))
    assert set(alone) == {"mean_return", "beats_baselines"}
    for code, p in alone.items():
        assert 0 < p < 0.2 and with_siblings[code] == pytest.approx(8 * p, rel=1e-4), code

    quiet = {"returns": rng.normal(0, 1, 400)}
    one = _adjusted(_grade(_search({"h": quiet}), "h", direction="null"))["equivalence"]
    two = _adjusted(_grade(_search({"h": quiet, "x": {"p_value": 0.5}}), "h", direction="null"))["equivalence"]
    assert 0 < one < 0.5 and two == pytest.approx(2 * one, rel=1e-4)


def test_every_statistic_uses_the_recorded_horizon():
    rng = _rng(41)
    naive = rng.normal(1, 0.3, 2000)
    facts = {"returns": rng.normal(0.02, 1, 2000), "losses": naive - 0.001 + rng.normal(0, 0.1, 2000)}
    for code, x in (("mean_return", facts["returns"]), ("beats_baselines", naive - facts["losses"])):
        for h in (1, 25):
            t = stats.mean_test(x, h)
            report = _grade(_search({"h": facts}, baselines={"naive": naive}, horizon=h), "h")
            assert _adjusted(report)[code] == pytest.approx(sps.t.sf(t["stat"], t["df"]), rel=1e-4)


def test_spa_scales_each_model_at_the_recorded_horizon():
    rng = _rng(53)  # with one model the scale cancels out, so use a smooth one and a rough one
    naive = rng.normal(1, 0.3, 2000)
    smooth = np.convolve(rng.normal(0, 1, 2024), np.ones(25) / 5, "valid")
    losses = np.column_stack([naive - 0.2 - smooth, naive - 0.02 + rng.normal(0, 1, 2000)])
    report = _grade(_search({"a": {"losses": losses[:, 0]}, "b": {"losses": losses[:, 1]}}, baselines={"naive": naive}, horizon=25), "a")
    got = next(c.details["p"] for c in report.by_name()["multiple_testing"].checks if c.code == "spa")
    right, wrong = (stats.spa_pvalue(naive, losses, horizon=h, block=25) for h in (25, 1))
    assert got == pytest.approx(right, abs=1e-6) and abs(right - wrong) > 0.005


def test_dependent_returns_can_pass_the_sharpe_and_still_fail_the_mean_test():
    rng = _rng(42)
    for _ in range(200):
        r = np.convolve(rng.normal(size=519), np.ones(20), "valid")
        report = _grade(_search({"h": {"returns": r}}, horizon=20), "h")
        if _failed(report, "multiple_testing") == {"mean_return"}:
            assert report.verdict == "REJECTED"
            return
    pytest.fail("no path separated the two tests")


def test_a_series_shared_by_two_searches_does_not_join_them():
    reg, x = LedgerRegistry(), _rng(5).normal(size=300)
    _search({"a": {"series": x, "p_value": 0.01}}, scope="a", family="A", registry=reg)
    _search({"b": {"series": x, "p_value": 0.01}}, scope="b", family="B", registry=reg)
    assert reg.related("a") == ["a"]


def test_a_producer_can_raise_n_but_not_lower_it():
    reg = _search({f"h{i}": {"p_value": 0.004 if i == 0 else 0.5} for i in range(5)})
    assert _status(_grade(reg, "h0"), "multiple_testing") == S.PASS
    assert _status(_grade(reg, "h0", declared_hypotheses=1), "multiple_testing") == S.PASS
    assert _status(_grade(reg, "h0", declared_hypotheses=100), "multiple_testing") == S.FAIL


def test_failed_fits_count():
    trials = {"h": {"p_value": 0.01}} | {f"f{i}": {"outcome": "failed"} for i in range(9)}
    report = _grade(_search(trials), "h")
    assert _failed(report, "multiple_testing") == {"fwer"}  # 0.01 x 10
    assert _grade(_search(trials), "f0").verdict == "INCOMPLETE"


# ------------------------------------------------------------------------------ mined noise
def test_the_best_of_many_noise_strategies_is_rejected():
    rng, passed = _rng(6), 0
    for _ in range(40):
        r = {f"h{i}": {"returns": rng.standard_t(4, 250)} for i in range(50)}
        best = max(r, key=lambda k: stats.sharpe(r[k]["returns"]))
        passed += _grade(_search(r), best).verdict.startswith("VERIFIED")
    assert passed <= 5  # 5% of 40 is 2; 6 or more would happen 1.4% of the time


def test_padding_a_search_with_near_copies_does_not_shrink_the_correction():
    rng = _rng(7)
    r = {f"h{i}": {"returns": rng.normal(size=250)} for i in range(50)}
    best = max(r, key=lambda k: stats.sharpe(r[k]["returns"]))
    base = r["h0"]["returns"]
    clones = {f"c{i}": {"returns": base * (1 + i / 1000) + 1e-9 * rng.normal(size=250)} for i in range(500)}
    plain = _grade(_search(r), best).by_name()["multiple_testing"].checks
    padded = _grade(_search(r | clones), best).by_name()["multiple_testing"].checks
    assert padded[0].details["sr0"] > plain[0].details["sr0"] and padded[1].details["p_adjusted"] >= plain[1].details["p_adjusted"]
    assert not padded[0].passed


def test_a_sound_strategy_is_not_punished_for_bad_neighbours():
    """The spread of genuinely losing trials is not luck (a published deflated Sharpe reads it as such)."""
    rng, passed = _rng(43), 0
    for _ in range(20):
        trials = {f"bad{i}": {"returns": rng.normal(rng.uniform(-0.3, 0), 1, 1000)} for i in range(49)}
        passed += _grade(_search(trials | {"good": {"returns": rng.normal(0.22, 1, 1000)}}), "good").verdict == "VERIFIED_PARTIAL"
    assert passed >= 18


def test_a_sound_model_is_not_hidden_by_a_noisy_neighbour():
    rng, passed = _rng(44), 0
    for _ in range(20):
        naive = rng.normal(1, 0.3, 500)
        good = naive - 0.05 + rng.normal(0, 0.15, 500)
        junk = naive + rng.normal(0, 1.5, 500)
        passed += not _failed(_grade(_search({"good": {"losses": good}, "junk": {"losses": junk}}, baselines={"naive": naive}), "good"), "multiple_testing")
    assert passed >= 18


def test_the_best_of_many_noise_forecasters_is_rejected():
    rng, passed = _rng(8), 0
    for _ in range(20):
        naive = rng.normal(1, 0.3, 400)
        m = {f"h{i}": {"losses": naive + rng.normal(0, 0.1, 400)} for i in range(20)}
        best = min(m, key=lambda k: m[k]["losses"].mean())
        passed += _grade(_search(m, baselines={"naive": naive}), best).verdict.startswith("VERIFIED")
    assert passed <= 3


def test_a_noise_model_does_not_pass_beside_a_real_one():
    rng = _rng(9)
    naive = rng.normal(1, 0.3, 500)
    reg = _search({"real": {"losses": naive - 0.1 + rng.normal(0, 0.1, 500)}, "noise": {"losses": naive + rng.normal(0, 0.1, 500)}},
                  baselines={"naive": naive})
    assert _grade(reg, "real").verdict == "VERIFIED_PARTIAL"
    report = _grade(reg, "noise")
    # SPA says only that some model is better; Diebold-Mariano is what refuses this one.
    assert report.verdict == "REJECTED" and _failed(report, "multiple_testing") == {"beats_baselines"}


def test_spa_refuses_a_family_with_no_better_model():
    rng = _rng(10)
    naive = rng.normal(1, 0.3, 500)
    reg = _search({f"h{i}": {"losses": naive + rng.normal(0, 0.1, 500)} for i in range(10)}, baselines={"naive": naive})
    assert "spa" in _failed(_grade(reg, "h0"), "multiple_testing")


def test_a_model_must_beat_the_hardest_baseline():
    rng = _rng(11)
    naive = rng.normal(1, 0.3, 500)
    reg = _search({"h": {"losses": naive - 0.1}}, baselines={"naive": naive + rng.normal(0, 0.1, 500), "strong": naive - 0.2})
    report = _grade(reg, "h")
    assert _failed(report, "baseline_dominance") == {"beats:strong"}
    assert {"beats_baselines", "spa"} == _failed(report, "multiple_testing")


def test_a_model_identical_to_its_baseline_is_no_improvement():
    x = _rng(12).normal(1, 0.3, 200)
    report = _grade(_search({"h": {"losses": x}}, baselines={"naive": x}), "h")
    assert report.verdict == "REJECTED" and _failed(report, "baseline_dominance") == {"beats:naive"}


def test_overlapping_returns_are_not_counted_as_independent():
    passed = {}
    for h in (1, 20):
        rng = _rng(13)
        paths = [np.convolve(rng.normal(size=1019), np.ones(20), "valid") for _ in range(100)]
        passed[h] = sum(_grade(_search({"h": {"returns": r}}, horizon=h), "h").verdict.startswith("VERIFIED") for r in paths)
    assert passed[20] <= 11  # 5% of 100, with room for chance
    assert passed[1] > passed[20]


# ------------------------------------------------------------------------------ what the ledger holds is graded
def test_a_failing_statistic_cannot_be_left_out():
    r = _rng(14).normal(0.2, 1, 500)
    assert _grade(_search({"h": {"returns": r}}), "h").verdict == "VERIFIED_PARTIAL"
    assert _grade(_search({"h": {"returns": r, "p_value": 0.084}}), "h").verdict == "REJECTED"


def test_returns_are_never_read_as_losses():
    rng = _rng(15)
    naive = rng.normal(1, 0.3, 500)
    reg = _search({"h": {"returns": rng.normal(0.2, 1, 500), "losses": naive * 1.3}}, baselines={"naive": naive})
    assert {"beats_baselines", "spa"} == _failed(_grade(reg, "h"), "multiple_testing")


@pytest.mark.parametrize("facts,baselines,what", [
    ({}, {}, "recorded p-value, returns or losses"),
    ({"losses": np.linspace(0, 1, 200)}, {}, "baseline losses"),
    ({"losses": np.linspace(0, 1, 49)}, {"naive": np.linspace(1, 2, 49)}, "at least 50 origins"),
    ({"returns": np.linspace(0, 1, 49)}, {}, "at least 50 returns"),
    ({"returns": np.full(100, 0.1)}, {}, "returns that vary"),
])
def test_a_missing_input_is_named_and_never_passes(facts, baselines, what):
    report = _grade(_search({"h": facts}, baselines=baselines), "h")
    result = report.by_name()["multiple_testing"]
    assert result.status == S.NOT_MEASURED and what in " ".join(result.missing)
    assert not report.verdict.startswith("VERIFIED")


def test_spa_needs_the_losses_of_every_trial():
    rng = _rng(16)
    naive = rng.normal(1, 0.1, 200)
    report = _grade(_search({"h": {"losses": naive - 1}, "other": {"p_value": 0.5}}, baselines={"naive": naive}), "h")
    assert "every evaluated hypothesis (1 lack" in " ".join(report.by_name()["multiple_testing"].missing)
    assert report.verdict == "INCOMPLETE"


def test_a_horizon_needs_twenty_separate_windows():
    x = _rng(17).normal(1, 0.1, 399)
    facts = {"h": {"losses": x - 1}}
    assert _status(_grade(_search(facts, baselines={"naive": x}, horizon=20), "h"), "baseline_dominance") == S.NOT_MEASURED
    assert _status(_grade(_search(facts, baselines={"naive": x}, horizon=19), "h"), "baseline_dominance") != S.NOT_MEASURED


# ------------------------------------------------------------------------------ null claims
def test_a_null_claim_needs_evidence_of_absence():
    quiet, real = _rng(18).normal(0, 1, 2000), _rng(18).normal(0.5, 1, 2000)
    assert _grade(_search({"h": {"returns": quiet, "p_value": 0.8}}), "h", direction="null").verdict == "VERIFIED_PARTIAL"
    report = _grade(_search({"h": {"returns": real, "p_value": 1e-10}}), "h", direction="null")
    assert report.verdict == "REJECTED" and _failed(report, "multiple_testing") == {"no_evidence_against", "equivalence"}
    # A large p alone, or a sample too small to have seen the effect, shows nothing.
    assert _grade(_search({"h": {"p_value": 0.8}}), "h", direction="null").verdict == "INCOMPLETE"
    assert "equivalence" in _failed(_grade(_search({"h": {"returns": quiet[:60]}}), "h", direction="null"), "multiple_testing")


def test_a_null_claim_about_losses_is_not_graded():
    x = _rng(19).normal(1, 0.1, 400)
    report = _grade(_search({"h": {"losses": x}}, baselines={"naive": x}), "h", direction="null")
    assert _status(report, "multiple_testing") == _status(report, "baseline_dominance") == S.NOT_MEASURED
    # Returns that pass the equivalence test do not make up for losses nobody tested.
    both = _search({"h": {"losses": x, "returns": _rng(19).normal(0, 0.001, 400) * np.tile([1, -1], 200)}}, baselines={"naive": x})
    result = _grade(both, "h", direction="null").by_name()["multiple_testing"]
    assert result.status == S.NOT_MEASURED and all(c.passed for c in result.checks) and result.checks


# ------------------------------------------------------------------------------ the other verifiers
def test_power_uses_the_recorded_sample_and_effect():
    def power(n, horizon=1, effect=0.2, **kw):
        return _grade(_search({"h": {"returns": _rng(20).normal(size=n)}}, horizon=horizon, effect=effect), "h", **kw)

    assert _status(power(1000), "statistical_power") == S.PASS
    for report, short_of in ((power(100), "power 0.5"), (power(1000, horizon=20), "power 0.2"),  # 50 separate windows, not 1000
                             (power(29, effect=5), "29 separate"), (power(1000, effect=None), "smallest effect"),
                             (power(100, direction="null"), "smallest detectable")):
        result = report.by_name()["statistical_power"]
        assert result.status == S.NOT_MEASURED and short_of in " ".join(result.missing), short_of


def test_declaring_a_smallest_effect_never_hurts_a_claim():
    naive = _rng(45).normal(1, 0.3, 5000)
    facts = {"h": {"losses": naive - 0.2 + _rng(46).normal(0, 0.1, 5000)}}
    verdicts = {_grade(_search(facts, baselines={"naive": naive}, horizon=20, effect=d), "h").verdict for d in (None, 0.1)}
    assert verdicts == {"VERIFIED_PARTIAL"}


def _ar1(rng, phi, n=400):
    x = rng.normal(size=n)
    for t in range(1, n):
        x[t] += phi * x[t - 1]
    return x


def test_stationarity_and_breaks():
    def status(x, verifier, **kw):
        return _status(_grade(_search({"h": {"series": x}}), "h", **kw), verifier)

    rng = _rng(21)
    stable, walk = _ar1(rng, 0.5), np.cumsum(rng.normal(size=400))
    shift = np.r_[rng.normal(0, 1, 200), rng.normal(1.5, 1, 200)]
    assert status(stable, "stationarity") == status(stable, "structural_break") == S.PASS
    assert status(walk, "stationarity") == S.FAIL
    # A stricter alpha must not loosen a test that passes by not rejecting.
    assert status(shift, "structural_break") == status(shift, "structural_break", alpha=0.001) == S.FAIL
    assert status(stable[:59], "stationarity") == status(np.ones(100), "structural_break") == S.NOT_MEASURED


@pytest.mark.parametrize("name,value,verifier,code", [
    ("unit_root", {"adf_p": 0.2, "kpss_p": 0.1}, "stationarity", "adf"),
    ("unit_root", {"adf_p": 0.001, "kpss_p": 0.01}, "stationarity", "kpss"),
    ("sup_f", {"sup_f": 5.87, "break_index": 100}, "structural_break", "qlr"),
    ("cusum", 0.04, "structural_break", "cusum"),
])
def test_each_stability_test_can_refuse_alone(monkeypatch, name, value, verifier, code):
    x = _ar1(_rng(21), 0.5)
    monkeypatch.setattr(stats, name, lambda *a: value)
    assert _failed(_grade(_search({"h": {"series": x}}), "h"), verifier) == {code}


def test_the_break_scan_covers_the_middle_seventy_percent():
    for at in (70, 330):
        y = np.r_[np.zeros(at), np.ones(400 - at)] * 3 + _rng(43).normal(size=400)
        assert abs(stats.sup_f(y, np.ones((400, 1)))["break_index"] - at) <= 2


@pytest.mark.parametrize("phi", [0.0, 0.5, 0.8])
def test_ordinary_autocorrelation_is_not_called_a_break(phi):
    rng = _rng(22)
    rejected = sum(_status(_grade(_search({"h": {"series": _ar1(rng, phi)}}), "h"), "structural_break") == S.FAIL for _ in range(60))
    assert rejected <= 12  # two tests at 5% each


def _parameter(**kw):
    return ParameterIdentifiability().verify(Claim("h", "lab", parameters=(Parameter("eta", kw.pop("estimate", 0.5), **kw),)))


def test_identifiability():
    grid = np.linspace(0, 1, 21)
    peaked, flat, broken = -50 * (grid - 0.5) ** 2, -0.1 * (grid - 0.5) ** 2, np.full(21, np.nan)
    box = {"lower_bound": 0.0, "upper_bound": 1.0}
    assert _parameter(**box, se=0.05, profile_grid=grid, profile_loglik=peaked).status == S.PASS
    for bad in ({"profile_loglik": flat}, {"profile_loglik": broken}, {"profile_loglik": peaked[:5]}):
        assert _parameter(**box, profile_grid=grid, **bad).status == S.FAIL
    assert _parameter(**box, estimate=0.0, se=0.1).status == S.FAIL
    assert _parameter(estimate=2.0, lower_bound=2.0, se=0.1).status == S.FAIL  # on its only bound
    assert _parameter(estimate=2.0, upper_bound=2.0, se=0.1).status == S.FAIL
    assert _parameter(se=math.nan).status == S.FAIL
    # A small parameter known precisely is off its bound; one as near as its own error is not.
    for bounds in ({"lower_bound": 0.0}, box):
        assert _parameter(**bounds, estimate=2e-6, se=3e-7).status == S.PASS
        assert _parameter(**bounds, estimate=2e-6, se=3e-5).status == S.FAIL
    assert _parameter(**box).status == S.NOT_MEASURED  # inside its box says nothing about uncertainty


def test_hawkes_adapter_reuses_the_d041_box():
    fit = {"baseline": np.array([0.2]), "alpha": np.array([[0.05]]), "beta": float(np.exp(-2.3)), "log_parameter_covariance": None}
    res = ParameterIdentifiability().verify(Claim("h", "lab", parameters=hawkes_parameters(fit)))
    assert res.status == S.FAIL and {c.code for c in res.checks if not c.passed} == {"interior:log_beta"}


def test_plausibility_rules_need_reasons_and_bite():
    with pytest.raises(ValueError):
        PlausibilityRule("sharpe", 1.0, upper=3.0, reason="")

    def grade(value):
        rule = PlausibilityRule("beta", value, lower=-3, upper=3, reason="a market beta outside +-3 is implausible here")
        return EconomicPlausibility().verify(Claim("h", "lab", plausibility=(rule,))).status

    assert grade(0.9) == S.PASS and grade(5.2) == grade(-5.2) == grade(math.nan) == S.FAIL


def test_complexity_penalises_size():
    def grade(**kw):
        return TheoryComplexity().verify(Claim("h", "lab", equation=Equation(**kw)))

    good = dict(n_terms=2, n_params=2, loglik=-100.0, n_obs=500, baseline_n_params=1, baseline_loglik=-130.0)
    assert grade(**good).status == S.PASS
    big = grade(**good | {"n_terms": 9, "n_params": 9, "baseline_loglik": -101.0})
    assert {c.code for c in big.checks if not c.passed} == {"terms", "bic"}
    assert grade(**good | {"baseline_loglik": None}).status == S.NOT_MEASURED
    for bad in ({"loglik": math.nan}, {"baseline_loglik": math.inf}, {"n_obs": 0}):
        with pytest.raises(ValueError):
            Equation(**good | bad)


# ------------------------------------------------------------------------------ the network
def test_a_sound_preregistered_claim_gets_through():
    r = _rng(23).normal(0.2, 1, 750)
    reg = _search({"h": {"returns": r, "series": r, "p_value": float(sps.ttest_1samp(r, 0).pvalue)}})
    report = _grade(reg, "h")
    assert report.verdict == "VERIFIED_PARTIAL"
    assert {v for v, x in report.by_name().items() if x.status == S.PASS} == {
        "ledger_provenance", "multiple_testing", "statistical_power", "stationarity", "structural_break"}
    assert _grade(reg, "h", alpha=1e-9).verdict == "REJECTED"


def test_every_verifier_measured_is_verified():
    rng = _rng(24)
    naive = rng.normal(1, 0.3, 750)
    r = rng.normal(0.2, 1, 750)
    reg = _search({"h": {"returns": r, "series": r, "losses": naive - 0.1 + rng.normal(0, 0.1, 750), "p_value": 1e-6}}, baselines={"naive": naive})
    report = _grade(reg, "h", parameters=(Parameter("eta", 0.5, 0.0, 1.0, se=0.05),),
                    plausibility=(PlausibilityRule("beta", 0.9, upper=3, reason="market beta"),),
                    equation=Equation(2, 2, -100.0, 500, 1, -130.0))
    assert report.verdict == "VERIFIED" and report.to_dict()["counts"]["pass"] == 9


def test_declarations_alone_do_not_lift_a_claim():
    declared = {"parameters": (Parameter("eta", 0.5, 0.0, 1.0, se=0.05),), "equation": Equation(2, 2, -100.0, 500, 1, -130.0),
                "plausibility": (PlausibilityRule("beta", 0.9, upper=3, reason="market beta"),)}
    assert _grade(_search({"h": {"p_value": 1e-6}}), "h", **declared).verdict == "INCOMPLETE"


def test_a_claim_needs_a_closed_recorded_search():
    reg = LedgerRegistry()
    key = reg.open("s", "lab").record({"b": 1, "a": 2}, p_value=1e-6)
    assert key == '{"a": 2, "b": 1}'
    report = _grade(reg, key)
    assert report.verdict == "INCOMPLETE" and "still open in s" in report.by_name()["ledger_provenance"].missing[0]
    reg.get("s").close()
    assert _status(_grade(reg, key), "ledger_provenance") == S.PASS
    assert _failed(_grade(reg, "never run"), "ledger_provenance") == {"recorded"}
    assert _grade(reg, key, "elsewhere").verdict == _grade(None, key).verdict == "INCOMPLETE"
    # A sibling search of the same family still running at the first grading would change N.
    other = _search({"a": {"p_value": 0.5}})
    other.open("s2", "lab")
    assert _status(_grade(other, "a"), "ledger_provenance") == S.NOT_MEASURED


def _round(report) -> tuple[int, int]:
    d = report.by_name()["ledger_provenance"].checks[0].details
    return d["round"], d["n_hypotheses"]


def test_a_verdict_never_changes_and_later_tries_pay_more():
    reg = _search({f"h{i}": {"p_value": 0.002 if i == 0 else 0.5} for i in range(10)})
    first = _grade(reg, "h0")
    assert _round(first) == (1, 10) and _status(first, "multiple_testing") == S.PASS
    seen = []
    for k in range(30):
        _search({"h": {"p_value": 0.5}}, scope=f"later{k}", registry=reg)
        seen.append(_round(_grade(reg, "h", f"later{k}")))
    assert seen == [(2, 20)] * 10 + [(3, 40)] * 20
    assert _grade(reg, "h0").to_dict() == first.to_dict()
    # The first round's winner, run again alone, pays for everything tried since.
    _search({"again": {"p_value": 0.002}}, scope="again", registry=reg)
    assert _failed(_grade(reg, "again", "again"), "multiple_testing") == {"fwer"}


def test_the_plan_is_fixed_before_the_first_trial():
    reg = LedgerRegistry()
    reg.open("a", "lab", planned=10)
    reg.open("b", "lab")
    with pytest.raises(ValueError, match="already started with a plan of 10"):
        reg.open("c", "lab", planned=100)
    reg.open("d", "unplanned")
    with pytest.raises(ValueError, match="plan of 1"):
        reg.open("e", "unplanned", planned=50)
    for bad in (0, 1.5, True):
        with pytest.raises(ValueError):
            reg.open("f", "other", planned=bad)
    assert _round(_grade(_search({f"h{i}": {"p_value": 0.5} for i in range(5)}, planned=1), "h0")) == (4, 8)


def test_a_second_family_cannot_plan_around_a_known_winner():
    rng = _rng(54)
    naive, trials = rng.normal(1, 0.3, 400), {}
    for k in range(20):
        trials[f"h{k}"] = {"losses": naive + rng.normal(0, 0.1, 400)}
    reg = _search(trials, baselines={"naive": naive}, planned=1)
    _search({"again": trials["h7"]}, baselines={"naive": naive}, scope="b", family="B", planned=21, registry=reg)
    assert _round(_grade(reg, "again", "b")) == (6, 32) and _round(_grade(reg, "h7")) == (6, 32)


def test_the_rounds_never_spend_more_than_alpha():
    for planned in (1, 10):
        rounds = [Round.for_tries(n, planned) for n in range(1, 5000)]
        assert all(r.capacity >= n for n, r in enumerate(rounds, 1))
        assert 0.6 < sum(r.spend / r.capacity for r in rounds) <= 1


def _lucky_families(planned, families=3000, tries=200) -> float:
    """Noise, graded the moment trial k would pass. This is the best possible choice of when to stop."""
    level = np.array([0.05 * r.spend / r.capacity for r in (Round.for_tries(k, planned) for k in range(1, tries + 1))])
    return float((_rng(50).random((families, tries)) < level).any(1).mean())


def test_stopping_at_a_lucky_moment_does_not_beat_the_correction():
    assert _lucky_families(1) < 0.06 and _lucky_families(50) < 0.06
    # The same through the network: look after every trial, and close and grade once one would pass.
    rng, lucky = _rng(47), 0
    for _ in range(150):
        trials = {}
        for k in range(1, 41):
            trials[f"h{k}"] = {"p_value": float(rng.random())}
            if trials[f"h{k}"]["p_value"] < 0.05 * Round.for_tries(k, 1).spend / k:
                report = _grade(_search(trials, planned=1), f"h{k}")
                lucky += _status(report, "multiple_testing") == S.PASS
                break
    assert lucky <= 13  # 5% of 150 is 7.5; 14 or more would happen 2% of the time


def test_every_statistic_pays_the_rounds_share_of_alpha():
    rng = _rng(51)
    naive = rng.normal(1, 0.3, 400)
    ledger = _search({"h": {"returns": rng.normal(0.3, 1, 400), "losses": naive - 0.05 + rng.normal(0, 0.1, 400), "p_value": 1e-6}},
                     baselines={"naive": naive}).get("s")
    claim = Claim("h", "researcher", "s")
    assert MultipleTesting().verify(claim, Evidence(ledger, 1, 1.0)).status == S.PASS
    broke = MultipleTesting().verify(claim, Evidence(ledger, 1, 1e-30))
    assert {c.code for c in broke.checks if not c.passed} == {"fwer", "deflated_sharpe", "mean_return", "beats_baselines"}


@pytest.mark.parametrize("copy", [lambda x: x.astype(np.float32), lambda x: -x, lambda x: 3 * x + 1, lambda x: np.round(x, 3)])
def test_a_disguised_copy_of_a_trial_still_links_two_families(copy):
    reg, x = LedgerRegistry(), _rng(48).normal(size=1000)
    _search({"a": {"returns": x}}, scope="a", family="A", registry=reg)
    _search({"b": {"losses": copy(x)}}, scope="b", family="B", registry=reg)
    _search({"c": {"returns": x + _rng(49).normal(0, 0.1, 1000)}}, scope="c", family="C", registry=reg)
    for s in "de":  # two strategies that never trade are not one trial
        _search({s: {"returns": np.full(1000, 0.1)}}, scope=s, family=s, registry=reg)
    assert reg.related("a") == ["a", "b"] and reg.related("d") == ["d"]


def test_two_weak_forecasters_of_one_target_are_two_trials():
    reg, rng = LedgerRegistry(), _rng(52)
    y = rng.normal(size=1000)
    for s in "ab":
        _search({s: {"losses": (y - 0.02 * rng.normal(size=1000)) ** 2}}, scope=s, family=s, registry=reg)
    assert reg.related("a") == ["a"]


def test_the_network_owns_alpha_and_refuses_self_grading():
    for loose in (0.10, 0.99, 0.0):
        with pytest.raises(ValueError):
            Claim("h", "lab", alpha=loose)
    assert Claim("h", "lab", alpha=float(np.float32(0.05)))
    with pytest.raises(ValueError):
        Claim("h", "lab", direction="up")

    class Loose(Claim):
        def __post_init__(self):
            pass

    reg = _search({"h": {"p_value": 1e-6}})
    with pytest.raises(TypeError):
        VerifierNetwork(reg).run(Loose("h", "lab", "s", alpha=0.99))
    forged = Claim("h", "lab", "s")
    object.__setattr__(forged, "alpha", 0.99)
    with pytest.raises(ValueError):
        VerifierNetwork(reg).run(forged)
    for name in ("multiple_testing", "ledger_provenance"):
        with pytest.raises(SelfGradingError):
            _grade(reg, "h", produced_by=name)
