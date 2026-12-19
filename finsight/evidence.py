"""Record, or check, the hashes of the published results, the pages' numbers, the recorded inputs and the code.

    python -m finsight.evidence --write     # after a new result is frozen
    python -m finsight.evidence             # check

Line endings are normalised, so a Windows checkout gives the same hashes. Someone who changes a file and
its hash together is caught only by the Git history.
"""

from __future__ import annotations

import json
import sys
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RECORD = Path(__file__).with_name("evidence.json")
GLOBS = (
    "eval/dynamics_d05/**/*", "eval/dynamics_d051/**/*", "eval/dynamics_d1/**/*", "eval/router/**/*",
    "eval/outcome_ledger/**/*", "eval/world_forks/**/*", "eval/risk_depth/**/*",
    "data/exports/forge_v0_2_5_real_baseline/**/*", "data/exports/forge_v0_2_5_1_behavioral_hardening/**/*",
    "frontend-v2/src/**/data/*.json", "frontend-v2/src/**/*pin.generated.ts",  # the numbers the pages show
    "eval/tasks/**/*", "eval/certification/**/*", "docs/dynamics-d*-preregistration.md",
    "src/dynamics_d05/*.py", "src/dynamics_d1/*.py", "src/router/*.py", "src/risk_depth/*.py",
    "src/verifier_network/*.py", "src/outcome_ledger/*.py", "src/world_forks/*.py", "scripts/run_*.py",
)


def current(root: Path = ROOT) -> dict[str, str]:
    files = sorted({p for g in GLOBS for p in root.glob(g) if p.is_file() and "__pycache__" not in p.parts})
    return {p.relative_to(root).as_posix(): sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest() for p in files}


def differences(recorded: dict[str, str], found: dict[str, str]) -> list[str]:
    return [f"{name}: {'missing' if name not in found else 'not recorded' if name not in recorded else 'changed'}"
            for name in sorted(recorded.keys() | found.keys()) if recorded.get(name) != found.get(name)]


def main(argv: list[str]) -> int:
    found = current()
    if argv == ["--write"]:
        RECORD.write_text(json.dumps(found, indent=1) + "\n", encoding="utf-8", newline="\n")
    elif argv:
        print(__doc__)
        return 2
    wrong = differences(json.loads(RECORD.read_text(encoding="utf-8")), found)
    print("\n".join(wrong) or f"{len(found)} evidence files match their recorded hashes")
    return 1 if wrong else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
