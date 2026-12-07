"""U7 verifier network: every verifier passes a sound claim and fails its sabotaged twin."""

from __future__ import annotations

import numpy as np
import pytest
from scipy import stats as sps

from src.verifier_network import (
    BaselineDominance,
    Claim,
    EconomicPlausibility,
    Equation,
    MultipleTesting,
    Parameter,
    ParameterIdentifiability,
    PlausibilityRule,
    SelfGradingError,
    StatisticalPower,
    Stationarity,
    StructuralBreak,
    TheoryComplexity,
    TrialLedger,
    VerifierNetwork,
    leaks,
    purged_kfold,
    purged_walk_forward,
)
from src.verifier_network.adapters import hawkes_parameters
from src.verifiers.core import VerificationStatus as S

def _rng(seed: int = 20261207) -> np.random.Generator:
    """A seeded generator per test, so results do not depend on which tests ran first."""
    return np.random.default_rng(seed)


def _claim(**kw) -> Claim:
    return Claim(claim_id=kw.pop("claim_id", "c"), produced_by=kw.pop("produced_by", "researcher"), **kw)


# --------------------------------------------------------------------------- power
def test_power_pass_fail_and_missing():
    v = StatisticalPower()
    assert v.verify(_claim(n_obs=1000, smallest_effect_of_interest=0.2)).status == S.PASS
    assert v.verify(_claim(n_obs=50, smallest_effect_of_interest=0.2)).status == S.FAIL
    null = v.verify(_claim(direction="null", n_obs=50, smallest_effect_of_interest=0.2))
    assert null.status == S.FAIL and any(c.code == "null_mde" and not c.passed for c in null.checks)
    missing = v.verify(_claim(n_obs=50))
    assert missing.status == S.NOT_MEASURED and "smallest_effect_of_interest" in missing.missing


# --------------------------------------------------------------------------- multiple testing
def _mined(n_trials: int, t: int = 750, seed: int = 20261207):
    """The best of ``n_trials`` skill-less strategies. The harness records every trial's p, Sharpe
    and returns fingerprint in the ledger as it evaluates it."""
    rets = _rng(seed).normal(0, 0.01, size=(t, n_trials))
    sharpes = rets.mean(0) / rets.std(0, ddof=1)
    best = int(np.argmax(sharpes))
    ledger = TrialLedger("mined")
    keys = [ledger.record({"strategy": i}, p_value=float(sps.ttest_1samp(rets[:, i], 0).pvalue),
                          sharpe=float(sharpes[i]), data=rets[:, i]) for i in range(n_trials)]
    p = float(sps.ttest_1samp(rets[:, best], 0).pvalue)
    return rets[:, best], sharpes, best, ledger, p, keys[best]


def _losses(n_models: int, *, seed: int = 1, real: bool = False, t: int = 600):
    """Per-origin losses for ``n_models`` tried forecasters; with ``real`` the last one is genuinely better."""
    rng = _rng(seed)
    base = rng.normal(1.0, 0.3, t) ** 2
    cols = [base + rng.normal(0, 0.1, t) for _ in range(n_models - int(real))]
    if real:
        cols.append(base * 0.7)
    trials = np.column_stack(cols)
    ledger = TrialLedger("forecasters")
    keys = [ledger.record({"m": j}, data=trials[:, j]) for j in range(n_models)]
    return base, trials, ledger, keys


def test_data_mined_winner_is_rejected():
    r, sharpes, best, ledger, p, key = _mined(200)
    assert p < 0.05  # the winner looks significant on its own
    res = MultipleTesting().verify(_claim(claim_id=key, p_value=p, ledger=ledger, n_hypotheses_declared=200,
                                          sharpe=sharpes[best], trial_sharpes=sharpes, returns=r))
    by = {c.code: c.passed for c in res.checks}
    assert res.status == S.FAIL and by["fwer"] is False and by["deflated_sharpe"] is False


def test_under_reported_search_is_caught():
    _, _, _, ledger, p, key = _mined(50)
    res = MultipleTesting().verify(_claim(claim_id=key, p_value=p, ledger=ledger, n_hypotheses_declared=1))
    assert any(c.code == "ledger_count" and not c.passed for c in res.checks)


def test_planted_signal_survives_correction():
    rng = _rng()
    noise = rng.normal(0, 0.01, size=(750, 49))
    r = rng.normal(0.004, 0.01, size=750)
    ledger = TrialLedger("planted")
    for i in range(49):
        ledger.record({"s": i}, p_value=float(sps.ttest_1samp(noise[:, i], 0).pvalue),
                      sharpe=float(noise[:, i].mean() / noise[:, i].std(ddof=1)), data=noise[:, i])
    p = float(sps.ttest_1samp(r, 0).pvalue)
    key = ledger.record("signal", p_value=p, sharpe=float(r.mean() / r.std(ddof=1)), data=r)
    res = MultipleTesting().verify(_claim(claim_id=key, p_value=p, ledger=ledger, n_hypotheses_declared=50,
                                          sharpe=float(r.mean() / r.std(ddof=1)), returns=r))
    assert res.status == S.PASS, res.to_dict()


def test_one_preregistered_test_passes_with_a_one_entry_ledger():
    r = _rng(9).normal(0.004, 0.01, size=500)
    p = float(sps.ttest_1samp(r, 0).pvalue)
    ledger = TrialLedger("prereg")
    key = ledger.record("the one test", p_value=p, sharpe=float(r.mean() / r.std(ddof=1)), data=r)
    res = MultipleTesting().verify(_claim(claim_id=key, p_value=p, ledger=ledger, sharpe=float(r.mean() / r.std(ddof=1)),
                                          returns=r))
    assert res.status == S.PASS, res.to_dict()


def test_spa_over_noise_models_fails_and_real_model_passes():
    base, noise, ledger, keys = _losses(20)
    res = MultipleTesting(spa_reps=500).verify(_claim(claim_id=keys[0], ledger=ledger, trial_losses=noise,
                                                      baseline_losses={"naive": base}))
    assert res.status == S.FAIL
    base, better, ledger, keys = _losses(21, real=True)
    ok = MultipleTesting(spa_reps=500).verify(_claim(claim_id=keys[-1], ledger=ledger, trial_losses=better,
                                                     model_losses=better[:, -1], baseline_losses={"naive": base}))
    assert ok.status == S.PASS, ok.to_dict()


def test_spa_columns_must_be_the_ledgers_trials():
    base, noise, ledger, keys = _losses(50, seed=4)
    winner = int(np.argmin(noise.mean(0)))
    junk = np.column_stack([noise[:, winner]] + [base * 2.0] * 49)  # the winner plus easy-to-beat junk
    res = MultipleTesting(spa_reps=300).verify(_claim(claim_id=keys[winner], ledger=ledger, trial_losses=junk,
                                                      baseline_losses={"naive": base}))
    assert res.status == S.FAIL and any(c.code == "loss_columns_match_ledger" and not c.passed for c in res.checks)
    assert all(c.code != "spa" for c in res.checks)


def test_spa_needs_a_loss_fingerprint_for_every_hypothesis_and_a_baseline():
    base, noise, ledger, keys = _losses(20, seed=3)
    for i in range(180):
        ledger.record({"untracked": i})  # evaluated, but its losses were never fingerprinted
    res = MultipleTesting(spa_reps=200).verify(_claim(claim_id=keys[0], ledger=ledger, trial_losses=noise,
                                                      baseline_losses={"naive": base}))
    assert res.status == S.NOT_MEASURED and any("loss fingerprint for every evaluated" in m for m in res.missing)
    res = MultipleTesting().verify(_claim(claim_id=keys[0], ledger=ledger, trial_losses=noise))
    assert res.status != S.PASS and any("baseline_losses" in m for m in res.missing)


def test_a_mined_forecaster_with_only_model_losses_is_not_passed():
    base, noise, ledger, keys = _losses(500, seed=5)
    winner = int(np.argmin(noise.mean(0)))
    res = MultipleTesting().verify(_claim(claim_id=keys[winner], ledger=ledger, n_hypotheses_declared=500,
                                          model_losses=noise[:, winner], baseline_losses={"naive": base}))
    assert res.status == S.NOT_MEASURED and any("selection-aware" in m for m in res.missing)


def _ledger(fam: dict[str, float]) -> TrialLedger:
    ledger = TrialLedger("family")
    for k, v in fam.items():
        ledger.record(k, p_value=v)
    return ledger


def test_family_holm_and_bh_come_from_the_ledger():
    fam = {"c": 0.004, "b": 0.03, "a": 0.2}
    res = MultipleTesting().verify(_claim(claim_id="c", p_value=0.004, ledger=_ledger(fam), n_hypotheses_declared=3))
    assert res.status == S.PASS and "ledger" in {c.code: c.message for c in res.checks}["fwer"]
    fam_big = fam | {f"x{i}": 0.5 for i in range(40)}
    assert MultipleTesting().verify(_claim(claim_id="c", p_value=0.004, ledger=_ledger(fam_big))).status == S.FAIL


def test_padding_the_family_with_fake_small_p_values_does_not_help():
    # A producer-supplied family padded with 99 fake 1e-10 p-values. The ledger holds only the
    # claim's own p, so the correction is Bonferroni with N = 100 and the supplied family is refuted.
    ledger = TrialLedger("search")
    ledger.record("c", p_value=0.04)
    for i in range(99):
        ledger.record({"model": i})
    fam = {"c": 0.04} | {f"x{i}": 1e-10 for i in range(99)}
    res = MultipleTesting().verify(_claim(claim_id="c", p_value=0.04, family_p_values=fam, ledger=ledger))
    fwer = next(c for c in res.checks if c.code == "fwer")
    assert res.status == S.FAIL and not fwer.passed and fwer.details["adjusted_p"] == 1.0


def test_a_claimed_p_that_differs_from_the_ledger_fails():
    ledger = _ledger({"c": 0.9, "d": 0.5})
    res = MultipleTesting().verify(_claim(claim_id="c", p_value=0.001, ledger=ledger,
                                          family_p_values={"c": 0.001, "d": 0.5}))
    failed = {c.code for c in res.checks if not c.passed}
    assert res.status == S.FAIL and {"p_matches_ledger", "family_matches_ledger"} <= failed


def test_a_claimed_p_the_ledger_never_recorded_is_not_graded():
    ledger = TrialLedger("no p")
    for i in range(100):
        ledger.record({"m": i})
    res = MultipleTesting().verify(_claim(claim_id=json_key({"m": 0}), p_value=1e-9, ledger=ledger))
    assert res.status == S.NOT_MEASURED and all(c.code != "fwer" for c in res.checks)


def json_key(config: dict) -> str:
    import json

    return json.dumps(config, sort_keys=True, default=str)


def test_rerunning_a_hypothesis_keeps_its_largest_p():
    ledger = TrialLedger("rerun")
    ledger.record("c", p_value=0.2)
    ledger.record("c", p_value=0.001)
    assert ledger.n_hypotheses == 1 and ledger.p_values == {"c": 0.2}
    with pytest.raises(ValueError):
        ledger.record("d", p_value=1.5)


def test_deflated_sharpe_never_reads_missing_trials_as_zero():
    r, sharpes, best, ledger, _, key = _mined(100)
    bare = TrialLedger("no sharpes")
    for e in ledger.entries:
        bare.record(e["config"])
    one = MultipleTesting().verify(_claim(claim_id=key, ledger=bare, sharpe=sharpes[best],
                                          trial_sharpes=[sharpes[best]], returns=r))
    assert one.status == S.NOT_MEASURED and all(c.code != "deflated_sharpe" for c in one.checks)
    assert any("recorded Sharpe for every evaluated" in m for m in one.missing)


def test_failed_fits_do_not_block_a_sharpe_claim():
    r, sharpes, best, ledger, _, key = _mined(100)
    ledger.record({"strategy": "crashed"}, outcome="failed")  # no statistics, still counted in N
    res = MultipleTesting().verify(_claim(claim_id=key, ledger=ledger, sharpe=sharpes[best], returns=r))
    ds = next(c for c in res.checks if c.code == "deflated_sharpe")
    assert "N = 101" in ds.message


def test_fake_trial_sharpes_cannot_remove_the_deflation():
    r, sharpes, best, ledger, _, key = _mined(200)
    res = MultipleTesting().verify(_claim(claim_id=key, ledger=ledger, sharpe=sharpes[best],
                                          trial_sharpes=[0.0] * 200, returns=r))
    failed = {c.code for c in res.checks if not c.passed}
    assert res.status == S.FAIL and {"trial_sharpes_match_ledger", "deflated_sharpe"} <= failed
    flat = TrialLedger("flat")
    x = np.r_[1.0, -1.0, 1.0, -1.0]
    keys = [flat.record({"s": i}, sharpe=0.0, data=x) for i in range(199)] + [flat.record("w", sharpe=0.0, data=x)]
    res = MultipleTesting().verify(_claim(claim_id=keys[-1], ledger=flat, sharpe=0.0, returns=x))
    assert res.status != S.PASS and any("dispersion" in m for m in res.missing)


def test_tiled_returns_cannot_inflate_the_sample():
    r, sharpes, best, ledger, _, key = _mined(200)
    res = MultipleTesting().verify(_claim(claim_id=key, ledger=ledger, sharpe=sharpes[best], returns=np.tile(r, 40)))
    assert res.status == S.FAIL and any(c.code == "returns_match_ledger" and not c.passed for c in res.checks)


def test_partial_checks_are_never_a_pass():
    r, sharpes, best, ledger, p, key = _mined(200)
    bare = TrialLedger("no sharpes")
    for e in ledger.entries:
        bare.record(e["config"], p_value=e.get("p_value"))
    res = MultipleTesting().verify(_claim(claim_id=key, ledger=bare, sharpe=sharpes[best], returns=r))
    assert res.status != S.PASS and res.missing


def test_a_claim_missing_from_the_ledger_fails():
    ledger = _ledger({"other": 0.9})
    res = MultipleTesting().verify(_claim(claim_id="untracked", p_value=0.001, ledger=ledger))
    assert res.status == S.FAIL and any(c.code == "claim_in_ledger" and not c.passed for c in res.checks)


def test_an_annualised_sharpe_against_daily_returns_fails():
    r, sharpes, best, ledger, _, key = _mined(100)
    res = MultipleTesting().verify(_claim(claim_id=key, ledger=ledger, sharpe=sharpes[best] * np.sqrt(252),
                                          trial_sharpes=sharpes, returns=r))
    assert any(c.code == "sharpe_matches_returns" and not c.passed for c in res.checks)


def test_multiple_testing_needs_a_count():
    assert MultipleTesting().verify(_claim(p_value=0.01)).status == S.NOT_MEASURED


# --------------------------------------------------------------------------- identifiability
def test_non_finite_or_misaligned_profile_fails_without_crashing():
    grid = np.linspace(0, 1, 21)
    ll = -50 * (grid - 0.5) ** 2
    ll[3] = np.nan
    v = ParameterIdentifiability()
    for bad in (Parameter("eta", 0.5, 0.0, 1.0, profile_grid=grid, profile_loglik=ll),
                Parameter("eta", 0.5, 0.0, 1.0, profile_grid=grid[:5], profile_loglik=-(grid - 0.5) ** 2)):
        res = v.verify(_claim(parameters=(bad,)))
        assert res.status == S.FAIL and any(c.code == "profile:eta" and not c.passed for c in res.checks)


def test_parameter_at_bound_and_flat_profile_fail():
    v = ParameterIdentifiability()
    grid = np.linspace(0, 1, 21)
    peaked = -50 * (grid - 0.5) ** 2
    good = Parameter("eta", 0.5, 0.0, 1.0, se=0.05, profile_grid=grid, profile_loglik=peaked)
    assert v.verify(_claim(parameters=(good,))).status == S.PASS
    at_bound = Parameter("log_beta", -2.3, -2.3, 2.3, se=0.4)
    assert v.verify(_claim(parameters=(at_bound,))).status == S.FAIL
    flat = Parameter("eta", 0.5, 0.0, 1.0, profile_grid=grid, profile_loglik=-0.1 * (grid - 0.5) ** 2)
    assert v.verify(_claim(parameters=(flat,))).status == S.FAIL


def test_hawkes_adapter_reuses_the_d041_box():
    fit = {"baseline": np.array([0.2]), "alpha": np.array([[0.05]]), "beta": float(np.exp(-2.3)),
           "log_parameter_covariance": None}
    params = hawkes_parameters(fit)
    res = ParameterIdentifiability().verify(_claim(parameters=params))
    assert res.status == S.FAIL
    assert any(c.code == "interior:log_beta" and not c.passed for c in res.checks)


# --------------------------------------------------------------------------- stationarity and breaks
def test_stationarity():
    rng = _rng(5)
    assert Stationarity().verify(_claim(series=rng.normal(size=500))).status == S.PASS
    assert Stationarity().verify(_claim(series=np.cumsum(rng.normal(size=500)))).status == S.FAIL


def test_kpss_is_not_graded_where_its_clipped_p_cannot_pass():
    res = Stationarity().verify(_claim(series=_rng(5).normal(size=500), alpha=0.10))
    assert res.status == S.NOT_MEASURED and [c.code for c in res.checks] == ["adf"]
    assert "clipped" in res.missing[0]


def test_structural_break():
    rng = _rng(7)
    stable = rng.normal(size=400)
    assert StructuralBreak().verify(_claim(series=stable)).status == S.PASS
    shifted = np.r_[rng.normal(0, 1, 200), rng.normal(1.0, 1, 200)]
    res = StructuralBreak().verify(_claim(series=shifted))
    assert res.status == S.FAIL and any(c.code == "qlr" and not c.passed for c in res.checks)


# --------------------------------------------------------------------------- baselines
def test_baseline_dominance():
    rng = _rng(11)
    base = rng.normal(1.0, 0.3, 500) ** 2
    good = base * 0.8
    same = base + rng.normal(0, 0.05, 500)
    v = BaselineDominance()
    assert v.verify(_claim(model_losses=good, baseline_losses={"naive": base, "mean": base * 1.1})).status == S.PASS
    assert v.verify(_claim(model_losses=same, baseline_losses={"naive": base})).status == S.FAIL
    with pytest.raises(ValueError):
        v.verify(_claim(model_losses=good[:10], baseline_losses={"naive": base}))


# --------------------------------------------------------------------------- plausibility and complexity
def test_plausibility_rules_need_reasons_and_bite():
    with pytest.raises(ValueError):
        PlausibilityRule("sharpe", 1.0, upper=3.0, reason="")
    rule = PlausibilityRule("annual_sharpe", 5.2, upper=3.0, reason="daily equity Sharpe above 3 suggests leakage")
    assert EconomicPlausibility().verify(_claim(plausibility=(rule,))).status == S.FAIL
    ok = PlausibilityRule("beta", 0.9, lower=-3, upper=3, reason="a market beta outside +-3 is implausible here")
    assert EconomicPlausibility().verify(_claim(plausibility=(ok,))).status == S.PASS


def test_complexity_penalises_size():
    v = TheoryComplexity()
    small = Equation(n_terms=2, n_params=2, loglik=-100.0, n_obs=500, baseline_n_params=1, baseline_loglik=-130.0)
    assert v.verify(_claim(equation=small)).status == S.PASS
    big = Equation(n_terms=9, n_params=9, loglik=-99.0, n_obs=500, baseline_n_params=1, baseline_loglik=-101.0)
    res = v.verify(_claim(equation=big))
    assert res.status == S.FAIL and {c.code for c in res.checks if not c.passed} == {"terms", "bic_vs_baseline"}


# --------------------------------------------------------------------------- purged CV
def test_purged_kfold_has_no_leaks_and_unpurged_split_does():
    for train, test in purged_kfold(500, 5, horizon=20, embargo=10):
        assert leaks(train, test, horizon=20, embargo=10) == []
    for train, test in purged_walk_forward(500, initial=100, step=50, horizon=20):
        assert leaks(train, test, horizon=20, embargo=0) == [] and train.max() < test.min()
    # Sabotage: the same middle fold without purging (every other origin trains) leaks 20-step labels.
    _, test = list(purged_kfold(500, 5, horizon=0, embargo=0))[2]
    train = np.setdiff1d(np.arange(500), test)
    assert leaks(train, test, horizon=20, embargo=10)


def test_purge_covers_labels_after_the_test_block_when_embargo_is_short():
    # Block [0, 20) with horizon 5: origins 20-24 carry labels that share returns with the block's.
    train, test = next(purged_kfold(100, 5, horizon=5, embargo=0))
    assert test.max() == 19 and train.min() == 25
    naive = np.arange(20, 100)
    assert leaks(naive, test, horizon=5, embargo=0) == [20, 21, 22, 23, 24]
    for h, e in ((20, 0), (20, 10), (5, 3), (0, 0)):
        for tr, te in purged_kfold(300, 6, horizon=h, embargo=e):
            assert leaks(tr, te, horizon=h, embargo=e) == []


# --------------------------------------------------------------------------- the network
def test_network_refuses_self_grading_and_combines():
    net = VerifierNetwork()
    with pytest.raises(SelfGradingError):
        net.run(_claim(produced_by="multiple_testing"))
    assert net.run(_claim()).verdict == "INCOMPLETE"
    r, sharpes, best, ledger, p, key = _mined(200)
    mined = net.run(_claim(claim_id=key, p_value=p, ledger=ledger, n_hypotheses_declared=200, sharpe=sharpes[best],
                           trial_sharpes=sharpes, returns=r, n_obs=len(r), smallest_effect_of_interest=0.1,
                           series=r))
    assert mined.verdict == "REJECTED"
    assert mined.by_name()["multiple_testing"].status == S.FAIL


def test_leaving_out_the_ledger_cannot_reach_verified_partial():
    eq = Equation(n_terms=2, n_params=2, loglik=-100.0, n_obs=500, baseline_n_params=1, baseline_loglik=-130.0)
    rule = PlausibilityRule("beta", 0.9, lower=-3, upper=3, reason="a market beta outside +-3 is implausible here")
    common = dict(n_obs=1000, smallest_effect_of_interest=0.2, plausibility=(rule,), equation=eq)
    net = VerifierNetwork()
    assert net.run(_claim(p_value=0.001, **common)).verdict == "INCOMPLETE"
    # A declared count is not a ledger.
    assert net.run(_claim(p_value=0.001, n_hypotheses_declared=1, **common)).verdict == "INCOMPLETE"
    # An equation is a search result too: without a ledger it cannot pass.
    assert net.run(_claim(**common)).verdict == "INCOMPLETE"
    one = TrialLedger("one equation")
    one.record("eq")
    assert net.run(_claim(claim_id="eq", ledger=one, **common)).verdict == "VERIFIED_PARTIAL"
    # No search statistic at all: nothing to correct.
    plain = dict(n_obs=1000, smallest_effect_of_interest=0.2, plausibility=(rule,), series=_rng(5).normal(size=500))
    assert net.run(_claim(**plain)).verdict == "VERIFIED_PARTIAL"


def test_a_mined_forecaster_cannot_reach_verified():
    base, noise, ledger, keys = _losses(500, seed=5)
    winner = int(np.argmin(noise.mean(0)))
    claim = _claim(claim_id=keys[winner], ledger=ledger, n_hypotheses_declared=500, model_losses=noise[:, winner],
                   baseline_losses={"naive": base})
    assert VerifierNetwork().run(claim).verdict in {"INCOMPLETE", "REJECTED"}
