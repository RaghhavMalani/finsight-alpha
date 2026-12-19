"""The D0.5 view export (scripts/export_dynamics_d05_view.py) against the frozen evidence.

Always (CI has no licensed inputs):
  - exactly one committed export; its bytes hash to its file name and to the generated pin;
  - its embedded export_sha256 recomputes, and its embedded source hashes equal both the
    LF-normalized hashes of the frozen files on disk and the hashes freeze.json lists;
  - the sections computable from the frozen files alone (scoreboard, local-only agreement,
    Hawkes, regime sweep) equal a fresh build of them;
  - claim flags are all false, the EXPLORATORY status is present, and no raw-return field exists.
With the licensed published inputs on this machine, the full export is rebuilt twice and must be
byte-identical to itself and to the committed file (determinism).
"""

from __future__ import annotations

import json
import re
from hashlib import sha256
from pathlib import Path

import pytest

from scripts import export_dynamics_d05_view as exporter
from src.dynamics_d05.data import data_root
from src.dynamics_d05.preregistration import normalized_sha256
from src.truth.contracts import canonical_hash

ROOT = exporter.ROOT


def _committed() -> tuple[Path, bytes, dict]:
    found = exporter.committed()
    assert found is not None, "expected exactly one committed d05-view.<sha16>.json"
    path, body = found
    return path, body, json.loads(body)


def _inputs_present() -> bool:
    try:
        published = data_root() / "published"
    except Exception:
        return False
    return all((published / name).is_file() for name in ("french-ff3-daily.zip", "iima-daily.csv"))


def test_committed_export_is_content_addressed_and_pinned():
    path, body, view = _committed()
    digest = sha256(body).hexdigest()
    assert path.name == f"d05-view.{digest[:16]}.json"
    pin = exporter.PIN.read_bytes().replace(b"\r\n", b"\n").decode()
    assert pin == exporter.pin_text(path.name, digest, len(body))
    assert len(body) <= exporter.MAX_BYTES
    assert view["schema"] == exporter.SCHEMA
    assert canonical_hash({k: v for k, v in view.items() if k != "export_sha256"}) == view["export_sha256"]


def test_embedded_hashes_match_the_frozen_files_and_the_freeze():
    _, _, view = _committed()
    freeze = json.loads((ROOT / "eval/dynamics_d05/freeze.json").read_text(encoding="utf-8"))
    ev = view["evidence"]
    assert ev["anchored"] is True and ev["verified"] is True
    for key in ("freeze_sha256", "seal_sha256", "spec_sha256", "preregistration_sha256"):
        assert ev[key] == freeze[key], key
    assert ev["freeze_sha256"] == exporter.verifier.EXPECTED_FREEZE_SHA256
    assert sorted(ev["files"]) == sorted(exporter.SOURCE_FILES)
    for rel, digest in ev["files"].items():
        assert normalized_sha256(ROOT / rel) == digest, rel
        if rel != "eval/dynamics_d05/freeze.json":
            assert freeze["files"][rel] == digest, rel
    reg = json.loads((ROOT / "eval/dynamics_d05/prospective-registration.json").read_text(encoding="utf-8"))
    assert ev["registration_sha256"] == reg["registration_sha256"]


def test_model_sections_recompute_from_the_frozen_files():
    _, _, view = _committed()
    exporter.verified_evidence()
    load = exporter._load
    fresh = exporter.model_sections(load("eval/dynamics_d05/prospective-registration.json"),
                                    load("eval/dynamics_d05/holdout-report.json"),
                                    load("eval/dynamics_d05/development-report.json"))
    # Round-trip through JSON so tuples and floats compare as the committed bytes do.
    fresh = json.loads(json.dumps(fresh, sort_keys=True))
    for key, section in fresh.items():
        assert view[key] == section, key


def test_the_check_without_inputs_notices_a_changed_page(monkeypatch, tmp_path):
    assert exporter.check_frozen() == []
    path, body, view = _committed()
    changed = json.loads(body)
    section = next(k for k in ("scoreboard", "regime", "hawkes") if k in changed)
    changed[section] = {"changed": 1}
    changed["evidence"]["files"] = {}
    changed["claim_flags"] = dict.fromkeys(changed["claim_flags"], True)
    monkeypatch.setattr(exporter, "committed", lambda: (path, json.dumps(changed).encode()))
    said = " ".join(exporter.check_frozen())
    for part in (f"section {section} differs", "does not hash to its name", "does not pin", "other source files", "every claim flag false", "export_sha256"):
        assert part in said


def test_honesty_invariants():
    _, body, view = _committed()
    assert view["status"]["label"] == "EXPLORATORY"
    assert view["claim_flags"] and all(v is False for v in view["claim_flags"].values())
    assert {e["status"] for e in view["hawkes"]["cross_edges"]} == {"not estimated"}
    for sid, h in view["hawkes"]["series"].items():
        assert h["decay_identified"] is False and h["beta_at_lower_bound"] is True, sid
    assert view["regime"]["in_market"]["linear"] is True
    for sid, lic in ((s, view["series"][s]["licence"]) for s in view["series_order"]):
        assert lic["status"] == "ACTIVE" and "publish_derived" in lic["permitted_uses"], sid
    text = body.decode("utf-8").lower()
    # No raw-return or local-only payload fields.
    for forbidden in ('"returns"', '"log_returns"', '"simple_returns"', "local-only/", '"local:'):
        assert forbidden not in text, forbidden
    assert not re.search(r"yfinance_provider|load_local_only", text)


def test_export_refuses_evidence_the_verifier_rejects(monkeypatch):
    def reject(root):
        raise exporter.verifier.VerificationError("tampered")

    monkeypatch.setattr(exporter.verifier, "verify", reject)
    with pytest.raises(exporter.ExportError):
        exporter.verified_evidence()


def test_export_refuses_an_unlicensed_series(monkeypatch):
    monkeypatch.setattr(exporter, "derived_publication_license",
                        lambda key, org: {"status": "UNVERIFIED", "permitted_uses": []})
    manifest = exporter._load("eval/dynamics_d05/input-manifest.json")
    with pytest.raises(exporter.ExportError):
        exporter.licensed_series(manifest)


@pytest.mark.skipif(not _inputs_present(), reason="licensed D0.5 inputs are not on this machine (CI)")
def test_full_export_is_deterministic_and_matches_the_committed_file():
    _, body, _ = _committed()
    first = exporter.build()
    second = exporter.build()
    assert first == second
    assert first == body
