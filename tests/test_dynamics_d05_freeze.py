"""Sabotage tests for the frozen D0.5 evidence: tampering a copy must make the verifier fail.

Each tamper is applied twice: once plainly (the freeze hashes catch it), and once followed by a
re-freeze of the copy with the freeze anchor bypassed (``expected_freeze=None``), so only the
recomputation of selections, labels, Holm verdicts, ledger replay, marker binding and claim flags
can catch it. Holdout QLIKE values feed no recomputed label, so that tamper is caught by the
freeze hashes only. A fully consistent coordinated rewrite is caught only by the anchor.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from src.dynamics_d05.data import ROOT
from src.dynamics_d05.ledger import HypothesisLedger
from src.dynamics_d05.runner import _jsonable, finalize, secondary_labels
from src.truth.contracts import canonical_hash
from scripts import freeze_dynamics_d0_5 as freezer
from scripts import verify_dynamics_d0_5 as verifier

FREEZE = ROOT / "eval/dynamics_d05/freeze.json"

pytestmark = pytest.mark.skipif(not FREEZE.exists(), reason="D0.5 not frozen in this checkout")


def _copy_tree(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    names = set(json.loads(FREEZE.read_text(encoding="utf-8"))["files"]) | {"eval/dynamics_d05/freeze.json"}
    for name in names:
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, target)
    return root


def _read(root: Path, name: str):
    return json.loads((root / "eval/dynamics_d05" / name).read_text(encoding="utf-8"))


def _write(root: Path, name: str, data) -> None:
    (root / "eval/dynamics_d05" / name).write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")


def _edit(root: Path, name: str, change) -> None:
    data = _read(root, name)
    change(data)
    _write(root, name, data)


def _refreeze(root: Path) -> None:
    _write(root, "freeze.json", freezer.build_freeze(root))


def _holdout_qlike(d):
    d["results"]["naive[window=20]"]["qlike"] = 0.2


def _spa_pvalue(d):
    d["spa"]["pvalues"]["consistent"] = 0.0049


def _report_pvalue(d):
    d["final"]["verdicts"]["in_market"]["spa_p_holm"] = 0.0408


def _selected_config(d):
    d["selected"]["garch"] = "garch[dist=t]"


def _dev_report_selection(d):
    d["series"]["us_market"]["selected"]["garch"] = "garch[dist=t]"


def _holdout_finalist(d):
    d["finalists"]["har"] = "har[scale=level]"  # in_market selected har[scale=log]


def _claim_flag(d):
    d["final"]["claim_flags"]["predictive_validity"] = True


def _claim_flag_registration(d):
    d["claim_flags"]["economic_utility"] = True


def _marker_hash(d):
    d["seal_sha256"] = "0" * 64


def _label(d):
    d["final"]["verdicts"]["in_market"]["label"] = "BEATS_PERSISTENCE"


def _general(d):
    d["final"]["general"] = "GENERAL_BEATS_PERSISTENCE"


def _stability(d):
    d["labels"]["stability"]["hawkes"] = "STABLE"


def _bootstrap_block(d):
    d["mcs"]["block"] = 20


def _ledger_status(d):
    d["entries"]["published::in_market::dev_descriptive::mcs_all_configs"]["status"] = "NOT_AVAILABLE"


def _duplicate_event(d):
    d["events"].append(dict(d["events"][-1]))


TAMPERS = {
    "holdout qlike": ("holdout-us_market.json", _holdout_qlike),
    "holdout SPA p-value": ("holdout-us_market.json", _spa_pvalue),
    "report Holm p-value": ("holdout-report.json", _report_pvalue),
    "development selected config": ("development-us_market.json", _selected_config),
    "development report selection": ("development-report.json", _dev_report_selection),
    "holdout finalist": ("holdout-in_market.json", _holdout_finalist),
    "claim flag in report": ("holdout-report.json", _claim_flag),
    "claim flag in prospective registration": ("prospective-registration.json", _claim_flag_registration),
    "marker seal hash": ("holdout-opened.json", _marker_hash),
    "series label": ("holdout-report.json", _label),
    "general rule": ("holdout-report.json", _general),
    "stability label": ("holdout-in_market.json", _stability),
    "bootstrap block": ("holdout-us_market.json", _bootstrap_block),
    "ledger status": ("ledger-published.json", _ledger_status),
    "duplicate ledger event": ("ledger-published.json", _duplicate_event),
}
SEMANTIC = [k for k in TAMPERS if k != "holdout qlike"]


def test_repo_passes_with_the_anchor():
    assert verifier.EXPECTED_FREEZE_SHA256 == json.loads(FREEZE.read_text(encoding="utf-8"))["freeze_sha256"]
    result = verifier.verify(ROOT)
    assert result["valid"] is True and result["anchored"] is True
    assert result["general"] == "SERIES_SPECIFIC" and result["n_hypotheses"] == 370
    assert result["claim_flags_all_false"] is True and result["claim_flag_blocks_checked"] == 6
    assert verifier.main([]) == 0


def test_untampered_copy_passes_and_refreezes_to_the_anchor(tmp_path):
    root = _copy_tree(tmp_path)
    assert verifier.verify(root)["valid"] is True
    _refreeze(root)
    assert verifier.verify(root)["valid"] is True  # same files -> same freeze_sha256 -> anchor holds


@pytest.mark.parametrize("case", sorted(TAMPERS))
def test_tamper_fails_on_freeze_hashes(tmp_path, case):
    root = _copy_tree(tmp_path)
    name, change = TAMPERS[case]
    _edit(root, name, change)
    with pytest.raises(verifier.VerificationError):
        verifier.verify(root, expected_freeze=None)
    assert verifier.main(["--root", str(root)]) == 1


@pytest.mark.parametrize("case", sorted(SEMANTIC))
def test_tamper_fails_after_refreeze(tmp_path, case):
    root = _copy_tree(tmp_path)
    name, change = TAMPERS[case]
    _edit(root, name, change)
    _refreeze(root)
    with pytest.raises(verifier.VerificationError):
        verifier.verify(root, expected_freeze=None)
    with pytest.raises(verifier.VerificationError, match="anchored freeze"):
        verifier.verify(root)


def test_coordinated_chain_tamper_fails_only_on_the_anchor(tmp_path):
    """Rewrite in_market to a consistent BEATS_PERSISTENCE story: every derived file agrees."""
    root = _copy_tree(tmp_path)
    held = {s: _read(root, f"holdout-{s}.json") for s in ("us_market", "in_market")}
    devs = {s: _read(root, f"development-{s}.json") for s in ("us_market", "in_market")}
    hold = held["in_market"]
    bench = hold["benchmark"]
    hold["spa"]["pvalues"] = {"consistent": 0.01, "lower": 0.01, "upper": 0.01}
    hold["spa"]["reject_benchmark_not_inferior"] = True
    hold["mcs"]["pvalues"][bench] = 0.01
    hold["mcs"]["included"] = sorted(m for m, p in hold["mcs"]["pvalues"].items() if p >= hold["mcs"]["alpha"])
    hold["mcs"]["excluded"] = sorted(m for m, p in hold["mcs"]["pvalues"].items() if p < hold["mcs"]["alpha"])
    for sid, h in held.items():
        h["labels"] = _jsonable(secondary_labels(devs[sid], h["finalists"], h["results"], h["mcs"]))
        _write(root, f"holdout-{sid}.json", h)
    fresh = HypothesisLedger.preregistered()
    final = _jsonable(finalize(held, fresh, "published"))
    assert final["general"] == "GENERAL_BEATS_PERSISTENCE"
    report = _read(root, "holdout-report.json")
    report["final"] = final
    _write(root, "holdout-report.json", report)
    ledger = _read(root, "ledger-published.json")
    for sid, h in held.items():
        def put(family, item, status, sid=sid):
            ledger["entries"][f"published::{sid}::{family}::{item}"]["status"] = status
        put("verdict", "spa_mcs_holm", final["verdicts"][sid]["label"])
        put("theory_label", "theory_vs_har", h["labels"]["theory_vs_har"])
        for family, label in h["labels"]["stability"].items():
            put("stability_label", family, label)
        for item, label in h["labels"]["calibration"].items():
            put("calibration_label", item, label)
    ledger["entries"]["published::*::general::cross_series_rule"]["status"] = final["general"]
    for event in ledger["events"]:
        event["status"] = ledger["entries"][event["key"]]["status"]
    _write(root, "ledger-published.json", ledger)
    _refreeze(root)
    # Every recomputation agrees with the rewritten chain; only the pinned anchor catches it.
    assert verifier.verify(root, expected_freeze=None)["general"] == "GENERAL_BEATS_PERSISTENCE"
    with pytest.raises(verifier.VerificationError, match="anchored freeze"):
        verifier.verify(root)
    assert verifier.main(["--root", str(root)]) == 1


def test_dropped_claim_flags_block_fails_after_refreeze(tmp_path):
    root = _copy_tree(tmp_path)
    reg = _read(root, "prospective-registration.json")
    del reg["claim_flags"]
    body = {k: v for k, v in reg.items() if k != "registration_sha256"}
    reg["registration_sha256"] = canonical_hash(body)  # keep the registration self-consistent
    _write(root, "prospective-registration.json", reg)
    _refreeze(root)
    with pytest.raises(verifier.VerificationError, match="claim_flags blocks"):
        verifier.verify(root, expected_freeze=None)


def test_extra_or_missing_evidence_file_fails(tmp_path):
    root = _copy_tree(tmp_path)
    (root / "eval/dynamics_d05/holdout-extra.json").write_text("{}", encoding="utf-8")
    with pytest.raises(verifier.VerificationError):
        verifier.verify(root)
    root = _copy_tree(tmp_path / "second")
    (root / "docs/dynamics-d0-5-results.md").write_text("edited\n", encoding="utf-8")
    with pytest.raises(verifier.VerificationError):
        verifier.verify(root)


def test_tampered_freeze_fails(tmp_path):
    root = _copy_tree(tmp_path)
    _edit(root, "freeze.json", lambda d: d.__setitem__("general", "NONE"))
    with pytest.raises(verifier.VerificationError, match="freeze_sha256 does not recompute"):
        verifier.verify(root)
    freeze = _read(root, "freeze.json")
    freeze["freeze_sha256"] = canonical_hash({k: v for k, v in freeze.items() if k != "freeze_sha256"})
    _write(root, "freeze.json", freeze)
    with pytest.raises(verifier.VerificationError, match="anchored freeze"):
        verifier.verify(root)
    with pytest.raises(verifier.VerificationError, match="freeze verdict summary"):
        verifier.verify(root, expected_freeze=None)


def test_freeze_refuses_to_overwrite():
    with pytest.raises(SystemExit):
        freezer.write_freeze(ROOT)
