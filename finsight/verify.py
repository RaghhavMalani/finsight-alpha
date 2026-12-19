"""Check the published results against the files in this repository.

    python -m finsight verify            # about half a minute, offline
    python -m finsight verify --json verify.json

Every check runs the script that CI runs, on the committed files. Nothing is downloaded, no model is
called and nothing is written. It shows that the published numbers follow from the files. It does not refit
the models: the prices and the losses per forecast are not published. It does not
show that a strategy makes money: every claim flag in the repository is false.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from . import evidence

ROOT = Path(__file__).resolve().parents[1]

# (script and arguments, what a pass means)
CHECKS: tuple[tuple[str, str], ...] = (
    ("verify_dynamics_d0_5.py", "Volatility tournament: selections, the Holm correction and verdicts, worked out again"),
    ("verify_dynamics_d0_5_1.py", "The two added US series: labels, correction, licences and the families not chosen"),
    ("export_dynamics_d05_view.py --check-frozen", "The tournament page shows the frozen scores, and is labelled exploratory with every claim false"),
    ("export_dynamics_d1_view.py --check", "The D1 to D4 page shows its frozen numbers"),
    ("export_router_view.py --check", "The router page shows the corrected report"),
    ("export_outcome_ledger_view.py --check", "The outcome ledger page shows the recorded predictions"),
    ("build_outcome_ledger_seed.py --check", "The 16 open predictions rebuild byte for byte, with their hash chain"),
    ("build_world_fork_demo.py --check", "The synthetic what-if worlds rebuild byte for byte"),
    ("export_world_fork_view.py --check", "The what-if page shows those worlds"),
    ("build_world_fork_breaking.py --check", "The breaking-point map rebuilds byte for byte"),
    ("export_risk_depth_view.py --check", "The tail-risk page shows the frozen numbers"),
    ("verify_forge_baseline_bytes.py", "The first recorded agent runs match their own manifest"),
)


def _script(line: str) -> dict[str, Any]:
    name, *args = line.split()
    started = time.perf_counter()
    env = {**os.environ, "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1", "PYTHONIOENCODING": "utf-8"}
    try:
        run = subprocess.run([sys.executable, str(ROOT / "scripts" / name), *args], cwd=ROOT, env=env, capture_output=True,
                             text=True, encoding="utf-8", errors="replace", timeout=300)
        code, said = run.returncode, (run.stderr if run.returncode else run.stdout).strip()
    except subprocess.TimeoutExpired:
        code, said = None, "no answer within 300 seconds"
    return {"check": line, "passed": code == 0, "seconds": round(time.perf_counter() - started, 1), "said": said[-2000:]}


def _grader() -> dict[str, Any]:
    """The grader must refuse the best of 40 strategies without skill, and accept a real edge among them."""
    import numpy as np

    from .grade import grade, read_trials

    started = time.perf_counter()
    table = read_trials(ROOT / "examples" / "synthetic_trials.csv")
    luck = grade(table)["verdict"]
    table["edge"] = np.random.default_rng(3).normal(0.003, 0.01, len(table))
    edge = grade(table, pick="edge")["verdict"]
    return {"check": "grade examples/synthetic_trials.csv", "passed": luck == "REJECTED" and edge.startswith("VERIFIED"),
            "seconds": round(time.perf_counter() - started, 1), "said": f"luck: {luck}; planted edge: {edge}"}


def _evidence() -> dict[str, Any]:
    started = time.perf_counter()
    wrong = evidence.differences(json.loads(evidence.RECORD.read_text(encoding="utf-8")), evidence.current())
    return {"check": "finsight/evidence.json", "passed": not wrong, "seconds": round(time.perf_counter() - started, 1),
            "said": "; ".join(wrong[:5]) + (f"; and {len(wrong) - 5} more" if len(wrong) > 5 else "")}


def verify(workers: int = 4) -> list[dict[str, Any]]:
    with ThreadPoolExecutor(workers) as pool:
        done = list(pool.map(_script, (line for line, _ in CHECKS)))
    out = [{"shows": shows, **row} for (_, shows), row in zip(CHECKS, done)]
    return [{"shows": "The results, the numbers on the pages, the recorded inputs and the code have their recorded hashes", **_evidence()}, *out,
            {"shows": "The grader refuses the luckiest of 40 strategies without skill, and passes a planted edge", **_grader()}]


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="python -m finsight verify", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--json", metavar="FILE", help="also write the results here")
    a = p.parse_args(argv)
    if not (ROOT / "scripts").is_dir():
        print('verify needs a checkout of the repository: clone it and install with pip install -e ".[research]"')
        return 2
    started = time.perf_counter()
    rows = verify()
    for r in rows:
        print(f"  {'ok  ' if r['passed'] else 'FAIL'}  {r['seconds']:5.1f}s  {r['shows']}")
        if not r["passed"]:
            print(f"                {r['check']}: {(r['said'].splitlines() or ['no output'])[-1]}")
            if "PackageNotFoundError" in r["said"] or "ModuleNotFoundError" in r["said"]:
                print('                A package is missing: pip install -e ".[research]" -c constraints.txt')
    failed = sum(not r["passed"] for r in rows)
    print(f"\n{len(rows) - failed} of {len(rows)} checks passed in {time.perf_counter() - started:.0f}s.")
    print("This shows that the published numbers follow from the committed files. It is not evidence that any strategy makes money.")
    if a.json:
        Path(a.json).write_text(json.dumps({"passed": not failed, "checks": rows}, indent=1) + "\n", encoding="utf-8")
    return 1 if failed else 0
