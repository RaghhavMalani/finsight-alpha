"""dynamics-d0.5.1: the frozen artifact verifies, every guard bites, and D0.5 is untouched."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from scripts import freeze_dynamics_d0_5_1 as freeze_mod
from scripts import verify_dynamics_d0_5_1 as verify
from src.dynamics_d05.data import data_root
from src.dynamics_d05.preregistration import normalized_sha256
from src.licensing.registry import ADDITIONAL_PUBLIC_RESEARCH_SOURCES, publication_license
from src.data.license_policy import PUBLIC_RESEARCH_SOURCES, derived_publication_license

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "eval/dynamics_d051"


def _copy(tmp: Path) -> Path:
    freeze = json.loads((BASE / "freeze.json").read_text(encoding="utf-8"))
    names = set(freeze["files"]) | {verify.PARENT_FREEZE, verify.PARENT_REPORT, "eval/dynamics_d051/freeze.json"}
    for name in names:
        dst = tmp / name
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, dst)
    return tmp


def _edit(root: Path, rel: str, fn) -> None:
    """Edit a JSON file the way a careful tamperer would: re-hash it in freeze.json too.

    The anchored freeze sha is bypassed in these tests (expected_freeze=None), so the hash check
    cannot catch the edit and only the specific guard under test can.
    """
    path = root / rel
    obj = json.loads(path.read_text(encoding="utf-8"))
    fn(obj)
    path.write_text(json.dumps(obj, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    fz = root / "eval/dynamics_d051/freeze.json"
    freeze = json.loads(fz.read_text(encoding="utf-8"))
    if rel in freeze["files"]:
        freeze["files"][rel] = normalized_sha256(path)
        fz.write_text(json.dumps(freeze, indent=1, sort_keys=True) + "\n", encoding="utf-8")


def test_committed_artifact_verifies():
    assert verify.problems() == []


def test_d05_untouched_and_labels_locked():
    report = json.loads((BASE / "report.json").read_text(encoding="utf-8"))
    parent = json.loads((ROOT / "eval/dynamics_d05/freeze.json").read_text(encoding="utf-8"))
    assert report["parent"]["verdicts"] == parent["verdicts"]
    assert report["status"]["label"] == "EXPLORATORY"
    small = json.loads((BASE / "series-us_small.json").read_text(encoding="utf-8"))
    assert small["verdict"]["label"] == "NO_EVIDENCE_BEYOND_PERSISTENCE"
    assert small["near_threshold"]["near"] is True
    # The post-hoc families would flip it; they are reported and never decisive.
    for fam in report["sensitivity_families"].values():
        assert fam["decisive"] is False and fam["series"]["us_small"]["label"] == "BEATS_PERSISTENCE"


def test_registry_never_shadows_the_sealed_policy():
    assert not set(ADDITIONAL_PUBLIC_RESEARCH_SOURCES) & set(PUBLIC_RESEARCH_SOURCES)
    for key in ADDITIONAL_PUBLIC_RESEARCH_SOURCES:
        assert derived_publication_license(key, None)["status"] != "ACTIVE"  # sealed policy unchanged
        assert publication_license(key)["status"] == "ACTIVE"
    assert publication_license("ken-french:daily-factors") == derived_publication_license("ken-french:daily-factors", None)
    assert publication_license("yfinance:SPY")["status"] != "ACTIVE"


SABOTAGE = [
    ("eval/dynamics_d051/series-us_small.json", lambda o: o["verdict"].__setitem__("label", "BEATS_PERSISTENCE"),
     "label does not follow"),
    ("eval/dynamics_d051/series-us_small.json", lambda o: o["verdict"].__setitem__("spa_p_holm", 0.017),
     "own step-down product"),
    ("eval/dynamics_d051/series-us_small.json", lambda o: o["near_threshold"].__setitem__("near", False),
     "near-threshold flag"),
    ("eval/dynamics_d051/series-us_hitec.json", lambda o: o["claim_flags"].__setitem__("predictive_validity", True),
     "a claim flag is true"),
    ("eval/dynamics_d051/series-us_hitec.json", lambda o: o["licence"].__setitem__("basis", "anything goes"),
     "licence entry differs"),
    ("eval/dynamics_d051/report.json",
     lambda o: o["sensitivity_families"]["french_pair"].__setitem__("decisive", True), "marked decisive"),
    ("eval/dynamics_d051/report.json", lambda o: o["status"].__setitem__("label", "CONFIRMATORY"),
     "must be labelled EXPLORATORY"),
    ("eval/dynamics_d05/freeze.json", lambda o: o.__setitem__("general", "NONE"), "D0.5 freeze changed"),
]


@pytest.mark.parametrize("rel,fn,expect", SABOTAGE, ids=[s[2] for s in SABOTAGE])
def test_sabotage_is_caught_by_its_own_guard(tmp_path, rel, fn, expect):
    root = _copy(tmp_path)
    assert verify.problems(root, expected_freeze=None) == []
    _edit(root, rel, fn)
    bad = verify.problems(root, expected_freeze=None)
    assert not any("frozen file changed" in b for b in bad), bad  # the re-hash defeated the hash check
    assert any(expect in b for b in bad), bad


def test_rehashed_freeze_is_caught_by_the_anchor(tmp_path):
    root = _copy(tmp_path)
    assert verify.problems(root) == []
    _edit(root, "eval/dynamics_d051/series-us_small.json", lambda o: o["verdict"].__setitem__("label", "X"))
    assert any("anchored freeze" in b for b in verify.problems(root))


def test_raw_series_key_is_caught(tmp_path):
    root = _copy(tmp_path)
    _edit(root, "eval/dynamics_d051/series-us_small.json", lambda o: o.__setitem__("returns", [0.01]))
    assert any("raw series keys" in b for b in verify.problems(root, expected_freeze=None))


@pytest.mark.parametrize("status", ["NOT_GRANTED", "REVOKED", "EXPIRED"])
def test_a_sealed_or_org_denial_stands(monkeypatch, status):
    from src.licensing import registry

    key = "ken-french:industry10-daily"
    monkeypatch.setattr(registry, "derived_publication_license",
                        lambda k, org=None: {"status": status, "permitted_uses": [], "dataset_key": k})
    assert registry.publication_license(key, 7)["status"] == status


@pytest.mark.skipif(not (data_root() / "local-only-results" / "holdout-report.json").is_file(),
                    reason="the local-only result files live only in the owner's data dir")
def test_rebuild_is_byte_identical():
    files = freeze_mod.build()
    for name, data in files.items():
        assert (ROOT / name).read_bytes().replace(b"\r\n", b"\n") == data, name
