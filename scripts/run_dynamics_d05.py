"""Dynamics D0.5 runner.

  python scripts/run_dynamics_d05.py --dry-run [--full] [--out DIR]                 # SYNTHETIC only
  python scripts/run_dynamics_d05.py --stage development --prereg-sha256 H          # stage 2, after merge
  python scripts/run_dynamics_d05.py --stage open-holdout --open-holdout --prereg-sha256 H
      -> writes eval/dynamics_d05/holdout-opened.json; commit and push it before the next step
  python scripts/run_dynamics_d05.py --stage holdout --prereg-sha256 H              # refuses until pushed
  add --local-only (development / holdout) for the replication set, after the published holdout report

Real-data stages refuse to run until eval/dynamics_d05/preregistration-seal.json is on origin/main
(checked after a fresh git fetch). Published outputs always go to eval/dynamics_d05; --out only
moves LOCAL-ONLY results (outside the repo) and never moves the holdout marker.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.dynamics_d05 import runner  # noqa: E402
from src.dynamics_d05.data import data_root  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--full", action="store_true", help="dry run with the full preregistered plan")
    parser.add_argument("--stage", choices=("development", "open-holdout", "holdout"))
    parser.add_argument("--local-only", action="store_true")
    parser.add_argument("--open-holdout", action="store_true")
    parser.add_argument("--prereg-sha256")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.dry_run:
        out = args.out or data_root() / "dry-run"
        report = runner.dry_run(out, n=6726 if args.full else 3200, small=not args.full,
                                reps=runner.spec.BOOTSTRAP_REPS if args.full else 500)
        print(json.dumps({"SYNTHETIC": True, "out": str(out), "selected": report["development"]["selected"],
                          "verdict": report["final"]["verdicts"]["synthetic"]["label"],
                          "n_hypotheses": report["ledger"]["n_hypotheses"],
                          "unrecorded": len(report["ledger_unrecorded"])}, indent=2))
        return 0
    if not args.stage:
        parser.error("choose --dry-run or --stage")
    report = runner.run_real(args.stage, local_only=args.local_only, open_holdout=args.open_holdout,
                             prereg_sha256=args.prereg_sha256, out_dir=args.out)
    print(json.dumps({k: report[k] for k in report if k in ("stage", "marker", "series", "ledger")}, indent=2,
                     default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
