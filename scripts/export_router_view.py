"""Publish the part of the router report that the Learn page draws. Add --check to compare only."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import pinned_view  # noqa: E402

SOURCE = "eval/router/erratum.json"  # the frozen report rescored with the spending cap it ignored
POLICIES = {  # in the order drawn
    "logged_models": "The models, as logged",
    "logged_without_inspect": "The same runs without inspect",
    "gate_rule": "Gate rule, written by hand",
    "run_everything": "Run every experiment",
    "learned_from_logs": "Learned from the logs",
    "learned_from_replay": "Learned from every training path",
}


def build() -> dict[Path, bytes]:
    erratum = json.loads((pinned_view.ROOT / SOURCE).read_text(encoding="utf-8"))
    report = erratum["report"]
    if any(report["claim_flags"].values()):
        raise SystemExit("refusing to publish a router report with a raised claim flag")
    estimates, paths = report["offline_estimates"], report["paths"]
    view = {
        "schema": "router-view/2",
        "suite": report["suite"],
        "freeze_commit": report["freeze_commit"],
        "policies": [{"id": k, "name": name, **{f: report["results"][k][f] for f in (
            "runs", "verified", "oracle_minimal", "false_accepts", "mean_regret", "mean_regret_95")}} for k, name in POLICIES.items()],
        "correction": {"date": erratum["date"], "policies": [
            {"id": k, "name": name, **{f: erratum["changed"][f"results/{k}"]["published"][f] for f in ("mean_regret", "verified")}}
            for k, name in POLICIES.items() if f"results/{k}" in erratum["changed"]]},
        "learned_vs_logged": report["contrasts"]["learned_from_logs vs logged_models"],
        "tasks": [{"id": t, "cheapest_valid": oracle,
                   "paths": {k: paths[k][t][0] for k in POLICIES if not k.startswith("logged_")},  # one fixed path per task
                   "estimated": estimates["per_task"][t]["direct"], "exact": estimates["per_task"][t]["exact"],
                   "supported": estimates["per_task"][t]["supported"]} for t, oracle in report["oracle"].items()],
        "unsupported_actions": report["unsupported_actions"],
    }
    raw = (json.dumps(view, sort_keys=True, indent=1) + "\n").encode()
    return pinned_view.files(raw, script="scripts/export_router_view.py", source=SOURCE, folder="forge2/learn", stem="router",
                             const="ROUTER_PIN", max_bytes=60_000)


if __name__ == "__main__":
    raise SystemExit(pinned_view.main(build(), "Router view"))
