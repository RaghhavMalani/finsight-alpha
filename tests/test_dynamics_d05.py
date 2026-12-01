"""D0.5 machinery on SYNTHETIC data only: target, purge/embargo, ledger, MCS/SPA, holdout guard, inputs."""

from __future__ import annotations

import json
import math
from hashlib import sha256

import numpy as np
import pandas as pd
import pytest

from src.dynamics_d05 import spec
from src.dynamics_d05.data import (InputPolicyError, MANIFEST_SCHEMA, PUBLISHED, SOURCES, licence_for,
                                   refuse_forbidden, verify_manifest)
from src.dynamics_d05.ledger import HypothesisLedger, LedgerError
from src.dynamics_d05.metrics import model_confidence_set, qlike, spa_vs_benchmark
from src.dynamics_d05.preregistration import HoldoutGuard, HoldoutSealedError, normalized_sha256
from src.dynamics_d05.runner import _SyntheticGuard, dry_run, holdout, synthetic_returns
from src.dynamics_d05.splits import Fold, label_overlap, make_plan, purge
from src.dynamics_d05.target import admissible_origins, forward_variance, forward_vol, trailing_variance
from src.truth.contracts import canonical_hash


# ----------------------------------------------------------------------------- target

def test_target_formula_matches_definition():
    rng = np.random.default_rng(1)
    r = rng.normal(0, 0.01, 300)
    t = 100
    expected = math.sqrt(252 / 20 * sum(r[t + i] ** 2 for i in range(1, 21)))
    assert forward_vol(r)[t] == pytest.approx(expected, rel=1e-12)
    assert forward_variance(r)[t] == pytest.approx(expected ** 2, rel=1e-12)
    # RV_fwd(t) = RV_trail(t + 20; 20) and the tail without 20 future returns is undefined
    assert forward_variance(r)[t] == pytest.approx(trailing_variance(r, 20)[t + 20], rel=1e-12)
    assert np.isnan(forward_variance(r)[-20:]).all() and np.isfinite(forward_variance(r)[-21])
    assert admissible_origins(300)[0] == spec.WARMUP and admissible_origins(300)[-1] == 300 - 21


def test_target_is_log_return_based_and_annualized():
    r = np.full(400, 0.01)  # constant daily log return -> vol = 0.01 * sqrt(252)
    assert forward_vol(r)[200] == pytest.approx(0.01 * math.sqrt(252))


# ----------------------------------------------------------------------------- purge / embargo

def test_walk_forward_purge_and_embargo_no_label_overlap():
    plan = make_plan(3200, initial=600, folds=4, holdout=300)
    for fold in (*plan.folds, plan.holdout):
        a = int(fold.test.min())
        assert not label_overlap(fold.train, fold.test)
        # every training label window is fully realized before the first test origin, with embargo
        assert int(fold.train.max()) + spec.HORIZON < a - spec.EMBARGO
        assert int(fold.train.max()) <= a - spec.PURGE - spec.EMBARGO - 1
        # brute force: no train target window [s+1, s+h] intersects any test window [t+1, t+h]
        s = fold.train[:, None]
        t = fold.test[None, :]
        assert not np.any((s + 1 <= t + spec.HORIZON) & (t + 1 <= s + spec.HORIZON))
    # development never sees returns used by holdout targets
    assert plan.dev_last_return_index < int(plan.holdout.test.min())
    assert plan.dev_last_return_index == int(plan.holdout.test.min()) - spec.EMBARGO - 1


def test_purge_sabotage_is_detected_and_short_purge_refused():
    origins = np.arange(252, 1000)
    a, b = 700, 800
    leaky = origins[origins < a]  # no purge: the last 20 train labels reach into the test block
    assert label_overlap(leaky, np.arange(a, b + 1))
    assert not label_overlap(purge(leaky, a, b), np.arange(a, b + 1))
    with pytest.raises(ValueError):
        purge(origins, a, b, purge_len=spec.HORIZON - 1)
    # two-sided embargo: samples just after the test block are removed too
    kept = purge(origins, a, b)
    assert not np.any((kept > b) & (kept <= b + spec.HORIZON + spec.EMBARGO))


def test_run_fold_refuses_a_leaky_fold():
    from src.dynamics_d05.runner import run_fold

    r = synthetic_returns(1200)
    leaky = Fold("leaky", np.arange(252, 700), np.arange(700, 800))
    with pytest.raises(AssertionError):
        run_fold(r, leaky, "naive", {"window": 20})


# ----------------------------------------------------------------------------- ledger

def test_ledger_counts_every_model_parameter_series_combination():
    ledger = HypothesisLedger.preregistered()
    per_series = sum(math.prod(len(v) for v in grid.values()) for grid in spec.GRIDS.values())
    assert per_series == 21
    assert ledger.n_hypotheses == per_series * len(spec.SERIES) == 84
    assert ledger.summary()["per_family"]["sindy"] == 4 * len(spec.SERIES)
    with pytest.raises(LedgerError):
        ledger.record("us_market", "naive", {"window": 7}, "development", "EVALUATED")
    ledger.record("us_market", "garch", {"dist": "t"}, "development", "FIT_FAILED")
    assert ledger.n_hypotheses == 84  # failures still count


# ----------------------------------------------------------------------------- MCS / SPA

def _known_winner(n=600, seed=3):
    rng = np.random.default_rng(seed)
    base = rng.normal(1.0, 0.3, n)
    return pd.DataFrame({
        "winner": base + rng.normal(0, 0.05, n),
        "bench": base + 0.4 + rng.normal(0, 0.05, n),
        "worse": base + 0.6 + rng.normal(0, 0.05, n),
    })


def test_mcs_keeps_only_the_known_winner():
    out = model_confidence_set(_known_winner(), reps=500)
    assert out["included"] == ["winner"]
    assert set(out["excluded"]) == {"bench", "worse"}


def test_mcs_merges_identical_grid_points():
    frame = _known_winner()
    frame["winner_alias"] = frame["winner"]
    out = model_confidence_set(frame, reps=300)
    assert out["included"] == ["winner", "winner_alias"]


def test_spa_rejects_when_a_model_beats_the_benchmark_and_not_otherwise():
    frame = _known_winner()
    win = spa_vs_benchmark(frame["bench"].to_numpy(), frame[["winner", "worse"]], reps=500)
    assert win["reject_benchmark_not_inferior"] and win["pvalues"]["consistent"] < 0.05
    assert win["better_models"] == ["winner"]
    lose = spa_vs_benchmark(frame["winner"].to_numpy(), frame[["bench", "worse"]], reps=500)
    assert not lose["reject_benchmark_not_inferior"] and lose["pvalues"]["consistent"] > 0.10


def test_qlike_is_zero_at_truth_and_penalizes_underprediction_more():
    y = np.array([0.04])
    assert qlike(y, y)[0] == pytest.approx(0.0)
    assert qlike(y, 0.5 * y)[0] > qlike(y, 1.5 * y)[0] > 0


# ----------------------------------------------------------------------------- holdout guard

def _guard(tmp_path):
    doc = tmp_path / "prereg.md"
    doc.write_text("prereg\n", encoding="utf-8")
    digest = normalized_sha256(doc)
    body = {"schema": "x", "synthetic": True, "preregistration_sha256": digest}
    seal = tmp_path / "seal.json"
    seal.write_text(json.dumps(body | {"seal_sha256": canonical_hash(body)}), encoding="utf-8")
    return _SyntheticGuard(seal, doc, tmp_path / "opened.json"), digest


def test_holdout_needs_flag_and_recorded_prereg_hash_and_opens_once(tmp_path):
    guard, digest = _guard(tmp_path)
    with pytest.raises(HoldoutSealedError):
        guard.open(prereg_sha256=digest)  # no flag
    with pytest.raises(HoldoutSealedError):
        guard.open(open_holdout=True)  # no hash
    with pytest.raises(HoldoutSealedError):
        guard.open(open_holdout=True, prereg_sha256="0" * 64)  # wrong hash
    assert not (tmp_path / "opened.json").exists()
    assert guard.open(open_holdout=True, prereg_sha256=digest)["preregistration_sha256"] == digest
    with pytest.raises(HoldoutSealedError):
        guard.open(open_holdout=True, prereg_sha256=digest)  # never twice


def test_holdout_stage_refuses_before_any_holdout_compute(tmp_path):
    guard, _ = _guard(tmp_path)
    plan = make_plan(3200, initial=600, folds=4, holdout=300)
    with pytest.raises(HoldoutSealedError):
        holdout("synthetic", synthetic_returns(3200), plan, {"selected": {}, "benchmark": "naive[window=20]"},
                HypothesisLedger.preregistered(["synthetic"]), guard)


def test_real_guard_rejects_edited_preregistration(tmp_path):
    doc = tmp_path / "prereg.md"
    doc.write_text("v1\n", encoding="utf-8")
    real = HoldoutGuard(seal_path=tmp_path / "missing-seal.json", doc_path=doc, marker_path=tmp_path / "m.json")
    with pytest.raises((HoldoutSealedError, FileNotFoundError)):
        real.open(open_holdout=True, prereg_sha256=normalized_sha256(doc))
    assert not (tmp_path / "m.json").exists()


def test_real_data_runs_refused_until_seal_is_on_main(tmp_path):
    from src.dynamics_d05.preregistration import PreregistrationError, require_on_main
    from src.dynamics_d05.data import ROOT

    probe = ROOT / "eval/dynamics_d05/__not_on_main__.json"
    with pytest.raises(PreregistrationError):
        require_on_main(probe)


# ----------------------------------------------------------------------------- inputs

def _record(**over):
    base = {"series_id": "us_market", "source_url": SOURCES["ff3"].url, "licence": licence_for("ff3"),
            "local_only": False}
    return base | over


def test_published_manifest_refuses_yfinance_and_unlicensed_inputs():
    refuse_forbidden(_record())
    for bad in (
        _record(source_url="https://query1.finance.yahoo.com/v7/finance/download/SPY"),
        _record(provider="yfinance"),
        _record(local_only=True),
        _record(licence={"status": "UNVERIFIED", "permitted_uses": []}),
    ):
        with pytest.raises(InputPolicyError):
            refuse_forbidden(bad)
    manifest = {"schema": MANIFEST_SCHEMA, "published": [_record(dataset_key="yfinance:SPY")]}
    manifest["manifest_sha256"] = canonical_hash(manifest)
    with pytest.raises(InputPolicyError):
        verify_manifest(manifest)


def test_published_series_are_labelled_proxies_with_active_licences():
    assert set(PUBLISHED) == set(spec.SERIES)
    for series in PUBLISHED.values():
        assert "proxy" in series.label and "not" in series.definition
        lic = licence_for(series.source)
        assert lic["status"] == "ACTIVE" and "publish_derived" in lic["permitted_uses"]


def test_french_and_iima_parsers_on_synthetic_bytes():
    import io
    import zipfile

    from src.dynamics_d05.data import parse_series

    text = ("header\n\n  Average Value Weighted Returns -- Daily\n,Lo 30,HiTec\n20000103,1.00,2.00\n"
            "20000104,-0.50,0.10\n\n  Average Equal Weighted Returns -- Daily\n,Lo 30,HiTec\n20000103,9,9\n")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("x.csv", text)
    rows = parse_series(PUBLISHED["us_small"], buffer.getvalue())
    assert rows == [("2000-01-03", 0.01), ("2000-01-04", -0.005)]
    iima = b"Date,SMB,HML,WML,MF,RF\n1999-12-31,0,0,0,1,0.02\n2000-01-03,0,0,0,1.0,NA\n2000-01-04,0,0,0,1.0,0.02\n"
    assert parse_series(PUBLISHED["in_market"], iima) == [("2000-01-04", pytest.approx(0.0102))]


def test_committed_manifest_if_present_is_sealed_and_has_no_statistics():
    from src.dynamics_d05.data import MANIFEST_PATH, load_manifest

    if not MANIFEST_PATH.exists():
        pytest.skip("input manifest not sealed in this checkout")
    manifest = load_manifest()
    assert {r["series_id"] for r in manifest["published"]} | {d["series_id"] for d in manifest["dropped"]} == set(spec.SERIES)
    text = json.dumps(manifest).lower()
    for forbidden in ("mean", "variance\":", "stdev", "volatility\":", "qlike"):
        assert forbidden not in text
    assert manifest["local_only"]["committed"] is False


def test_committed_preregistration_seal_still_matches():
    from src.dynamics_d05.preregistration import HOLDOUT_MARKER, SEAL_PATH, load_seal, verify_seal

    if not SEAL_PATH.exists():
        pytest.skip("preregistration not sealed in this checkout")
    seal = load_seal()
    verify_seal(seal)  # doc, spec, manifest and src/dynamics_d05 code are unchanged since sealing
    assert seal["holdout_opened"] is False and not any(seal["claim_flags"].values())
    assert not HOLDOUT_MARKER.exists(), "stage 1 must not open the holdout"


# ----------------------------------------------------------------------------- dry run

def test_synthetic_dry_run_end_to_end(tmp_path):
    configs = [("naive", {"window": 20}), ("naive", {"window": 60}), ("har", {"scale": "log"}),
               ("ou", {"transform": "log"})]
    report = dry_run(tmp_path, n=2400, reps=200, configs=configs)
    assert report["SYNTHETIC"] is True
    assert set(report["development"]["selected"]) == {"naive", "har", "ou"}
    assert report["holdout"]["decision"]["claim_flags"] == {k: False for k in report["holdout"]["decision"]["claim_flags"]}
    assert (tmp_path / "synthetic-holdout-opened.json").exists()
    assert report["ledger"]["n_hypotheses"] == 21


def test_spec_hash_is_stable_and_covers_grids():
    payload = spec.spec_payload()
    assert payload["purge"] >= payload["horizon"] == 20
    assert spec.spec_sha256() == canonical_hash(payload)
    assert sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()  # JSON-serializable
