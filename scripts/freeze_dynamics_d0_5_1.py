"""Build and freeze ``dynamics-d0.5.1``: the two French portfolio series, published.

D0.5 ran the French 10-industry HiTec (QQQ proxy) and ME Lo 30 (IWM proxy) portfolios only in its
local-only replication, because their dataset keys were not registered. The preregistration
(docs/dynamics-d0-5-preregistration.md, "QQQ and IWM proxies are not published") allows promoting
them later "as a new, separately versioned artifact". The keys are now registered in
``src/licensing/registry.py``. This script publishes the derived results those series already
have. It re-scores nothing.

- The source is the frozen local-only result files of the 2026-12-01 run, under the user data dir.
  Their SHA-256 and the input captures' SHA-256 are recorded. The run must bind the D0.5 seal.
- The decisive labels are the ones computed in the family the series were locked into: the
  local-only scope, Holm across its six series. Other families are reported as sensitivity,
  marked not decisive and chosen after the results were seen.
- Nothing under eval/dynamics_d05 is read for writing; D0.5's labels are not recomputed.

    python scripts/freeze_dynamics_d0_5_1.py            # write eval/dynamics_d051 (refuses to overwrite)
    python scripts/freeze_dynamics_d0_5_1.py --check    # rebuild in memory and compare bytes
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from hashlib import sha256
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.dynamics_d05 import spec  # noqa: E402
from src.dynamics_d05.data import LOCAL_FRENCH, LOCAL_SOURCES, data_root  # noqa: E402
from src.dynamics_d05.metrics import holm  # noqa: E402
from src.dynamics_d05.preregistration import normalized_sha256  # noqa: E402
from src.licensing.registry import publication_license  # noqa: E402

VERSION = "dynamics-d0.5.1"
SCHEMA = "dynamics-d051/1"
EVAL_REL = "eval/dynamics_d051"
PARENT_FREEZE = "eval/dynamics_d05/freeze.json"
PARENT_REPORT = "eval/dynamics_d05/holdout-report.json"
FREEZE_NAME = "freeze.json"
SERIES = {"us_hitec": "local:fr_hitec", "us_small": "local:fr_small"}
LOCKED_FAMILY = "local-only scope of dynamics-d0.5: Holm across its six series, fixed before the run"
# Only the generator is hashed. The licence registry is not: a later key registration must not break
# this freeze (each series file carries its licence entry, which the verifier checks against the
# registry). The verifier is not: it anchors this freeze's own sha, which would be circular.
CODE = ("scripts/freeze_dynamics_d0_5_1.py",)
CLAIM_FLAGS = {"causal_identification": False, "economic_utility": False, "etf_level_claim": False,
               "predictive_validity": False}
NEAR_RULE = ("NEAR_THRESHOLD when |alpha - Holm SPA p| <= 2 Monte Carlo SEs of the Holm p. "
             "A display note about bootstrap noise only; no label is changed.")
SIG = 10


class BuildError(RuntimeError):
    pass


def r(x: float) -> float:
    return float(f"{x:.{SIG}g}")


def dumps(obj: Any) -> bytes:
    return (json.dumps(obj, indent=1, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")


def _label(spa_holm: float, mcs_holm: float) -> str:
    """The frozen D0.5 label rule (src/dynamics_d05/runner.py finalize), applied to given p-values."""
    reject, excluded = spa_holm < spec.SPA_ALPHA, mcs_holm < spec.MCS_ALPHA
    return ("BEATS_PERSISTENCE" if reject and excluded
            else "EVIDENCE_AGAINST_PERSISTENCE_UNSEPARATED" if reject else "NO_EVIDENCE_BEYOND_PERSISTENCE")


def _family(spa: dict[str, float], mcs: dict[str, float], keep: list[str]) -> dict[str, Any]:
    sa, ma = holm(spa), holm(mcs)
    return {sid: {"spa_p_holm": r(sa[sid]), "benchmark_mcs_p_holm": r(ma[sid]),
                  "label": _label(sa[sid], ma[sid])} for sid in keep}


def _near(p: float, p_holm: float, mult: int) -> dict[str, Any]:
    se = math.sqrt(p * (1.0 - p) / spec.BOOTSTRAP_REPS)
    margin = spec.SPA_ALPHA - p_holm
    return {"alpha": spec.SPA_ALPHA, "spa_p": p, "spa_p_holm": p_holm, "holm_multiplier": mult,
            "reps": spec.BOOTSTRAP_REPS, "count": round(p * spec.BOOTSTRAP_REPS),
            "count_cut": round(spec.SPA_ALPHA / mult * spec.BOOTSTRAP_REPS), "margin": r(margin),
            "mc_se_holm": r(mult * se), "near": abs(margin) <= 2.0 * mult * se, "rule": NEAR_RULE}


def build(root: Path = ROOT, results_dir: Path | None = None) -> dict[str, bytes]:
    results_dir = Path(results_dir or data_root() / "local-only-results")
    report_path = results_dir / "holdout-report.json"
    if not report_path.is_file():
        raise BuildError("local-only holdout report not found under " + str(results_dir))
    local = json.loads(report_path.read_text(encoding="utf-8"))
    parent_report = json.loads((root / PARENT_REPORT).read_text(encoding="utf-8"))
    parent_freeze = json.loads((root / PARENT_FREEZE).read_text(encoding="utf-8"))
    if local.get("scope") != "local-only" or local.get("stage") != "holdout" or local.get("local_only") is not True:
        raise BuildError("the source is not the local-only holdout report")
    if local["seal_sha256"] != parent_freeze["seal_sha256"] or local["spec_sha256"] != parent_freeze["spec_sha256"]:
        raise BuildError("the local-only run does not bind the D0.5 seal and spec")
    verdicts = local["final"]["verdicts"]
    if set(verdicts) != set(spec.LOCAL_ONLY_SERIES):
        raise BuildError("the local-only family is not the preregistered six series")
    raw_spa = {s: float(v["spa_p"]) for s, v in verdicts.items()}
    raw_mcs = {s: float(v["benchmark_mcs_p"]) for s, v in verdicts.items()}
    # The as-computed Holm values must be what the frozen rule gives in the locked family.
    locked = _family(raw_spa, raw_mcs, list(verdicts))
    for s, v in verdicts.items():
        if (abs(locked[s]["spa_p_holm"] - v["spa_p_holm"]) > 1e-9 or locked[s]["label"] != v["label"]
                or abs(locked[s]["benchmark_mcs_p_holm"] - v["benchmark_mcs_p_holm"]) > 1e-9):
            raise BuildError(s + ": stored verdict does not follow from the locked family")
    order = sorted(raw_spa, key=lambda k: raw_spa[k])

    files: dict[str, bytes] = {}
    published = {}
    for pub, lid in SERIES.items():
        meta_series = LOCAL_FRENCH[lid]
        source = LOCAL_SOURCES[meta_series.source]
        lic = publication_license(source.dataset_key)
        if lic["status"] != "ACTIVE" or "publish_derived" not in lic["permitted_uses"]:
            raise BuildError(source.dataset_key + " is not licensed for derived publication")
        capture = data_root() / "local-only" / "french" / source.name
        meta = json.loads(capture.with_name(capture.name + ".meta.json").read_text(encoding="utf-8"))
        if sha256(capture.read_bytes()).hexdigest() != meta["sha256"]:
            raise BuildError(lid + ": input capture bytes changed since the run")
        stem = lid.replace(":", "_")
        dev_path, hold_path = results_dir / f"development-{stem}.json", results_dir / f"holdout-{stem}.json"
        dev = json.loads(dev_path.read_text(encoding="utf-8"))
        hold = json.loads(hold_path.read_text(encoding="utf-8"))
        if hold["series_id"] != lid or dev["selected"] != hold["finalists"]:
            raise BuildError(lid + ": development selection and holdout finalists differ")
        roles: dict[str, list[str]] = {}
        for fam, cid in sorted(hold["finalists"].items()):
            roles.setdefault(cid, []).append("finalist:" + fam)
        roles.setdefault(hold["benchmark"], []).append("benchmark")
        rows = []
        for cid, row in hold["results"].items():
            fam = row["family"]
            stab = dev["results"][cid]["fold_stability"]
            cal_key = "benchmark" if cid == hold["benchmark"] and fam not in hold["finalists"] else "finalist:" + fam
            rows.append({"config": cid, "family": fam, "roles": roles[cid], "n": row["n"],
                         "qlike": r(row["qlike"]), "dev_qlike": r(dev["results"][cid]["qlike"]),
                         "rmse_vol": r(row["rmse_vol"]), "coverage": r(row["coverage"]["empirical"]),
                         "coverage_ci": [r(x) for x in row["coverage"]["ci"]],
                         "calibration": hold["labels"]["calibration"][cal_key],
                         "stability": hold["labels"]["stability"].get(fam, "NOT_AVAILABLE"),
                         "beats_benchmark_folds": stab["beats_benchmark_folds"], "folds": stab["folds"],
                         "mcs_p": r(hold["mcs"]["pvalues"][cid]), "in_mcs": cid in hold["mcs"]["included"]})
        rows.sort(key=lambda x: (x["qlike"], x["config"]))
        sens = {}
        for block in spec.SENSITIVITY_BLOCKS:
            mcs = hold["mcs"] if block == spec.BOOTSTRAP_BLOCK else hold["sensitivity"][f"mcs@{block}"]
            spa = hold["spa"] if block == spec.BOOTSTRAP_BLOCK else hold["sensitivity"][f"spa@{block}"]
            sens[str(block)] = {"decisive": block == spec.BOOTSTRAP_BLOCK, "spa_p": spa["pvalues"]["consistent"],
                                "benchmark_mcs_p": mcs["pvalues"][hold["benchmark"]],
                                "mcs_excluded": sorted(mcs["excluded"])}
        v = verdicts[lid]
        mult = len(order) - order.index(lid)
        body = {
            "schema": SCHEMA, "version": VERSION, "series_id": pub, "replaces_local_id": lid,
            "description": meta_series.label, "proxy_for": meta_series.proxy_for,
            "not": "a labelled research proxy; never the ETF or the index",
            "licence": {k: lic[k] for k in ("dataset_key", "status", "permitted_uses", "attribution",
                                            "terms_url", "basis", "registry")},
            "input": {"source_url": meta["source_url"], "capture_sha256": meta["sha256"],
                      "captured_at": meta["captured_at"], "bytes": meta["bytes"],
                      "raw_bytes": "NOT_COMMITTED: user data dir only"},
            "source_results": {"development_sha256": sha256(dev_path.read_bytes()).hexdigest(),
                               "holdout_sha256": sha256(hold_path.read_bytes()).hexdigest(),
                               "cleared": "after_published_holdout"},
            "benchmark": hold["benchmark"], "finalists": hold["finalists"], "rows": rows,
            "sensitivity": sens,
            "labels": {k: hold["labels"][k] for k in ("theory_vs_har", "stability_note")},
            "verdict": {"label": v["label"], "spa_p": v["spa_p"], "spa_p_holm": v["spa_p_holm"],
                        "benchmark_mcs_p": v["benchmark_mcs_p"], "benchmark_mcs_p_holm": v["benchmark_mcs_p_holm"],
                        "spa_holm_multiplier": mult, "family": LOCKED_FAMILY, "decisive": True},
            "near_threshold": _near(v["spa_p"], v["spa_p_holm"], mult),
            "claim_flags": dict(CLAIM_FLAGS),
        }
        files[f"{EVAL_REL}/series-{pub}.json"] = dumps(body)
        published[pub] = body

    # Sensitivity families: chosen after the results were seen, so never decisive.
    fr_spa = {p: published[p]["verdict"]["spa_p"] for p in SERIES}
    fr_mcs = {p: published[p]["verdict"]["benchmark_mcs_p"] for p in SERIES}
    d05 = parent_report["final"]["verdicts"]
    four_spa = fr_spa | {s: d05[s]["spa_p"] for s in d05}
    four_mcs = fr_mcs | {s: d05[s]["benchmark_mcs_p"] for s in d05}
    four = _family(four_spa, four_mcs, list(four_spa))
    report = {
        "schema": SCHEMA, "version": VERSION,
        "parent": {"version": parent_freeze["version"], "freeze_sha256": normalized_sha256(root / PARENT_FREEZE),
                   "verdicts": parent_freeze["verdicts"], "untouched": True},
        "status": {"label": "EXPLORATORY", "why": [
            "Post-hoc publication: these holdout results were computed on 2026-12-01 in the D0.5 local-only "
            "replication, before the dataset keys were registered on 2026-12-07. Nothing was re-scored.",
            "D0.5 deviation 2 applies: BLAS was not limited to one thread, so the GARCH finalist is not "
            "bit-reproducible.",
        ]},
        "decisive_family": LOCKED_FAMILY,
        "verdicts": {p: {"label": published[p]["verdict"]["label"],
                         "spa_p_holm": published[p]["verdict"]["spa_p_holm"],
                         "near_threshold": published[p]["near_threshold"]["near"]} for p in SERIES},
        "general": ("GENERAL_BEATS_PERSISTENCE" if all(published[p]["verdict"]["label"] == "BEATS_PERSISTENCE"
                                                       for p in SERIES)
                    else "SERIES_SPECIFIC" if any(published[p]["verdict"]["label"] == "BEATS_PERSISTENCE"
                                                  for p in SERIES) else "NONE"),
        "sensitivity_families": {
            "french_pair": {"members": sorted(SERIES), "decisive": False, "chosen_after_results": True,
                            "series": _family(fr_spa, fr_mcs, list(SERIES))},
            "licensed_four": {"members": sorted(four_spa), "decisive": False, "chosen_after_results": True,
                              "series": {p: four[p] for p in SERIES},
                              "note": ("Widening the family also moves D0.5's p-values (us_market Holm SPA p "
                                       f"{four['us_market']['spa_p_holm']} here). D0.5's labels are decided in "
                                       "D0.5's own preregistered family and are not recomputed.")},
        },
        "forking_paths": ("A narrower family chosen now would change at least one French label; that is why "
                          "the family fixed before the run decides."),
        "ledger": {"tests_counted_in": "dynamics-d0.5 ledger, local-only scope (277 of 370)",
                   "new_labels": 2 * len(SERIES), "new_labels_rule": "each sensitivity-family label counts"},
        "claim_flags": dict(CLAIM_FLAGS),
        "raw_data": "none published; derived test statistics only",
    }
    files[f"{EVAL_REL}/report.json"] = dumps(report)
    return files


def freeze_body(root: Path, files: dict[str, bytes]) -> bytes:
    hashed = {name: normalized_sha256(root / name) for name in sorted(set(files) | set(CODE))}
    report = json.loads(files[f"{EVAL_REL}/report.json"])
    body = {"schema": SCHEMA + "-freeze", "version": VERSION, "parent_freeze_sha256": report["parent"]["freeze_sha256"],
            "files": hashed, "hash_rule": "sha256 of the file bytes after CRLF -> LF normalization",
            "verdicts": {p: v["label"] for p, v in report["verdicts"].items()},
            "claim_flags": dict(CLAIM_FLAGS)}
    return dumps(body)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="rebuild in memory and compare with the committed files")
    args = ap.parse_args()
    files = build()
    if args.check:
        bad = [n for n, b in files.items() if (ROOT / n).read_bytes().replace(b"\r\n", b"\n") != b]
        if bad:
            print("differs: " + ", ".join(bad))
            return 1
        print(f"{VERSION}: {len(files)} files rebuild byte-identically")
        return 0
    if (ROOT / EVAL_REL / FREEZE_NAME).exists():
        raise SystemExit("refusing to overwrite an existing freeze; dynamics-d0.5.1 is frozen")
    for name, data in files.items():
        (ROOT / name).parent.mkdir(parents=True, exist_ok=True)
        (ROOT / name).write_bytes(data)
    (ROOT / EVAL_REL / FREEZE_NAME).write_bytes(freeze_body(ROOT, files))
    print(f"wrote {VERSION}: {', '.join(sorted(files))} and {FREEZE_NAME}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
