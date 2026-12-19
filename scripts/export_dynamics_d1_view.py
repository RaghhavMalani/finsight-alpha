"""Publish the part of the D1–D4 report that the F5 lab draws. Add --check to compare only."""

from __future__ import annotations

import json
import sys
from itertools import accumulate
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import pinned_view  # noqa: E402

SOURCE = "eval/dynamics_d1/report.json"
TOP = 5  # how much of Heston's gain its few best forecasts supply
LOSS = ("sindy", "naive", "har", "garch")


def pick(row: dict, *keys: str) -> dict:
    return {k: row[k] for k in keys}


def build() -> dict[Path, bytes]:
    r = json.loads((pinned_view.ROOT / SOURCE).read_text(encoding="utf-8"))
    if r["status"] != "EXPLORATORY" or any(r["claims"].values()):
        raise SystemExit("refusing to publish D1 without its EXPLORATORY label or with a raised claim flag")
    d1, d2, d3, d4 = r["d1_densities"], r["d2_ising"], r["d3_transfer_entropy"], r["d4_equations"]
    evolution = d1["evolution"]
    best = sorted((o["heston"] for o in d1["origins"]), reverse=True)
    view = {
        "schema": "dynamics-d1-view/1",
        "status": r["status"],
        "claims": r["claims"],
        "freeze_commit": r["freeze_commit"],
        "not_measured": r["not_measured"],
        "densities": {
            **pick(d1, "n_scored", "normal_mean_log_score", "models"),
            "dates": [o["date"] for o in d1["origins"]],
            # Running total of log score above the normal benchmark; its last value over n_scored is the published gain.
            "running_gain": {m: [round(v, 4) for v in accumulate(o[m] for o in d1["origins"])] for m in d1["models"]},
            "concentration": {"forecasts": TOP, "gain": round(sum(best[:TOP]), 4), "total": round(sum(best), 4)},
            "evolution": {**pick(evolution, "model", "origin"),
                          "frames": [{"sessions": f["sessions"], "x": [round(v, 5) for v in f["x"]],
                                      "density": [round(v, 4) for v in f["density"]]} for f in evolution["frames"]]},
        },
        "ising": {
            **pick(d2, "predictors", "baseline_log_loss", "constant_rate_log_loss", "event_dates", "n_test", "event_clusters_in_test", "events_total", "test_window"),
            "path": {"date": [p["date"] for p in d2["path"]],
                     **{k: [round(p[k], 4) for p in d2["path"]] for k in ("chi", "coupling")}},
        },
        "information": {**pick(d3, "n_pairs", "n_discovered", "n_confirmed", "sessions_per_half"),
                        "edges": [{**pick(e, "source", "target"), **pick(e["discovery"], "te_bits", "surrogate_mean", "p", "p_holm")}
                                  for e in d3["edges"]]},
        "equations": [{"industry": name, "verdict": v["verdict"], **pick(v, "coefficients", "n_origins"),
                       "loss": pick(v["mean_qlike"], *LOSS)} for name, v in d4["industries"].items()],
    }
    raw = (json.dumps(view, sort_keys=True, separators=(",", ":")) + "\n").encode()
    return pinned_view.files(raw, script="scripts/export_dynamics_d1_view.py", source=SOURCE, folder="dynamics1", stem="d1",
                             const="D1_PIN", max_bytes=120_000)


if __name__ == "__main__":
    raise SystemExit(pinned_view.main(build(), "Dynamics D1 view"))
