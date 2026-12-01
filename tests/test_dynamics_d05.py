"""D0.5 machinery on SYNTHETIC data only: target, purge/embargo, ledger, MCS/SPA, holdout guard, inputs."""

from __future__ import annotations

import json
import math
from hashlib import sha256

import numpy as np
import pandas as pd
import pytest

from src.dynamics_d05 import spec
from src.dynamics_d05.data import (LOCAL_SOURCES, MANIFEST_SCHEMA, PUBLISHED, ROOT, SOURCES, InputPolicyError,
                                   licence_for, refuse_forbidden, verify_manifest)
from src.dynamics_d05.ledger import HypothesisLedger, LedgerError, per_series_items
from src.dynamics_d05.metrics import coverage, holm, model_confidence_set, qlike, spa_vs_benchmark
from src.dynamics_d05.preregistration import (HOLDOUT_MARKER, HoldoutGuard, HoldoutSealedError, InMemoryGit,
                                              PreregistrationError, normalized_sha256, require_on_main)
from src.dynamics_d05.runner import dry_run, holdout, holdout_guard, synthetic_guard, synthetic_returns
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

def test_ledger_counts_every_combination_and_every_label():
    ledger = HypothesisLedger.preregistered()
    configs = sum(math.prod(len(v) for v in grid.values()) for grid in spec.GRIDS.values())
    assert configs == 21
    per_series = sum(len(v) for v in per_series_items().values())
    assert per_series == 21 + 2 + 1 + 8 + 9 + 4 + 1 == 46
    expected = (per_series * len(spec.SERIES) + 1) + (per_series * len(spec.LOCAL_ONLY_SERIES) + 1)
    assert ledger.n_hypotheses == expected == 370
    assert ledger.summary()["per_family"]["published:forecast"] == 21 * 2
    assert ledger.summary()["per_family"]["local-only:forecast"] == 21 * 6
    with pytest.raises(LedgerError):
        ledger.record("us_market", "forecast", "naive[window=7]", "development", "EVALUATED")
    ledger.record("us_market", "forecast", "garch[dist=t]", "development", "FIT_FAILED")
    with pytest.raises(LedgerError):
        ledger.record("us_market", "forecast", "garch[dist=t]", "development", "EVALUATED")
    assert ledger.n_hypotheses == 370  # failures still count


def test_ledger_save_load_roundtrip(tmp_path):
    ledger = HypothesisLedger.preregistered()
    ledger.record("in_market", "forecast", "har[scale=log]", "development", "EVALUATED")
    ledger.save(tmp_path / "l.json")
    again = HypothesisLedger.load(tmp_path / "l.json")
    assert again.n_hypotheses == 370 and len(again.unrecorded()) == 369


# ----------------------------------------------------------------------------- MCS / SPA / Holm / coverage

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
    assert out["block"] == spec.BOOTSTRAP_BLOCK == 60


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


def test_holm_adjustment():
    adj = holm({"a": 0.01, "b": 0.04})
    assert adj == {"a": pytest.approx(0.02), "b": pytest.approx(0.04)}
    assert holm({"a": 0.03, "b": 0.02}) == {"b": pytest.approx(0.04), "a": pytest.approx(0.04)}


def test_coverage_label_uses_block_bootstrap_ci():
    y = np.ones(505)
    good = np.arange(505) % 5 != 0  # exactly 80% inside
    lo, hi = np.where(good, 0.5, 2.0), np.where(good, 2.0, 3.0)
    ok = coverage(y, lo, hi, reps=500)
    assert ok["calibrated"] and ok["block"] == 60 and ok["ci"][0] < 0.8 < ok["ci"][1]
    bad = coverage(y, np.where(np.arange(505) % 2 == 0, 0.5, 2.0), np.full(505, 3.0), reps=500)  # ~50%
    assert not bad["calibrated"]


def test_qlike_is_zero_at_truth_and_penalizes_underprediction_more():
    y = np.array([0.04])
    assert qlike(y, y)[0] == pytest.approx(0.0)
    assert qlike(y, 0.5 * y)[0] > qlike(y, 1.5 * y)[0] > 0


# ----------------------------------------------------------------------------- holdout guard (public record)

def _opened(tmp_path):
    guard, digest = synthetic_guard(tmp_path)
    guard.open(open_holdout=True, prereg_sha256=digest)
    return guard, digest


def test_holdout_needs_flag_and_recorded_prereg_hash(tmp_path):
    guard, digest = synthetic_guard(tmp_path)
    with pytest.raises(HoldoutSealedError):
        guard.open(prereg_sha256=digest)  # no flag
    with pytest.raises(HoldoutSealedError):
        guard.open(open_holdout=True)  # no hash
    with pytest.raises(HoldoutSealedError):
        guard.open(open_holdout=True, prereg_sha256="0" * 64)  # wrong hash
    assert not guard.marker_path.exists()
    assert guard.open(open_holdout=True, prereg_sha256=digest)["preregistration_sha256"] == digest
    assert guard.git.fetches == 1


def test_holdout_forecast_refused_until_marker_is_on_main(tmp_path):
    guard, digest = _opened(tmp_path)
    with pytest.raises(HoldoutSealedError):
        guard.require_pushed(prereg_sha256=digest)  # written locally, not pushed
    plan = make_plan(3200, initial=600, folds=4, holdout=300)
    with pytest.raises(HoldoutSealedError):
        holdout("synthetic", synthetic_returns(3200), plan, {"selected": {}, "benchmark": "naive[window=20]"},
                HypothesisLedger.preregistered(["synthetic"], []), guard, prereg_sha256=digest)
    guard.git.push("origin/main", guard._rel(guard.marker_path), guard.marker_path.read_bytes())
    assert guard.require_pushed(prereg_sha256=digest)["marker_on"] == ["origin/main"]
    guard.git.push("origin/feature/x", guard._rel(guard.report_path), b"{}")
    with pytest.raises(HoldoutSealedError):
        guard.require_pushed(prereg_sha256=digest)  # results already public anywhere: evaluated once


def test_marker_only_on_another_branch_is_not_accepted(tmp_path):
    guard, digest = _opened(tmp_path)
    guard.git.push("origin/throwaway", guard._rel(guard.marker_path), guard.marker_path.read_bytes())
    with pytest.raises(HoldoutSealedError):
        guard.require_pushed(prereg_sha256=digest)


def test_marker_on_a_later_deleted_branch_never_cleared_a_forecast(tmp_path):
    guard, digest = _opened(tmp_path)
    rel = guard._rel(guard.marker_path)
    guard.git.push("origin/throwaway", rel, guard.marker_path.read_bytes())
    with pytest.raises(HoldoutSealedError):
        guard.require_pushed(prereg_sha256=digest)  # while the branch exists
    del guard.git.remote["origin/throwaway"]  # branch deleted: no record left
    with pytest.raises(HoldoutSealedError):
        guard.require_pushed(prereg_sha256=digest)  # still nothing on main: no forecast was or is possible
    guard.git.push("origin/main", rel, guard.marker_path.read_bytes())
    assert guard.require_pushed(prereg_sha256=digest)["marker_on"] == ["origin/main"]


def test_deleted_local_marker_cannot_reopen(tmp_path):
    guard, digest = _opened(tmp_path)
    guard.git.push("origin/main", guard._rel(guard.marker_path), guard.marker_path.read_bytes())
    guard.marker_path.unlink()
    with pytest.raises(HoldoutSealedError):
        guard.open(open_holdout=True, prereg_sha256=digest)
    assert not guard.marker_path.exists()


def test_local_marker_blocks_second_opening(tmp_path):
    guard, digest = _opened(tmp_path)
    with pytest.raises(HoldoutSealedError):
        guard.open(open_holdout=True, prereg_sha256=digest)


def test_new_out_dir_does_not_move_the_marker(tmp_path):
    for out in (None, tmp_path / "elsewhere", tmp_path / "again"):
        guard = holdout_guard(out, git=InMemoryGit())
        assert guard.marker_path == HOLDOUT_MARKER
        assert guard.marker_path.relative_to(ROOT).as_posix() == "eval/dynamics_d05/holdout-opened.json"


def test_require_on_main_fetches_and_refuses_missing_seal(tmp_path):
    seal = tmp_path / "eval/seal.json"
    seal.parent.mkdir(parents=True)
    seal.write_bytes(b'{"a": 1}\n')
    git = InMemoryGit({"origin/main": {}})
    with pytest.raises(PreregistrationError):
        require_on_main(seal, git=git, root=tmp_path)
    assert git.fetches == 1
    git.push("origin/main", "eval/seal.json", b'{"a": 2}\n')
    with pytest.raises(PreregistrationError):
        require_on_main(seal, git=git, root=tmp_path)  # differs from main
    git.push("origin/main", "eval/seal.json", b'{"a": 1}\r\n')
    require_on_main(seal, git=git, root=tmp_path)
    assert git.fetches == 3


def test_real_guard_rejects_missing_seal(tmp_path):
    doc = tmp_path / "prereg.md"
    doc.write_text("v1\n", encoding="utf-8")
    real = HoldoutGuard(seal_path=tmp_path / "missing-seal.json", doc_path=doc, git=InMemoryGit(), root=tmp_path,
                        marker_path=tmp_path / "m.json", report_path=tmp_path / "r.json")
    with pytest.raises((HoldoutSealedError, FileNotFoundError)):
        real.open(open_holdout=True, prereg_sha256=normalized_sha256(doc))
    assert not (tmp_path / "m.json").exists()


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
        _record(series_id="us_small", licence=licence_for("me")),
        _record(series_id="us_hitec", licence=licence_for("ind10")),
    ):
        with pytest.raises(InputPolicyError):
            refuse_forbidden(bad)
    manifest = {"schema": MANIFEST_SCHEMA, "published": [_record(dataset_key="yfinance:SPY")]}
    manifest["manifest_sha256"] = canonical_hash(manifest)
    with pytest.raises(InputPolicyError):
        verify_manifest(manifest)


def test_published_set_is_registered_licences_only():
    assert set(PUBLISHED) == set(spec.SERIES) == {"us_market", "in_market"}
    for series in PUBLISHED.values():
        assert "proxy" in series.label and "not" in series.definition
        lic = licence_for(series.source)
        assert lic["status"] == "ACTIVE" and "publish_derived" in lic["permitted_uses"]
    assert set(LOCAL_SOURCES) == {"me", "ind10"} and not set(LOCAL_SOURCES) & set(SOURCES)
    for key in LOCAL_SOURCES:
        assert licence_for(key)["status"] == "UNVERIFIED"
    assert {"local:fr_hitec", "local:fr_small"} <= set(spec.LOCAL_ONLY_SERIES)


def test_french_local_only_series_carry_their_own_source_badge(tmp_path):
    import io
    import zipfile
    from hashlib import sha256 as _sha

    from src.dynamics_d05.data import FRENCH_LOCAL_BADGE, LOCAL_ONLY_BADGE, load_local_only

    text = "\n  Average Value Weighted Returns -- Daily\n,Lo 30,HiTec\n20000103,1.00,2.00\n20000104,-0.50,0.10\n"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("x.csv", text)
    raw = buffer.getvalue()
    french = tmp_path / "local-only/french"
    french.mkdir(parents=True)
    source = LOCAL_SOURCES["ind10"]
    (french / source.name).write_bytes(raw)
    (french / (source.name + ".meta.json")).write_text(json.dumps(
        {"source_url": source.url, "captured_at": "2026-11-29T00:00:00Z", "sha256": _sha(raw).hexdigest()}))
    series = load_local_only("local:fr_hitec", root=tmp_path)
    assert series.local_only and series.badge == FRENCH_LOCAL_BADGE
    assert "French Data Library" in series.badge and "yfinance" not in series.label.lower()
    assert series.provenance["licence"] == "UNVERIFIED" and LOCAL_ONLY_BADGE not in series.label


def test_french_and_iima_parsers_on_synthetic_bytes():
    import io
    import zipfile

    from src.dynamics_d05.data import LOCAL_FRENCH, parse_series

    text = ("header\n\n  Average Value Weighted Returns -- Daily\n,Lo 30,HiTec\n20000103,1.00,2.00\n"
            "20000104,-0.50,0.10\n\n  Average Equal Weighted Returns -- Daily\n,Lo 30,HiTec\n20000103,9,9\n")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("x.csv", text)
    rows = parse_series(LOCAL_FRENCH["local:fr_small"], buffer.getvalue())
    assert rows == [("2000-01-03", 0.01), ("2000-01-04", -0.005)]
    iima = b"Date,SMB,HML,WML,MF,RF\n1999-12-31,0,0,0,1,0.02\n2000-01-03,0,0,0,1.0,NA\n2000-01-04,0,0,0,1.0,0.02\n"
    assert parse_series(PUBLISHED["in_market"], iima) == [("2000-01-04", pytest.approx(0.0102))]


def test_committed_manifest_if_present_is_sealed_and_has_no_statistics():
    from src.dynamics_d05.data import MANIFEST_PATH, load_manifest

    if not MANIFEST_PATH.exists():
        pytest.skip("input manifest not sealed in this checkout")
    manifest = load_manifest()
    assert [r["series_id"] for r in manifest["published"]] == list(spec.SERIES)
    assert {d["series_id"] for d in manifest["dropped"]} == {"us_hitec", "us_small"}
    text = json.dumps(manifest).lower()
    for forbidden in ("mean", "variance\":", "stdev", "volatility\":", "qlike"):
        assert forbidden not in text
    assert manifest["local_only"]["committed"] is False


def test_committed_preregistration_seal_still_matches():
    from src.dynamics_d05.preregistration import SEAL_PATH, load_seal, verify_seal

    if not SEAL_PATH.exists():
        pytest.skip("preregistration not sealed in this checkout")
    seal = load_seal()
    verify_seal(seal)  # doc, spec, manifest, scripts, src/dynamics_d05 and imported src/dynamics unchanged
    assert seal["holdout_opened"] is False and not any(seal["claim_flags"].values())
    assert set(seal["library_versions"]) == set(spec.LIBRARIES)
    assert "scripts/run_dynamics_d05.py" in seal["code_sha256"]
    assert "src/dynamics/hawkes_identifiability.py" in seal["code_sha256"]
    assert "src/dynamics/ou_theory.py" in seal["code_sha256"]
    assert "src/truth/contracts.py" in seal["code_sha256"]
    if HOLDOUT_MARKER.exists():
        # Stage 2 opened the holdout once. The marker must bind exactly this preregistration and seal,
        # and the development selections must be committed beside it (fixed before any holdout score).
        marker = json.loads(HOLDOUT_MARKER.read_text(encoding="utf-8"))
        assert marker["preregistration_sha256"] == seal["preregistration_sha256"]
        assert marker["seal_sha256"] == seal["seal_sha256"]
        for sid in spec.SERIES:
            dev = json.loads((HOLDOUT_MARKER.parent / f"development-{sid}.json").read_text(encoding="utf-8"))
            assert dev["stage"] == "development" and dev["selected"]


# ----------------------------------------------------------------------------- dry run + ledger completeness

def test_synthetic_dry_run_records_exactly_the_registered_ledger(tmp_path):
    report = dry_run(tmp_path, n=2400, reps=100)
    assert report["SYNTHETIC"] is True
    assert report["ledger"]["n_hypotheses"] == 46 + 1
    assert report["ledger_unrecorded"] == []  # the runner computes everything registered, nothing else
    assert set(report["development"]["selected"]) == set(spec.GRIDS)
    verdict = report["final"]["verdicts"]["synthetic"]
    assert verdict["claim_flags"] == {k: False for k in verdict["claim_flags"]}
    assert set(report["holdout"]["sensitivity"]) == {"mcs@20", "spa@20", "mcs@120", "spa@120"}
    assert (tmp_path / "eval/holdout-opened.json").exists() and (tmp_path / "eval/holdout-report.json").exists()


def test_spec_hash_is_stable_and_covers_grids():
    payload = spec.spec_payload()
    assert payload["purge"] >= payload["horizon"] == 20
    assert payload["bootstrap"]["block"] == 60 and payload["bootstrap"]["sensitivity_blocks"] == [20, 60, 120]
    assert spec.spec_sha256() == canonical_hash(payload)
    assert sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()  # JSON-serializable
