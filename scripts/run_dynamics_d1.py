"""Freeze, then run once: python -m scripts.run_dynamics_d1 --freeze | --run. Results are never overwritten."""

from __future__ import annotations

import os

for _name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[_name] = "1"

import argparse  # noqa: E402
import json  # noqa: E402
import math  # noqa: E402
import subprocess  # noqa: E402
from hashlib import sha256  # noqa: E402
from importlib.metadata import version  # noqa: E402
from pathlib import Path  # noqa: E402
from typing import Any  # noqa: E402

import numpy as np  # noqa: E402

from src.dynamics_d1 import density, equations, ising, spec, transfer  # noqa: E402
from src.dynamics_d1.data import load_panel  # noqa: E402
from src.verifier_network.stats import diebold_mariano, holm  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "eval/dynamics_d1"
FROZEN = ["docs/dynamics-d1-preregistration.md", "scripts/run_dynamics_d1.py", *(f"src/verifier_network/{n}.py" for n in ("claim", "ledger", "network", "stats", "verifiers")),
          *(f"src/dynamics_d1/{n}.py" for n in ("data", "density", "equations", "ising", "spec", "transfer"))]


def file_hash(name: str) -> str:
    return sha256((ROOT / name).read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def clean(x: Any) -> Any:
    """Plain JSON; a missing or infinite value becomes null, never zero."""
    if isinstance(x, dict):
        return {str(k): clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple, np.ndarray)):
        return [clean(v) for v in x]
    if isinstance(x, (bool, np.bool_)):
        return bool(x)
    if isinstance(x, (int, np.integer)):
        return int(x)
    if isinstance(x, (float, np.floating)):
        return round(float(x), 12) if math.isfinite(x) else None
    return x


def write(name: str, payload: dict[str, Any]) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / name, "x", encoding="utf-8", newline="\n") as f:  # "x": a second run cannot replace the first
        f.write(json.dumps(clean(payload), indent=1, sort_keys=True, allow_nan=False) + "\n")


def freeze() -> None:
    panel = load_panel()
    write("freeze.json", {"version": spec.VERSION, "files": {n: file_hash(n) for n in FROZEN}, "inputs": panel.provenance,
                          "libraries": {n: version(n) for n in ("numpy", "scipy", "pysindy", "arch")},
                          "claims": spec.CLAIM_FLAGS})


def verify_freeze() -> tuple[dict[str, Any], str]:
    frozen = json.loads((OUT / "freeze.json").read_text(encoding="utf-8"))
    changed = [n for n, h in frozen["files"].items() if file_hash(n) != h]
    if changed:
        raise SystemExit("changed since the freeze: " + ", ".join(changed))
    git = lambda *a: subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()  # noqa: E731
    commit = git("log", "-1", "--format=%H", "--", "eval/dynamics_d1/freeze.json")
    if not commit or not git("branch", "-r", "--contains", commit):
        raise SystemExit("the freeze must be committed and pushed before the run")
    return frozen, commit


def densities(r: np.ndarray, dates: np.ndarray) -> dict[str, Any]:
    out = density.score_origins(r)
    rows, failed = out["rows"], len(out["failures"]) / out["n_origins"]
    score = {k: np.array([row[k] for row in rows]) for k in ("normal", *spec.DENSITY_MODELS)}
    tests = {k: diebold_mariano(-score[k], -score["normal"], 1) for k in spec.DENSITY_MODELS}
    adjusted = holm({k: v["p"] for k, v in tests.items()})
    last = rows[-1]["origin"]
    past, v = r[last - spec.FIT_WINDOW + 1: last + 1], float(density.ewma_variance(r)[last])
    merton = density.scaled_to(density.fit_merton(past), v)
    evolution = []
    for tau in (1, 2, 5, 10, 20):
        x, f = density.fokker_planck_merton(merton, tau)
        exact = np.exp(density.merton_logpdf(x, merton, tau))
        evolution.append({"sessions": tau, "x": x[::16], "density": f[::16],
                          "l1_error_against_series": float(np.abs(f - exact).sum() * (x[1] - x[0]))})
    return {"models": {k: {"mean_log_score": float(score[k].mean()), "gain_over_normal": float((score[k] - score["normal"]).mean()),
                           "stat": tests[k]["stat"], "p": tests[k]["p"], "p_holm": adjusted[k],
                           "label": "INCOMPLETE" if failed > spec.MAX_FAILED_SHARE else
                           "BEATS_NORMAL" if adjusted[k] <= spec.ALPHA else "NO_EVIDENCE_BEYOND_NORMAL"} for k in spec.DENSITY_MODELS},
            "normal_mean_log_score": float(score["normal"].mean()), "n_origins": out["n_origins"], "n_scored": len(rows),
            "failures": out["failures"],
            "origins": [{"date": dates[row["origin"]], **{k: row[k] - row["normal"] for k in spec.DENSITY_MODELS}} for row in rows],
            "evolution": {"model": "merton_scaled", "origin": dates[last], "parameters": merton, "frames": evolution}}


def ising_section(panel) -> dict[str, Any]:
    out = ising.run_test(panel.industries, panel.market)
    op, test = out["order_parameters"], out["test"]
    keep = np.arange(0, len(panel.dates), 10)  # every tenth session, for the chart
    s = op["spins"][-spec.COUPLING_WINDOW:]
    return {**out["result"], "test_window": [panel.dates[test[0]], panel.dates[test[-1]]],
            "event_dates": list(panel.dates[out["event"]]), "latest_couplings": ising.fit_couplings(s),
            "path": [{"date": panel.dates[t], "chi": op["chi"][t], "coupling": op["coupling"][t], "abs_m": op["abs_m"][t]} for t in keep
                     if np.isfinite(op["coupling"][t])]}


def run() -> None:
    frozen, commit = verify_freeze()
    panel = load_panel()
    if clean(panel.provenance) != frozen["inputs"]:
        raise SystemExit("the captured inputs differ from the frozen ones")
    sections = {}
    for name, work in (("d1_densities", lambda: densities(panel.market, panel.dates)), ("d2_ising", lambda: ising_section(panel)),
                       ("d3_transfer_entropy", lambda: transfer.run_test(panel.industries, panel.market)),
                       ("d4_equations", lambda: equations.run_test(panel.industries))):
        sections[name] = work()
        print(name, "done", flush=True)
    write("report.json", {"version": spec.VERSION, "status": "EXPLORATORY", "claims": spec.CLAIM_FLAGS, "freeze_commit": commit,
                          "freeze_sha256": file_hash("eval/dynamics_d1/freeze.json"), "inputs": panel.provenance,
                          "not_measured": spec.NOT_MEASURED, **sections})


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--freeze", action="store_true")
    group.add_argument("--run", action="store_true")
    freeze() if parser.parse_args().freeze else run()
