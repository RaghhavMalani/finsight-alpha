"""Write or check eval/dynamics_d05/preregistration-seal.json.

The seal binds the preregistration doc, the frozen spec, the input manifest and the
src/dynamics_d05 code by hash. Its preregistration_sha256 is the hash the holdout needs.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.dynamics_d05 import preregistration as prereg  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    if args.write:
        if prereg.HOLDOUT_MARKER.exists():
            raise SystemExit("holdout already opened; the seal is final")
        seal = prereg.build_seal()
        prereg.SEAL_PATH.write_text(json.dumps(seal, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    seal = prereg.load_seal()
    prereg.verify_seal(seal)
    print("seal ok", seal["seal_sha256"])
    print("preregistration_sha256", seal["preregistration_sha256"])
    print("spec_sha256", seal["spec_sha256"])
    print("input_manifest_sha256", seal["input_manifest_sha256"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
