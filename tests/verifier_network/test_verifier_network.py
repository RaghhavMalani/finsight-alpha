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
    LedgerRegistry,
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


def _with_data(data, key: str = "c") -> TrialLedger:
    """A one-hypothesis ledger in which the harness fingerprinted ``data`` (and its n) for ``key``."""
    ledger = TrialLedger("unit", family="tests")
    ledger.record(key, data=data)
    return ledger


# --------------------------------------------------------------------------- power
def test_power_pass_fail_and_missing():
    v = StatisticalPower()
    big, small = _with_data(np.zeros(1000)), _with_data(np.zeros(50))
    assert v.verify(_claim(ledger=big, n_obs=1000, smallest_effect_of_interest=0.2)).status == S.PASS
    assert v.verify(_claim(ledger=small, n_obs=50, smallest_effect_of_interest=0.2)).status == S.FAIL
    # A declared n above the recorded sample is refused; no ledger is not measured.
    assert v.verify(_claim(ledger=small, n_obs=10**6, smallest_effect_of_interest=0.2)).status == S.FAIL
    assert v.verify(_claim(n_obs=1000, smallest_effect_of_interest=0.2)).status == S.NOT_MEASURED
    null = v.verify(_claim(ledger=small, direction="null", n_obs=50, smallest_effect_of_interest=0.2))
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
    ledger = TrialLedger("mined", family="miner")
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
    ledger = TrialLedger("forecasters", family="forecaster")
    keys = [ledger.record({"m": j}, data=trials[:, j]) for j in range(n_models)]
    ledger.record_baseline("naive", base)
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
    winner = int(np.argmin(noise.mean(0)))
    res = MultipleTesting(spa_reps=500).verify(_claim(claim_id=keys[winner], ledger=ledger, trial_losses=noise,
                                                      baseline_losses={"naive": base}))
    assert res.status == S.FAIL and any(c.code == "spa" and not c.passed for c in res.checks), res.to_dict()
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
    assert res.status == S.NOT_MEASURED and any("significance check" in m for m in res.missing)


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
    x, w = rng.normal(size=500), np.cumsum(rng.normal(size=500))
    assert Stationarity().verify(_claim(ledger=_with_data(x), series=x)).status == S.PASS
    assert Stationarity().verify(_claim(ledger=_with_data(w), series=w)).status == S.FAIL
    # A series the ledger never saw is refused, and none at all is not measured.
    assert Stationarity().verify(_claim(ledger=_with_data(w), series=x)).status == S.FAIL
    assert Stationarity().verify(_claim(series=x)).status == S.NOT_MEASURED


def test_the_network_owns_alpha():
    """A claim may be stricter than the policy alpha, never looser (a producer cannot pass noise at 0.99)."""
    for loose in (0.10, 0.5, 0.99, 0.0):
        with pytest.raises(ValueError):
            _claim(alpha=loose)
    assert _claim(alpha=0.01).alpha == 0.01


def test_structural_break():
    rng = _rng(7)
    stable = rng.normal(size=400)
    assert StructuralBreak().verify(_claim(ledger=_with_data(stable), series=stable)).status == S.PASS
    shifted = np.r_[rng.normal(0, 1, 200), rng.normal(1.0, 1, 200)]
    res = StructuralBreak().verify(_claim(ledger=_with_data(shifted), series=shifted))
    assert res.status == S.FAIL and any(c.code == "qlr" and not c.passed for c in res.checks)
    # A stricter alpha must not loosen a fail-to-reject test.
    res = StructuralBreak().verify(_claim(ledger=_with_data(shifted), series=shifted, alpha=0.01))
    assert res.status == S.FAIL


# --------------------------------------------------------------------------- baselines
def test_baseline_dominance():
    rng = _rng(11)
    base = rng.normal(1.0, 0.3, 500) ** 2
    good = base * 0.8
    same = base + rng.normal(0, 0.05, 500)
    v = BaselineDominance()
    ledger = TrialLedger("dm")
    ledger.record("good", data=good)
    ledger.record("same", data=same)
    ledger.record("short", data=good[:10])
    ledger.record_baseline("naive", base)
    ledger.record_baseline("mean", base * 1.1)
    both = {"naive": base, "mean": base * 1.1}
    assert v.verify(_claim(claim_id="good", ledger=ledger, model_losses=good, baseline_losses=both)).status == S.PASS
    assert v.verify(_claim(claim_id="same", ledger=ledger, model_losses=same, baseline_losses=both)).status == S.FAIL
    # A misaligned baseline is a failed check, not a crash that would abort the whole network run.
    short = v.verify(_claim(claim_id="short", ledger=ledger, model_losses=good[:10], baseline_losses=both))
    assert short.status == S.FAIL and all(not c.passed for c in short.checks if c.code.startswith("beats:"))
    # No ledger: the baselines cannot be checked, so nothing is graded.
    assert v.verify(_claim(model_losses=good, baseline_losses=both)).status == S.NOT_MEASURED


def test_baselines_the_ledger_never_saw_are_refused():
    """A weakened baseline (or a strong one left out) cannot make noise beat it."""
    base, noise, ledger, keys = _losses(20, seed=8)
    winner = int(np.argmin(noise.mean(0)))
    weak = {"naive": base * 1.5}
    spa = MultipleTesting(spa_reps=300).verify(_claim(claim_id=keys[winner], ledger=ledger, trial_losses=noise,
                                                      baseline_losses=weak))
    assert spa.status == S.FAIL and any(c.code == "baselines_match_ledger" and not c.passed for c in spa.checks)
    assert all(c.code != "spa" for c in spa.checks)
    dm = BaselineDominance().verify(_claim(claim_id=keys[winner], ledger=ledger, model_losses=noise[:, winner],
                                           baseline_losses=weak))
    assert dm.status == S.FAIL and all(not c.code.startswith("beats:") for c in dm.checks)
    bare = TrialLedger("no baselines")
    k = bare.record("m", data=noise[:, winner])
    res = BaselineDominance().verify(_claim(claim_id=k, ledger=bare, model_losses=noise[:, winner],
                                            baseline_losses={"naive": base}))
    assert res.status == S.NOT_MEASURED and any("recorded in the ledger" in m for m in res.missing)


def test_spa_approves_only_the_best_tried_model():
    """SPA passing because one real model exists does not approve a noise model claimed beside it."""
    base, better, ledger, keys = _losses(21, real=True)
    noise_pick = int(np.argmin(better[:, :-1].mean(0)))
    res = MultipleTesting(spa_reps=300).verify(_claim(claim_id=keys[noise_pick], ledger=ledger, trial_losses=better,
                                                      model_losses=better[:, noise_pick],
                                                      baseline_losses={"naive": base}))
    # SPA tests only the family's best model, so it can neither approve nor reject another one:
    # not measured (and the network then cannot verify the claim), never a pass.
    assert res.status == S.NOT_MEASURED and all(c.code != "spa" for c in res.checks)
    assert any("not the lowest-loss model tried" in m for m in res.missing)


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
def _prereg(seed: int = 22, n: int = 750, effect: float = 0.15):
    """One preregistered test with a real effect: the harness records its p, Sharpe and returns.
    (Seed 22 draws a sample with no chance mean shift; QLR, CUSUM and KPSS each reject ~5% of iid draws.)"""
    r = _rng(seed).normal(effect, 1.0, n)
    p = float(sps.ttest_1samp(r, 0).pvalue)
    reg = LedgerRegistry()
    ledger = reg.open("prereg", "study-1")
    key = ledger.record("h1", p_value=p, sharpe=float(r.mean() / r.std(ddof=1)), data=r)
    return reg, ledger, key, r, p


def test_a_sound_preregistered_claim_reaches_verified_partial():
    reg, ledger, key, r, p = _prereg()
    rep = VerifierNetwork(registry=reg).run(_claim(claim_id=key, scope="prereg", p_value=p, n_obs=len(r),
                                                   smallest_effect_of_interest=0.15, series=r))
    assert rep.verdict == "VERIFIED_PARTIAL", rep.to_dict()
    assert rep.by_name()["multiple_testing"].status == S.PASS


def test_network_refuses_self_grading_and_combines():
    reg = LedgerRegistry()
    net = VerifierNetwork(registry=reg)
    with pytest.raises(SelfGradingError):
        net.run(_claim(produced_by="multiple_testing"))
    with pytest.raises(SelfGradingError):
        net.run(_claim(produced_by="ledger_provenance"))
    assert net.run(_claim()).verdict == "INCOMPLETE"
    r, sharpes, best, ledger, p, key = _mined(200)
    reg.register(ledger)
    mined = net.run(_claim(claim_id=key, scope="mined", p_value=p, n_hypotheses_declared=200, sharpe=sharpes[best],
                           trial_sharpes=sharpes, returns=r, n_obs=len(r), smallest_effect_of_interest=0.1,
                           series=r))
    assert mined.verdict == "REJECTED"
    assert mined.by_name()["multiple_testing"].status == S.FAIL


def test_the_network_rechecks_alpha_and_the_claim_type():
    reg, ledger, key, r, p = _prereg()
    net = VerifierNetwork(registry=reg)
    # np.float32(0.05) is 0.0500000007: accepted and graded, not mistaken for a looser alpha.
    claim = _claim(claim_id=key, scope="prereg", p_value=p, alpha=np.float32(0.05), n_obs=len(r),
                   smallest_effect_of_interest=0.15, series=r)
    assert net.run(claim).verdict == "VERIFIED_PARTIAL"

    class Loose(Claim):
        def __post_init__(self) -> None:  # skips the alpha cap
            pass

    with pytest.raises(TypeError):
        net.run(Loose(claim_id=key, produced_by="researcher", scope="prereg", p_value=p, alpha=0.9))


def test_leaving_out_the_ledger_or_the_test_cannot_reach_verified_partial():
    eq = Equation(n_terms=2, n_params=2, loglik=-100.0, n_obs=500, baseline_n_params=1, baseline_loglik=-130.0)
    rule = PlausibilityRule("beta", 0.9, lower=-3, upper=3, reason="a market beta outside +-3 is implausible here")
    common = dict(n_obs=500, smallest_effect_of_interest=0.2, plausibility=(rule,), equation=eq)
    reg = LedgerRegistry()
    net = VerifierNetwork(registry=reg)
    assert net.run(_claim(p_value=0.001, **common)).verdict == "INCOMPLETE"
    # A declared count is not a ledger.
    assert net.run(_claim(p_value=0.001, n_hypotheses_declared=1, **common)).verdict == "INCOMPLETE"
    one = reg.open("one equation", "eq-study")
    resid = _rng(9).normal(size=500)
    one.record("eq", data=resid)  # the harness fingerprints the fit's residuals, but records no test
    # An equation with no recorded significance test: bookkeeping alone never passes.
    rep = net.run(_claim(claim_id="eq", scope="one equation", **common))
    assert rep.verdict == "INCOMPLETE" and rep.by_name()["multiple_testing"].status == S.NOT_MEASURED
    # Once the harness records the fit's likelihood-ratio p, the claim is graded.
    one.record("eq", p_value=1e-6, data=resid)
    assert net.run(_claim(claim_id="eq", scope="one equation", p_value=1e-6, **common)).verdict == "VERIFIED_PARTIAL"
    # Without a registry, the same claim carrying its own ledger is not trusted.
    assert VerifierNetwork().run(_claim(claim_id="eq", ledger=one, p_value=1e-6, **common)).verdict == "INCOMPLETE"


def test_a_mined_forecaster_cannot_reach_verified():
    base, noise, ledger, keys = _losses(500, seed=5)
    winner = int(np.argmin(noise.mean(0)))
    reg = LedgerRegistry()
    reg.register(ledger)
    claim = _claim(claim_id=keys[winner], scope="forecasters", n_hypotheses_declared=500,
                   model_losses=noise[:, winner], baseline_losses={"naive": base})
    assert VerifierNetwork(registry=reg).run(claim).verdict in {"INCOMPLETE", "REJECTED"}


def test_the_loss_horizon_comes_from_the_ledger_and_is_bounded():
    """A producer cannot pick the horizon, and an absurd one (HAC and SPA degenerate) is not graded."""
    with pytest.raises(TypeError):
        _claim(loss_horizon=100_000)
    base, noise, _, _ = _losses(50, seed=6)
    ledger = TrialLedger("long", family="forecaster", loss_horizon=100_000)
    keys = [ledger.record({"m": j}, data=noise[:, j]) for j in range(noise.shape[1])]
    ledger.record_baseline("naive", base)
    winner = int(np.argmin(noise.mean(0)))
    claim = dict(claim_id=keys[winner], ledger=ledger, baseline_losses={"naive": base})
    spa = MultipleTesting(spa_reps=200).verify(_claim(trial_losses=noise, **claim))
    assert spa.status == S.NOT_MEASURED and all(c.code != "spa" for c in spa.checks)
    dm = BaselineDominance().verify(_claim(model_losses=noise[:, winner], **claim))
    assert dm.status == S.NOT_MEASURED and any("loss horizon" in m for m in dm.missing)
    for bad in (0, -5, 1.5, True):
        with pytest.raises(ValueError):
            TrialLedger("x", family="f", loss_horizon=bad)


def test_a_search_spread_over_one_entry_scopes_is_corrected_as_one_family():
    rets = _rng(31).normal(0, 0.01, size=(750, 200))
    reg = LedgerRegistry()
    keys, ps = [], []
    for i in range(200):
        L = reg.open(f"study-{i}", "producer-A")
        p = float(sps.ttest_1samp(rets[:, i], 0).pvalue)
        keys.append(L.record({"strategy": i}, p_value=p, data=rets[:, i]))
        ps.append(p)
    best = int(np.argmin(ps))
    assert ps[best] < 0.05  # the raw p looks significant
    rep = VerifierNetwork(registry=reg).run(_claim(claim_id=keys[best], scope=f"study-{best}", p_value=ps[best]))
    assert rep.verdict == "REJECTED"
    assert rep.by_name()["ledger_provenance"].checks[-1].details["n_hypotheses"] == 200
    fwer = next(c for c in rep.by_name()["multiple_testing"].checks if c.code == "fwer")
    assert not fwer.passed and fwer.details["n_hypotheses"] == 200


def test_one_model_scopes_do_not_dodge_spa_or_the_deflated_sharpe():
    """Each scope holds one trial, so its own SPA and DSR are uncorrected; the family factor pays for the rest."""
    rng = _rng(33)
    base = rng.normal(1.0, 0.3, 600) ** 2
    noise = np.column_stack([base + rng.normal(0, 0.1, 600) for _ in range(200)])
    rets = rng.normal(0, 0.01, size=(750, 200))
    reg = LedgerRegistry()
    for i in range(200):
        f, g = reg.open(f"f-{i}", "forecaster-A"), reg.open(f"s-{i}", "strategy-A")
        f.record("m", data=noise[:, i])
        f.record_baseline("naive", base)
        g.record("m", sharpe=float(rets[:, i].mean() / rets[:, i].std(ddof=1)), data=rets[:, i])
    net = VerifierNetwork([MultipleTesting(spa_reps=300), BaselineDominance()], registry=reg)
    i = int(np.argmin(noise.mean(0)))
    rep = net.run(_claim(claim_id="m", scope=f"f-{i}", model_losses=noise[:, i], trial_losses=noise[:, [i]],
                         baseline_losses={"naive": base}))
    spa = next(c for c in rep.by_name()["multiple_testing"].checks if c.code == "spa")
    assert spa.details["spa_p"] < 0.05 and not spa.passed and spa.details["outside_factor"] == 200
    assert rep.verdict == "REJECTED"
    sr = rets.mean(0) / rets.std(0, ddof=1)
    j = int(np.argmax(sr))
    rep = net.run(_claim(claim_id="m", scope=f"s-{j}", sharpe=float(sr[j]), returns=rets[:, j]))
    d = next(c for c in rep.by_name()["multiple_testing"].checks if c.code == "deflated_sharpe")
    assert d.details["dsr"] > 0.95 and not d.passed and rep.verdict == "REJECTED"


def test_a_claim_cannot_bring_or_re_open_its_own_ledger():
    r, sharpes, best, ledger, p, key = _mined(50)
    reg = LedgerRegistry()
    reg.register(ledger)
    with pytest.raises(ValueError):
        reg.open("mined", "miner")  # a scope is registered once
    with pytest.raises(ValueError):
        reg.register(TrialLedger("anonymous"))  # every ledger names its family
    net = VerifierNetwork(registry=reg)
    # (a) The mined winner re-run alone into a fresh one-entry ledger, by another family: the
    # shared data links it to the search, so it is corrected over all 51 hypotheses.
    fresh = reg.open("fresh", "someone-else")
    k = fresh.record({"strategy": "winner"}, p_value=p, sharpe=float(sharpes[best]), data=r)
    rep = net.run(_claim(claim_id=k, scope="fresh", p_value=p))
    assert rep.by_name()["ledger_provenance"].checks[-1].details["n_hypotheses"] == 51
    assert rep.verdict == "REJECTED" and rep.by_name()["multiple_testing"].status == S.FAIL
    # (b) A claim carrying a ledger that is not the registry's is refused, and the registry's is used.
    mine = TrialLedger("mined", family="miner")
    k2 = mine.record({"strategy": "winner"}, p_value=p, data=r)
    rep = net.run(_claim(claim_id=k2, scope="mined", ledger=mine, p_value=p))
    assert rep.verdict == "REJECTED"
    assert any(c.code == "ledger_is_registered" and not c.passed for c in rep.by_name()["ledger_provenance"].checks)
    # (c) A mined winner offered with no search statistic, even with a declared count, cannot pass.
    rule = PlausibilityRule("annual_sharpe", float(sharpes[best]) * np.sqrt(252), lower=-10, upper=10,
                            reason="an annual Sharpe above 10 is implausible for this strategy class")
    rep = net.run(_claim(claim_id=key, scope="mined", plausibility=(rule,), series=r, n_hypotheses_declared=200,
                         parameters=(Parameter("w", 0.5, 0.0, 1.0, se=0.1),)))
    assert rep.verdict == "INCOMPLETE" and rep.by_name()["multiple_testing"].status == S.NOT_MEASURED


def test_a_candidate_shared_by_two_honest_searches_is_graded_over_both():
    """Sharing data across scopes is not a FAIL: the claim is corrected over the union, so a real
    effect still passes and the shared candidate is not permanently blocked."""
    reg, ledger, key, r, p = _prereg(effect=0.25)
    other = reg.open("replication", "study-2")
    other.record("h1-again", p_value=p, data=r)
    for i in range(9):
        other.record({"control": i}, p_value=0.5, data=_rng(40 + i).normal(size=750))
    rep = VerifierNetwork(registry=reg).run(_claim(claim_id=key, scope="prereg", p_value=p, n_obs=len(r),
                                                   smallest_effect_of_interest=0.15, series=r))
    assert rep.by_name()["ledger_provenance"].checks[-1].details["n_hypotheses"] == 11
    assert rep.verdict == "VERIFIED_PARTIAL", rep.to_dict()


def test_a_sharpe_and_a_loss_claim_on_one_hypothesis_both_match():
    """Each data kind the harness fingerprinted is accepted; the first one does not shadow the rest."""
    r = _rng(50).normal(0.1, 1.0, 600)
    losses = _rng(51).normal(1.0, 0.3, 600) ** 2
    L = TrialLedger("both", family="f")
    L.record("h", data=r)
    L.record("h", data=losses)
    for code, what, data in (("returns_match_ledger", "returns", r), ("losses_match_ledger", "losses", losses)):
        ch = [c for c in MultipleTesting().verify(_claim(claim_id="h", ledger=L, model_losses=losses, sharpe=float(
            r.mean() / r.std(ddof=1)), returns=r)).checks if c.code == code]
        assert ch and ch[0].passed, (what, ch)
