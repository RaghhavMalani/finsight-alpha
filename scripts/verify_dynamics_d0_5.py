"""Verify the frozen Dynamics D0.5 evidence without network access or the input data.

Checks, from the committed files only:
  - freeze.json: every listed file's LF-normalized SHA-256, the file set, and freeze_sha256;
  - the preregistration seal still matches (hashes; library versions are not checked here);
  - the holdout marker binds the seal; the reports bind the seal and the spec;
  - each family's development selection = argmin pooled dev QLIKE (ties: CPU seconds, then id);
  - the secondary labels, the Holm adjustment across the published series, each series label and
    the GENERAL / SERIES_SPECIFIC rule, recomputed with src.dynamics_d05.runner;
  - the ledger: 370 entries, nothing unrecorded in the published scope, entries_sha256, and every
    recorded label equal to the recomputed one;
  - the prospective registration binds the seal and the holdout finalists;
  - every claim flag is false everywhere.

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
                                     HypothesisLedger)
from src.dynamics_d05.preregistration import (DOC_PATH, SEAL_SCHEMA, normalized_sha256,  # noqa: E402
                                              verify_seal)
from src.dynamics_d05.runner import CLAIM_FLAGS, _jsonable, finalize, secondary_labels  # noqa: E402
from src.truth.contracts import canonical_hash  # noqa: E402

EVAL_REL = "eval/dynamics_d05"
FREEZE_SCHEMA = "dynamics-d05-freeze/1"
REGISTRATION_SCHEMA = "dynamics-d05-prospective-registration/1"
DOC_REL = "docs/dynamics-d0-5-preregistration.md"
N_HYPOTHESES = 370


class VerificationError(AssertionError):
    pass


def check(condition: bool, message: str) -> None:
    if not condition:
        raise VerificationError(message)


def _load(path: Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _walk_claim_flags(value: Any, where: str) -> int:
    """Every claim flag anywhere must be False; returns how many claim_flags blocks were seen."""
    seen = 0
    if isinstance(value, dict):
        for key, item in value.items():
            if key in CLAIM_FLAGS:
                check(item is False, f"claim flag {key} is not false in {where}")
            if key == "claim_flags":
                check(item == CLAIM_FLAGS, f"claim_flags block altered in {where}")
                seen += 1
            seen += _walk_claim_flags(item, where)
    elif isinstance(value, list):
        for item in value:
            seen += _walk_claim_flags(item, where)
    return seen


def verify_freeze(root: Path) -> dict[str, Any]:
    eval_dir = root / EVAL_REL
    freeze = _load(eval_dir / "freeze.json")
    check(freeze.get("schema") == FREEZE_SCHEMA and freeze.get("version") == spec.VERSION, "freeze schema/version")
    body = {k: v for k, v in freeze.items() if k != "freeze_sha256"}
    check(canonical_hash(body) == freeze.get("freeze_sha256"), "freeze_sha256 does not recompute")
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
    # Hashes of the doc, spec, manifest and code as they are in this checkout; library versions
    # are only checked where a real run computes (CI does not pin numpy/scipy/pandas).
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
    ids = set(hold["finalists"].values()) | {bench}
    check(set(hold["results"]) == ids, sid + ": holdout result set")
    for cid, row in hold["results"].items():
        check(row["status"] == "OK" and row["n"] == spec.HOLDOUT_ORIGINS, sid + ": holdout row " + cid)
        check(row["coverage"]["calibrated"] == (row["coverage"]["ci"][0] <= spec.NOMINAL_COVERAGE
                                               <= row["coverage"]["ci"][1]), sid + ": coverage label " + cid)
    for name, mcs in [("mcs", hold["mcs"])] + [(k, v) for k, v in hold["sensitivity"].items() if k.startswith("mcs")]:
        inside = sorted(m for m, p in mcs["pvalues"].items() if p >= mcs["alpha"])
        check(inside == sorted(mcs["included"]), f"{sid}: {name} membership does not match its p-values")
    for name, spa in [("spa", hold["spa"])] + [(k, v) for k, v in hold["sensitivity"].items() if k.startswith("spa")]:
        check(spa["reject_benchmark_not_inferior"] == (spa["pvalues"]["consistent"] < spec.SPA_ALPHA),
              f"{sid}: {name} decision does not match its p-value")
    check(hold["mcs"]["block"] == spec.BOOTSTRAP_BLOCK and hold["spa"]["block"] == spec.BOOTSTRAP_BLOCK,
          sid + ": decisive block")
    check(sorted(hold["sensitivity"]) == sorted(SENSITIVITY_ITEMS), sid + ": sensitivity set")
    labels = secondary_labels(dev, hold["finalists"], hold["results"], hold["mcs"])
    check(_jsonable(labels) == hold["labels"], sid + ": secondary labels do not recompute")
    return dev, hold


def verify_reports(root: Path, seal: dict[str, Any], held: dict[str, Any]) -> dict[str, Any]:
    report = _load(root / EVAL_REL / "holdout-report.json")
    dev_report = _load(root / EVAL_REL / "development-report.json")
    for r in (report, dev_report):
        check(r["version"] == spec.VERSION and r["scope"] == "published" and r["local_only"] is False, "report scope")
        check(r["seal_sha256"] == seal["seal_sha256"] and r["spec_sha256"] == seal["spec_sha256"],
              "report does not bind the seal")
    check(report["stage"] == "holdout" and report["ledger_unrecorded"] == [], "published scope has unrecorded items")
    final = finalize(held, HypothesisLedger.preregistered(), "published")
    check(_jsonable(final) == report["final"], "Holm-adjusted verdicts or the general rule do not recompute")
    return report


def verify_ledger(root: Path, report: dict[str, Any], devs: dict[str, Any], helds: dict[str, Any]) -> dict[str, Any]:
    ledger = HypothesisLedger.load(root / EVAL_REL / "ledger-published.json")
    check(ledger.n_hypotheses == N_HYPOTHESES, "ledger size")
    check(ledger.unrecorded("published") == [], "ledger has unrecorded published items")
    summary = ledger.summary()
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


def verify(root: Path = ROOT) -> dict[str, Any]:
    root = Path(root)
    freeze = verify_freeze(root)
    seal = verify_seal_and_marker(root, freeze)
    devs, helds = {}, {}
    for sid in spec.SERIES:
        devs[sid], helds[sid] = verify_series(root, sid)
    report = verify_reports(root, seal, helds)
    summary = verify_ledger(root, report, devs, helds)
    verify_registration(root, seal, helds)
    check(freeze["verdicts"] == {s: v["label"] for s, v in report["final"]["verdicts"].items()}
          and freeze["general"] == report["final"]["general"], "freeze verdict summary")
    check(freeze["ledger_entries_sha256"] == summary["entries_sha256"], "freeze ledger hash")
    blocks = 0
    for path in sorted((root / EVAL_REL).glob("*.json")):
        blocks += _walk_claim_flags(_load(path), path.name)
    check(blocks > 0, "no claim_flags blocks found")
    final = report["final"]
    return {
        "valid": True,
        "version": spec.VERSION,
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
