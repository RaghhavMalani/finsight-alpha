"""Freeze Dynamics D0.5 (stage 2) as ``dynamics-d0.5``: one manifest over the published evidence.

Writes eval/dynamics_d05/freeze.json and refuses to overwrite it. Every file is hashed after
CRLF -> LF normalization (``normalized_sha256``), so a Windows checkout (core.autocrlf=true) and
the Linux CI checkout agree. Run it last: the results doc and the prospective registration are
hashed too.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.dynamics_d05.preregistration import normalized_sha256  # noqa: E402
from src.truth.contracts import canonical_hash  # noqa: E402

SCHEMA = "dynamics-d05-freeze/1"
VERSION = "dynamics-d0.5"
EVAL_REL = "eval/dynamics_d05"
FREEZE_NAME = "freeze.json"
CODE_REL = "src/dynamics_d05"
SCRIPTS = ("scripts/run_dynamics_d05.py", "scripts/seal_dynamics_d05_inputs.py",
           "scripts/seal_dynamics_d05_preregistration.py", "scripts/register_dynamics_d05_prospective.py")
DOCS = ("docs/dynamics-d0-5-preregistration.md", "docs/dynamics-d0-5-results.md")
PROSPECTIVE = EVAL_REL + "/prospective-registration.json"
CLAIM_FLAGS = {"etf_level_claim": False, "predictive_validity": False, "economic_utility": False,
               "causal_identification": False}


def _files_under(root: Path, rel: str, *, skip: tuple[str, ...] = ()) -> list[str]:
    base = root / rel
    out = []
    for path in sorted(base.rglob("*")):
        if not path.is_file() or "__pycache__" in path.parts or path.suffix == ".pyc":
            continue
        name = path.relative_to(root).as_posix()
        if name not in skip:
            out.append(name)
    return out


def frozen_paths(root: Path = ROOT) -> list[str]:
    """Every path the freeze binds, relative to ``root``."""
    root = Path(root)
    paths = (_files_under(root, EVAL_REL, skip=(EVAL_REL + "/" + FREEZE_NAME,))
             + _files_under(root, CODE_REL) + list(SCRIPTS) + list(DOCS))
    seal_scripts = sorted(p.relative_to(root).as_posix() for p in (root / "scripts").glob("seal_dynamics_d05_*.py"))
    return sorted(set(paths) | set(seal_scripts))


def build_freeze(root: Path = ROOT) -> dict[str, Any]:
    root = Path(root)
    eval_dir = root / EVAL_REL
    seal = json.loads((eval_dir / "preregistration-seal.json").read_text(encoding="utf-8"))
    report = json.loads((eval_dir / "holdout-report.json").read_text(encoding="utf-8"))
    paths = frozen_paths(root)
    for required in (PROSPECTIVE, *DOCS, *SCRIPTS):
        if required not in paths or not (root / required).is_file():
            raise SystemExit("missing frozen file: " + required)
    body = {
        "schema": SCHEMA,
        "version": VERSION,
        "preregistration_sha256": seal["preregistration_sha256"],
        "seal_sha256": seal["seal_sha256"],
        "spec_sha256": seal["spec_sha256"],
        "input_manifest_sha256": seal["input_manifest_sha256"],
        "files": {name: normalized_sha256(root / name) for name in paths},
        "hash_rule": "sha256 of the file bytes after CRLF -> LF normalization",
        "verdicts": {sid: v["label"] for sid, v in report["final"]["verdicts"].items()},
        "general": report["final"]["general"],
        "ledger_entries_sha256": report["ledger"]["entries_sha256"],
        "n_hypotheses": report["ledger"]["n_hypotheses"],
        "prospective_registration": PROSPECTIVE,
        "claim_flags": dict(CLAIM_FLAGS),
    }
    return body | {"freeze_sha256": canonical_hash(body)}


def write_freeze(root: Path = ROOT) -> dict[str, Any]:
    target = Path(root) / EVAL_REL / FREEZE_NAME
    if target.exists():
        raise SystemExit("Refusing to overwrite " + target.as_posix())
    record = build_freeze(root)
    with open(target, "xb") as handle:  # exclusive create
        handle.write((json.dumps(record, indent=2, sort_keys=True, allow_nan=False) + "\n").encode("utf-8"))
    return record


def main() -> int:
    record = write_freeze(ROOT)
    print(json.dumps({"written": EVAL_REL + "/" + FREEZE_NAME, "files": len(record["files"]),
                      "freeze_sha256": record["freeze_sha256"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
