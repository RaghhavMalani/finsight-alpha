"""Verify the frozen ``dynamics-d0.5.1`` artifact from the committed files alone (no local data).

Checks: freeze.json against its anchored sha; every frozen file against freeze.json; the parent D0.5 freeze is byte-identical to the
one D0.5.1 names; each licence key resolves ACTIVE with publish_derived; each decisive label
follows the frozen D0.5 rule from its Holm p-values; each Holm p equals its own step-down product;
the near-threshold note and both sensitivity families recompute; nothing is decisive that was
chosen after the results; every claim flag is false; no raw prices or returns are published.
Exit 1 with the list of problems on any failure.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.dynamics_d05 import spec  # noqa: E402
from src.dynamics_d05.metrics import holm  # noqa: E402
from src.dynamics_d05.preregistration import normalized_sha256  # noqa: E402
from src.licensing.registry import publication_license  # noqa: E402

# Anchors freeze.json itself, so a series edit plus a re-hashed freeze.json is still caught.
EXPECTED_FREEZE_SHA256 = "f9c9f84aa4d67971ead3667fc6e9db126a52430e15b8691b6291dbee64e10cf8"

EVAL_REL = "eval/dynamics_d051"
PARENT_FREEZE = "eval/dynamics_d05/freeze.json"
PARENT_REPORT = "eval/dynamics_d05/holdout-report.json"
SERIES = ("us_hitec", "us_small")
RAW_KEYS = {"returns", "log_returns", "prices", "close", "adj_close", "values"}


def _label(spa_holm: float, mcs_holm: float) -> str:
    reject, excluded = spa_holm < spec.SPA_ALPHA, mcs_holm < spec.MCS_ALPHA
    return ("BEATS_PERSISTENCE" if reject and excluded
            else "EVIDENCE_AGAINST_PERSISTENCE_UNSEPARATED" if reject else "NO_EVIDENCE_BEYOND_PERSISTENCE")


def _keys(obj: Any) -> set[str]:
    if isinstance(obj, dict):
        return set(obj) | set().union(*(_keys(v) for v in obj.values()))
    if isinstance(obj, list):
        return set().union(*(_keys(v) for v in obj)) if obj else set()
    return set()


def problems(root: Path = ROOT, *, expected_freeze: str | None = EXPECTED_FREEZE_SHA256) -> list[str]:
    root = Path(root)
    out: list[str] = []
    want = lambda ok, msg: ok or out.append(msg)  # noqa: E731
    base = root / EVAL_REL
    freeze = json.loads((base / "freeze.json").read_text(encoding="utf-8"))
    if expected_freeze is not None:
        want(normalized_sha256(base / "freeze.json") == expected_freeze,
             "freeze.json is not the anchored freeze (EXPECTED_FREEZE_SHA256)")
    for name, digest in freeze["files"].items():
        path = root / name
        want(path.is_file() and normalized_sha256(path) == digest, f"frozen file changed or missing: {name}")
    report = json.loads((base / "report.json").read_text(encoding="utf-8"))
    want(freeze["parent_freeze_sha256"] == normalized_sha256(root / PARENT_FREEZE), "D0.5 freeze changed")
    want(report["parent"]["freeze_sha256"] == freeze["parent_freeze_sha256"], "report names another parent")
    parent = json.loads((root / PARENT_FREEZE).read_text(encoding="utf-8"))
    want(report["parent"]["verdicts"] == parent["verdicts"], "D0.5 verdicts restated differently")
    want(report["status"]["label"] == "EXPLORATORY", "D0.5.1 must be labelled EXPLORATORY")
    want(all(v is False for v in report["claim_flags"].values()), "a report claim flag is true")
    want(not (_keys(report) & RAW_KEYS), "raw series keys in the report")

    pub: dict[str, dict[str, Any]] = {}
    for sid in SERIES:
        s = json.loads((base / f"series-{sid}.json").read_text(encoding="utf-8"))
        pub[sid] = s
        lic = publication_license(s["licence"]["dataset_key"])
        want(lic["status"] == "ACTIVE" and "publish_derived" in lic["permitted_uses"], f"{sid}: licence not active")
        want(s["licence"]["status"] == lic["status"], f"{sid}: recorded licence status differs")
        want(all(s["licence"].get(k) == lic.get(k) for k in ("attribution", "terms_url", "basis")),
             f"{sid}: recorded licence entry differs from the registry")
        want(not (_keys(s) & RAW_KEYS), f"{sid}: raw series keys published")
        want(all(v is False for v in s["claim_flags"].values()), f"{sid}: a claim flag is true")
        want("yahoo" not in json.dumps(s).lower() and "yfinance" not in json.dumps(s).lower(), f"{sid}: yfinance")
        v = s["verdict"]
        want(v["decisive"] is True and v["family"].startswith("local-only scope"), f"{sid}: decisive family")
        mult = v["spa_holm_multiplier"]
        want(1 <= mult <= len(spec.LOCAL_ONLY_SERIES), f"{sid}: Holm multiplier out of range")
        # Equality, not >=: the near-threshold SE is mult x SE(own p), valid only if this series sets its Holm p.
        want(abs(v["spa_p_holm"] - round(min(1.0, mult * v["spa_p"]), 4)) < 1e-9,
             f"{sid}: Holm p is not its own step-down product")
        want(v["label"] == _label(v["spa_p_holm"], v["benchmark_mcs_p_holm"]), f"{sid}: label does not follow")
        want(report["verdicts"][sid]["label"] == v["label"] == freeze["verdicts"][sid], f"{sid}: verdict restated")
        nt = s["near_threshold"]
        se = math.sqrt(v["spa_p"] * (1 - v["spa_p"]) / spec.BOOTSTRAP_REPS)
        margin = spec.SPA_ALPHA - v["spa_p_holm"]
        want(abs(nt["margin"] - margin) < 1e-9 and abs(nt["mc_se_holm"] - mult * se) < 1e-9, f"{sid}: NT numbers")
        want(nt["near"] == (abs(margin) <= 2 * mult * se), f"{sid}: near-threshold flag")
        want(report["verdicts"][sid]["near_threshold"] == nt["near"], f"{sid}: report near flag")
        qs = [row["qlike"] for row in s["rows"]]
        want(qs == sorted(qs), f"{sid}: rows not sorted by QLIKE")

    d05 = json.loads((root / PARENT_REPORT).read_text(encoding="utf-8"))["final"]["verdicts"]
    fams = report["sensitivity_families"]
    spa = {sid: pub[sid]["verdict"]["spa_p"] for sid in SERIES}
    mcs = {sid: pub[sid]["verdict"]["benchmark_mcs_p"] for sid in SERIES}
    for name, (sp, mp) in {"french_pair": (spa, mcs),
                           "licensed_four": (spa | {k: d05[k]["spa_p"] for k in d05},
                                             mcs | {k: d05[k]["benchmark_mcs_p"] for k in d05})}.items():
        fam = fams[name]
        want(fam["decisive"] is False and fam["chosen_after_results"] is True, f"{name}: marked decisive")
        want(sorted(sp) == fam["members"], f"{name}: members")
        sa, ma = holm(sp), holm(mp)
        for sid in SERIES:
            got = fam["series"][sid]
            want(abs(got["spa_p_holm"] - sa[sid]) < 1e-9 and abs(got["benchmark_mcs_p_holm"] - ma[sid]) < 1e-9,
                 f"{name}/{sid}: Holm values")
            want(got["label"] == _label(sa[sid], ma[sid]), f"{name}/{sid}: label")
    return out


def main() -> int:
    bad = problems()
    if bad:
        print("dynamics-d0.5.1 verification FAILED:\n  " + "\n  ".join(bad))
        return 1
    print("dynamics-d0.5.1: frozen files, parent D0.5 freeze, licences, labels, Holm, near-threshold and "
          "sensitivity families verified")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
