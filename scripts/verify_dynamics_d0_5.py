"""Verify the frozen Dynamics D0.5 evidence without network access or the input data.

Checks, from the committed files only:
  - anchor: freeze.json's freeze_sha256 and the seal's seal_sha256 equal the constants pinned below,
    so a coordinated rewrite of the evidence plus a re-freeze still fails;
  - freeze.json: every listed file's LF-normalized SHA-256, the file set, and freeze_sha256;
  - the preregistration seal still matches (hashes; library versions are not checked here);
  - the holdout marker binds the seal; the reports bind the seal and the spec;
  - the bootstrap settings (alpha, block, reps, seeds) equal the frozen spec;
  - each family's development selection = argmin pooled dev QLIKE (ties: CPU seconds, then id),
    and the development report lists the same selections;
  - the secondary labels, the Holm adjustment across the published series, each series label and
    the GENERAL / SERIES_SPECIFIC rule, recomputed with src.dynamics_d05.runner;
  - the ledger: 370 entries, nothing unrecorded in the published scope, entries_sha256, its events
    replay exactly to its entries, and every recorded label equals the recomputed one;
  - the prospective registration binds the seal, the sealed library versions and the finalists;
  - exactly the six expected claim_flags blocks exist and every claim flag is false.

With ``--root DIR`` the evidence files under DIR are checked, but ``verify_seal`` still hashes the
sealed code of the running repository (``src/dynamics_d05``, the D0.5 scripts, ``src/dynamics``).
The copies under DIR are bound transitively: the freeze hashes them, and every frozen copy that the
seal also lists must carry the seal's hash.

  python scripts/verify_dynamics_d0_5.py [--root DIR]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.dynamics_d05 import spec  # noqa: E402
from src.dynamics_d05.ledger import (CALIBRATION_ITEMS, SENSITIVITY_ITEMS, STABILITY_ITEMS,  # noqa: E402
                                     HypothesisLedger, LedgerError)
from src.dynamics_d05.preregistration import DOC_PATH, SEAL_SCHEMA, normalized_sha256, verify_seal  # noqa: E402
from src.dynamics_d05.runner import CLAIM_FLAGS, _jsonable, finalize, secondary_labels  # noqa: E402
from src.truth.contracts import canonical_hash  # noqa: E402

EVAL_REL = "eval/dynamics_d05"
FREEZE_SCHEMA = "dynamics-d05-freeze/1"
REGISTRATION_SCHEMA = "dynamics-d05-prospective-registration/1"
DOC_REL = "docs/dynamics-d0-5-preregistration.md"
N_HYPOTHESES = 370

# Anchors. Changing either constant re-points the verifier at different evidence: it requires a
# reviewed PR that explains why the frozen evidence changed. Never update them to make CI pass.
EXPECTED_FREEZE_SHA256 = "3b7f9c89ea00689fa74019818cf8924b900de9e0a32a87af327a85cc63d7281a"
EXPECTED_SEAL_SHA256 = "3c2fe775a98fdce2f065631224c02064e719e3da0616ab14f7507387e556dd9d"

# The only claim_flags blocks the frozen evidence may contain (file -> JSON paths).
EXPECTED_CLAIM_BLOCKS = {
    "freeze.json": ("claim_flags",),
    "holdout-report.json": ("final.claim_flags", "final.verdicts.in_market.claim_flags",
                            "final.verdicts.us_market.claim_flags"),
    "preregistration-seal.json": ("claim_flags",),
    "prospective-registration.json": ("claim_flags",),
}
DEV_STAGE_FAMILIES = ("forecast", "dev_descriptive")


class VerificationError(AssertionError):
    pass


def check(condition: bool, message: str) -> None:
    if not condition:
        raise VerificationError(message)


def _load(path: Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _claim_blocks(value: Any, where: str, path: str = "") -> list[str]:
    """Every claim flag anywhere must be False; returns the JSON paths of claim_flags blocks."""
    found: list[str] = []
    if isinstance(value, dict):
        for key, item in value.items():
            here = f"{path}.{key}" if path else str(key)
            if key in CLAIM_FLAGS:
                check(item is False, f"claim flag {key} is not false in {where} at {here}")
            if key == "claim_flags":
                check(item == CLAIM_FLAGS, f"claim_flags block altered in {where} at {here}")
                found.append(here)
            found += _claim_blocks(item, where, here)
    elif isinstance(value, list):
        for i, item in enumerate(value):
            found += _claim_blocks(item, where, f"{path}[{i}]")
    return found


def verify_freeze(root: Path, expected_freeze: str | None) -> dict[str, Any]:
    eval_dir = root / EVAL_REL
    freeze = _load(eval_dir / "freeze.json")
    if expected_freeze is not None:
        check(freeze.get("freeze_sha256") == expected_freeze,
              "freeze.json is not the anchored freeze (EXPECTED_FREEZE_SHA256)")
    check(freeze.get("schema") == FREEZE_SCHEMA and freeze.get("version") == spec.VERSION, "freeze schema/version")
    body = {k: v for k, v in freeze.items() if k != "freeze_sha256"}
    check(canonical_hash(body) == freeze.get("freeze_sha256"), "freeze_sha256 does not recompute")
    check(freeze.get("n_hypotheses") == N_HYPOTHESES, "freeze n_hypotheses")
    for name, digest in freeze["files"].items():
        path = root / name
        check(path.is_file(), "frozen file missing: " + name)
        check(normalized_sha256(path) == digest, "frozen file changed: " + name)
    present = {p.relative_to(root).as_posix() for p in eval_dir.rglob("*") if p.is_file()}
    listed = {n for n in freeze["files"] if n.startswith(EVAL_REL + "/")}
    check(present - {EVAL_REL + "/freeze.json"} == listed, "eval/dynamics_d05 file set differs from the freeze")
    code = {p.relative_to(root).as_posix() for p in (root / "src/dynamics_d05").rglob("*.py")
            if "__pycache__" not in p.parts}
    check(code <= set(freeze["files"]), "src/dynamics_d05 has files outside the freeze")
    for required in (DOC_REL, "docs/dynamics-d0-5-results.md", "scripts/run_dynamics_d05.py",
                     EVAL_REL + "/prospective-registration.json"):
        check(required in freeze["files"], "freeze does not bind " + required)
    return freeze


def verify_seal_and_marker(root: Path, freeze: dict[str, Any]) -> dict[str, Any]:
    eval_dir = root / EVAL_REL
    seal = _load(eval_dir / "preregistration-seal.json")
    check(seal.get("schema") == SEAL_SCHEMA, "seal schema")
    check(seal.get("seal_sha256") == EXPECTED_SEAL_SHA256, "seal is not the anchored seal (EXPECTED_SEAL_SHA256)")
    # Hashes of the doc, spec, manifest and the running repo's sealed code; library versions are
    # only checked where a real run computes (CI does not pin numpy/scipy/pandas).
    verify_seal(seal, DOC_PATH, eval_dir / "input-manifest.json", check_environment=False)
    check(normalized_sha256(root / DOC_REL) == seal["preregistration_sha256"], "preregistration doc changed")
    for name, digest in seal["code_sha256"].items():
        if name in freeze["files"]:
            check(freeze["files"][name] == digest, "frozen copy differs from the seal: " + name)
    for key in ("preregistration_sha256", "seal_sha256", "spec_sha256", "input_manifest_sha256"):
        check(freeze[key] == seal[key], "freeze does not bind the seal's " + key)
    check(seal["holdout_opened"] is False, "seal altered")
    marker = _load(eval_dir / "holdout-opened.json")
    check(marker.get("preregistration_sha256") == seal["preregistration_sha256"], "marker does not bind the seal")
    check(marker.get("seal_sha256") == seal["seal_sha256"], "marker does not bind the seal hash")
    return seal


def recompute_selection(dev: dict[str, Any]) -> dict[str, str]:
    """runner.development: per family min over (pooled dev QLIKE, cpu_seconds, config id) of OK rows."""
    selected = {}
    for family, _ in spec.all_configs():
        ok = [(row["qlike"], row["cpu_seconds"], cid) for cid, row in dev["results"].items()
              if row["family"] == family and row["status"] == "OK"]
        if ok:
            selected[family] = min(ok)[2]
    return selected


def _check_bootstrap(test: dict[str, Any], kind: str, block: int, where: str) -> None:
    alpha = spec.MCS_ALPHA if kind == "mcs" else spec.SPA_ALPHA
    seed = spec.SEEDS[kind]
    check(test["alpha"] == alpha and test["block"] == block and test["reps"] == spec.BOOTSTRAP_REPS
          and test["seed"] == seed and test["bootstrap"] == spec.BOOTSTRAP,
          f"{where}: {kind} settings differ from the frozen spec")
    if kind == "mcs":
        check(test["method"] == spec.MCS_METHOD, where + ": MCS method")
    else:
        check(test["decision_pvalue"] == "consistent", where + ": SPA decision p-value")


def verify_series(root: Path, sid: str) -> tuple[dict[str, Any], dict[str, Any]]:
    tag = sid.replace(":", "_")
    dev = _load(root / EVAL_REL / f"development-{tag}.json")
    hold = _load(root / EVAL_REL / f"holdout-{tag}.json")
    bench = spec.config_id(*spec.BENCHMARK)
    check(dev["series_id"] == sid and hold["series_id"] == sid, sid + ": series id")
    check(sorted(dev["results"]) == sorted(spec.config_id(f, c) for f, c in spec.all_configs()),
          sid + ": development configurations differ from the preregistered grid")
    check(dev["benchmark"] == bench and hold["benchmark"] == bench, sid + ": benchmark")
    check(recompute_selection(dev) == dev["selected"], sid + ": development selection does not recompute")
    check(hold["finalists"] == dev["selected"], sid + ": holdout finalists differ from the development selection")
    _check_bootstrap(dev["mcs_all_configs"], "mcs", spec.BOOTSTRAP_BLOCK, sid + " development")
    _check_bootstrap(dev["spa_all_configs"], "spa", spec.BOOTSTRAP_BLOCK, sid + " development")
    ids = set(hold["finalists"].values()) | {bench}
    check(set(hold["results"]) == ids, sid + ": holdout result set")
    for cid, row in hold["results"].items():
        cov = row["coverage"]
        check(row["status"] == "OK" and row["n"] == spec.HOLDOUT_ORIGINS, sid + ": holdout row " + cid)
        check(cov["nominal"] == spec.NOMINAL_COVERAGE and cov["ci_level"] == spec.COVERAGE_CI
              and cov["block"] == spec.BOOTSTRAP_BLOCK, sid + ": coverage settings " + cid)
        check(cov["calibrated"] == (cov["ci"][0] <= spec.NOMINAL_COVERAGE <= cov["ci"][1]),
              sid + ": coverage label " + cid)
    _check_bootstrap(hold["mcs"], "mcs", spec.BOOTSTRAP_BLOCK, sid + " holdout")
    _check_bootstrap(hold["spa"], "spa", spec.BOOTSTRAP_BLOCK, sid + " holdout")
    check(sorted(hold["sensitivity"]) == sorted(SENSITIVITY_ITEMS), sid + ": sensitivity set")
    for name, test in hold["sensitivity"].items():
        kind, block = name.split("@")
        check(int(block) in spec.SENSITIVITY_BLOCKS and int(block) != spec.BOOTSTRAP_BLOCK, sid + ": " + name)
        _check_bootstrap(test, kind, int(block), f"{sid} {name}")
    for name, mcs in [("mcs", hold["mcs"])] + [(k, v) for k, v in hold["sensitivity"].items() if k.startswith("mcs")]:
        inside = sorted(m for m, p in mcs["pvalues"].items() if p >= mcs["alpha"])
        check(inside == sorted(mcs["included"]), f"{sid}: {name} membership does not match its p-values")
    for name, spa in [("spa", hold["spa"])] + [(k, v) for k, v in hold["sensitivity"].items() if k.startswith("spa")]:
        check(spa["reject_benchmark_not_inferior"] == (spa["pvalues"]["consistent"] < spec.SPA_ALPHA),
              f"{sid}: {name} decision does not match its p-value")
    labels = secondary_labels(dev, hold["finalists"], hold["results"], hold["mcs"])
    check(_jsonable(labels) == hold["labels"], sid + ": secondary labels do not recompute")
    return dev, hold


def verify_reports(root: Path, seal: dict[str, Any], devs: dict[str, Any], held: dict[str, Any]) -> dict[str, Any]:
    report = _load(root / EVAL_REL / "holdout-report.json")
    dev_report = _load(root / EVAL_REL / "development-report.json")
    for r in (report, dev_report):
        check(r["version"] == spec.VERSION and r["scope"] == "published" and r["local_only"] is False, "report scope")
        check(r["seal_sha256"] == seal["seal_sha256"] and r["spec_sha256"] == seal["spec_sha256"],
              "report does not bind the seal")
    check(dev_report["stage"] == "development", "development report stage")
    check(sorted(dev_report["series"]) == sorted(spec.SERIES), "development report series")
    for sid in spec.SERIES:
        check(dev_report["series"][sid]["selected"] == devs[sid]["selected"],
              sid + ": development report selection differs from the development file")
    check(report["stage"] == "holdout" and report["ledger_unrecorded"] == [], "published scope has unrecorded items")
    final = finalize(held, HypothesisLedger.preregistered(), "published")
    check(_jsonable(final) == report["final"], "Holm-adjusted verdicts or the general rule do not recompute")
    return report


def _replay(ledger: HypothesisLedger) -> None:
    """The events must replay onto a fresh preregistered ledger to exactly the saved entries."""
    fresh = HypothesisLedger.preregistered(ledger.scopes["published"], ledger.scopes["local-only"])
    seen = set()
    for event in ledger.events:
        key = event["key"]
        check(key not in seen, "duplicate ledger event: " + key)
        seen.add(key)
        scope, series, family, item = key.split("::", 3)
        expected_stage = "development" if family in DEV_STAGE_FAMILIES else "holdout"
        check(event["stage"] == expected_stage, "ledger event stage: " + key)
        try:
            fresh.record(series, family, item, event["stage"], event["status"], scope=scope)
        except LedgerError as error:
            raise VerificationError("ledger event does not replay: " + str(error)) from error
    check(fresh.entries == ledger.entries, "ledger entries are not the replay of its events")


def verify_ledger(root: Path, report: dict[str, Any], devs: dict[str, Any], helds: dict[str, Any]) -> dict[str, Any]:
    ledger = HypothesisLedger.load(root / EVAL_REL / "ledger-published.json")
    check(ledger.n_hypotheses == N_HYPOTHESES, "ledger size")
    check(ledger.unrecorded("published") == [], "ledger has unrecorded published items")
    check(not any(e["scope"] == "local-only" and e["status"] != "REGISTERED" for e in ledger.entries.values()),
          "published ledger records local-only items")
    _replay(ledger)
    summary = ledger.summary()
    # entries_sha256 covers the keys only, so every status is checked explicitly below.
    check(summary["entries_sha256"] == report["ledger"]["entries_sha256"], "ledger entries_sha256")
    check(report["ledger"]["n_hypotheses"] == N_HYPOTHESES, "report n_hypotheses")
    status = {k: e["status"] for k, e in ledger.entries.items()}

    def at(series: str, family: str, item: str) -> str:
        return status[HypothesisLedger.key("published", series, family, item)]

    final = report["final"]
    check(at("*", "general", "cross_series_rule") == final["general"], "ledger general label")
    for sid, hold in helds.items():
        labels = hold["labels"]
        check(at(sid, "verdict", "spa_mcs_holm") == final["verdicts"][sid]["label"], sid + ": ledger verdict")
        check(at(sid, "theory_label", "theory_vs_har") == labels["theory_vs_har"], sid + ": ledger theory label")
        for family in STABILITY_ITEMS:
            check(at(sid, "stability_label", family) == labels["stability"].get(family, "NOT_AVAILABLE"),
                  sid + ": ledger stability " + family)
        for item in CALIBRATION_ITEMS:
            check(at(sid, "calibration_label", item) == labels["calibration"].get(item, "NOT_AVAILABLE"),
                  sid + ": ledger calibration " + item)
        for item in SENSITIVITY_ITEMS:
            check(at(sid, "sensitivity", item) == "REPORTED_NOT_DECISIVE", sid + ": ledger sensitivity")
        for item in ("mcs_all_configs", "spa_all_configs"):
            check(at(sid, "dev_descriptive", item) == "EVALUATED", sid + ": ledger dev_descriptive " + item)
        for cid, row in devs[sid]["results"].items():
            expected = "EVALUATED" if row["status"] == "OK" else "FIT_FAILED"
            check(at(sid, "forecast", cid) == expected, sid + ": ledger forecast " + cid)
    return summary


def verify_registration(root: Path, seal: dict[str, Any], helds: dict[str, Any]) -> dict[str, Any]:
    reg = _load(root / EVAL_REL / "prospective-registration.json")
    check(reg.get("schema") == REGISTRATION_SCHEMA and reg.get("status") == "REGISTERED_NOT_SCORED",
          "prospective registration schema/status")
    body = {k: v for k, v in reg.items() if k != "registration_sha256"}
    check(canonical_hash(body) == reg.get("registration_sha256"), "registration_sha256 does not recompute")
    for key in ("preregistration_sha256", "seal_sha256", "spec_sha256", "input_manifest_sha256"):
        check(reg[key] == seal[key], "prospective registration does not bind the seal's " + key)
    check(reg["library_versions"] == seal["library_versions"], "registration library versions differ from the seal")
    check(reg.get("blas_threads") == 1 and isinstance(reg.get("registered_at"), str),
          "registration must record single-threaded BLAS and its timestamp")
    check(reg["preregistered_prospective"] == spec.PROSPECTIVE, "prospective rules differ from the spec")
    check(sorted(reg["series"]) == sorted(spec.SERIES), "prospective series")
    for sid, entry in reg["series"].items():
        hold = helds[sid]
        check(entry["finalists"] == hold["finalists"] and entry["benchmark"] == hold["benchmark"],
              sid + ": prospective finalists differ from the holdout finalists")
        ids = list(dict.fromkeys(list(hold["finalists"].values()) + [hold["benchmark"]]))
        check(entry["config_ids"] == ids and sorted(entry["models"]) == sorted(ids), sid + ": prospective models")
        for cid, model in entry["models"].items():
            check(canonical_hash(model["parameters"]) == model["parameters_sha256"], sid + ": parameters " + cid)
    return reg


def verify_claim_flags(root: Path) -> int:
    found = {}
    for path in sorted((root / EVAL_REL).glob("*.json")):
        blocks = _claim_blocks(_load(path), path.name)
        if blocks:
            found[path.name] = tuple(sorted(blocks))
    check(found == EXPECTED_CLAIM_BLOCKS, f"claim_flags blocks differ from the expected six: {found}")
    return sum(len(v) for v in found.values())


def verify(root: Path = ROOT, *, expected_freeze: str | None = EXPECTED_FREEZE_SHA256) -> dict[str, Any]:
    """``expected_freeze=None`` skips only the freeze anchor (tests that re-freeze a temporary copy)."""
    root = Path(root)
    freeze = verify_freeze(root, expected_freeze)
    seal = verify_seal_and_marker(root, freeze)
    devs, helds = {}, {}
    for sid in spec.SERIES:
        devs[sid], helds[sid] = verify_series(root, sid)
    report = verify_reports(root, seal, devs, helds)
    summary = verify_ledger(root, report, devs, helds)
    verify_registration(root, seal, helds)
    check(freeze["verdicts"] == {s: v["label"] for s, v in report["final"]["verdicts"].items()}
          and freeze["general"] == report["final"]["general"], "freeze verdict summary")
    check(freeze["ledger_entries_sha256"] == summary["entries_sha256"], "freeze ledger hash")
    blocks = verify_claim_flags(root)
    final = report["final"]
    return {
        "valid": True,
        "version": spec.VERSION,
        "anchored": expected_freeze is not None,
        "frozen_files": len(freeze["files"]),
        "series": {sid: {"label": v["label"], "spa_p": v["spa_p"], "spa_p_holm": v["spa_p_holm"],
                         "benchmark_mcs_p": v["benchmark_mcs_p"], "benchmark_mcs_p_holm": v["benchmark_mcs_p_holm"],
                         "selected": devs[sid]["selected"]}
                   for sid, v in final["verdicts"].items()},
        "general": final["general"],
        "n_hypotheses": summary["n_hypotheses"],
        "unrecorded_published": 0,
        "claim_flag_blocks_checked": blocks,
        "claim_flags_all_false": True,
        "market_claim_eligible": False,
        "freeze_sha256": freeze["freeze_sha256"],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=ROOT, help="tree that holds eval/dynamics_d05 (default: repo)")
    args = parser.parse_args(argv)
    try:
        result = verify(args.root)
    except (VerificationError, KeyError, FileNotFoundError, ValueError) as error:
        print(json.dumps({"valid": False, "error": f"{type(error).__name__}: {error}"}, indent=2))
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
