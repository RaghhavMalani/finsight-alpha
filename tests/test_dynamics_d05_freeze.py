"""Sabotage tests for the frozen D0.5 evidence: tampering a copy must make the verifier fail.

Each tamper is applied twice: once plainly (the freeze hashes catch it), and once followed by a
re-freeze of the copy (so only the recomputation of selections, labels, Holm verdicts, marker
binding and claim flags can catch it). Holdout QLIKE values feed no recomputed label, so that
tamper is caught by the freeze hashes only.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from src.dynamics_d05.data import ROOT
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


def _edit(root: Path, name: str, change) -> None:
    path = root / "eval/dynamics_d05" / name
    data = json.loads(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")


def _refreeze(root: Path) -> None:
    record = freezer.build_freeze(root)
    (root / "eval/dynamics_d05/freeze.json").write_text(json.dumps(record, indent=2, sort_keys=True), encoding="utf-8")


def _holdout_qlike(d):
    d["results"]["naive[window=20]"]["qlike"] = 0.2


def _spa_pvalue(d):
    d["spa"]["pvalues"]["consistent"] = 0.0049


def _report_pvalue(d):
    d["final"]["verdicts"]["in_market"]["spa_p_holm"] = 0.0408


def _selected_config(d):
    d["selected"]["garch"] = "garch[dist=t]"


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


TAMPERS = {
    "holdout qlike": ("holdout-us_market.json", _holdout_qlike),
    "holdout SPA p-value": ("holdout-us_market.json", _spa_pvalue),
    "report Holm p-value": ("holdout-report.json", _report_pvalue),
    "development selected config": ("development-us_market.json", _selected_config),
    "holdout finalist": ("holdout-in_market.json", _holdout_finalist),
    "claim flag in report": ("holdout-report.json", _claim_flag),
    "claim flag in prospective registration": ("prospective-registration.json", _claim_flag_registration),
    "marker seal hash": ("holdout-opened.json", _marker_hash),
    "series label": ("holdout-report.json", _label),
    "general rule": ("holdout-report.json", _general),
    "stability label": ("holdout-in_market.json", _stability),
}
SEMANTIC = [k for k in TAMPERS if k != "holdout qlike"]


def test_untampered_copy_and_repo_pass(tmp_path):
    root = _copy_tree(tmp_path)
    assert verifier.verify(root)["valid"] is True
    result = verifier.verify(ROOT)
    assert result["general"] == "SERIES_SPECIFIC" and result["n_hypotheses"] == 370
    assert result["claim_flags_all_false"] is True


def test_refreezing_an_untampered_copy_still_passes(tmp_path):
    root = _copy_tree(tmp_path)
    _refreeze(root)
    assert verifier.verify(root)["valid"] is True


@pytest.mark.parametrize("case", sorted(TAMPERS))
def test_tamper_fails_on_freeze_hashes(tmp_path, case):
    root = _copy_tree(tmp_path)
    name, change = TAMPERS[case]
    _edit(root, name, change)
    with pytest.raises(verifier.VerificationError):
        verifier.verify(root)
    assert verifier.main(["--root", str(root)]) == 1


@pytest.mark.parametrize("case", sorted(SEMANTIC))
def test_tamper_fails_after_refreeze(tmp_path, case):
    root = _copy_tree(tmp_path)
    name, change = TAMPERS[case]
    _edit(root, name, change)
    _refreeze(root)
    with pytest.raises(verifier.VerificationError):
        verifier.verify(root)


def test_extra_or_missing_evidence_file_fails(tmp_path):
    root = _copy_tree(tmp_path)
    (root / "eval/dynamics_d05/holdout-extra.json").write_text("{}", encoding="utf-8")
    with pytest.raises(verifier.VerificationError):
        verifier.verify(root)
    root = _copy_tree(tmp_path / "second")
    (root / "docs/dynamics-d0-5-results.md").write_text("edited\n", encoding="utf-8")
    with pytest.raises(verifier.VerificationError):
        verifier.verify(root)


def test_tampered_freeze_hash_fails(tmp_path):
    root = _copy_tree(tmp_path)
    _edit(root, "freeze.json", lambda d: d.__setitem__("general", "NONE"))
    with pytest.raises(verifier.VerificationError):
        verifier.verify(root)


def test_freeze_refuses_to_overwrite():
    with pytest.raises(SystemExit):
        freezer.write_freeze(ROOT)
