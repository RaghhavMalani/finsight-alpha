"""Rescore the router report with the spending cap it ignored, and write ``eval/router/erratum.json`` once.

Nothing about the policies, the score or the held-out groups changes. The frozen report stays as it was.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any
from unittest import mock

import run_router
import run_router_followup
from src.router import budget, env

DATE = "2026-12-19"
WHAT = ("The replay ignored the $0.09 spending cap of v0251_case_009. Three published paths on that task spend $0.12, "
        "which the original suite would have stopped.")


def corrected() -> dict[str, Any]:
    published = json.loads((run_router.OUT / "report.json").read_text(encoding="utf-8"))
    old = json.loads((run_router.OUT / "followup.json").read_text(encoding="utf-8"))
    kept: dict[str, Any] = {}
    with mock.patch.object(env, "load_tasks", budget.load_tasks):
        report = json.loads(json.dumps(run_router.evaluate())) | {"freeze_commit": published["freeze_commit"]}
        with mock.patch.object(run_router_followup, "write_once", lambda _, v: kept.update(v)), mock.patch("builtins.print"):
            run_router_followup.main()
    followup = json.loads(json.dumps(kept))
    pairs = [(f"{part}/{k}", published[part][k], report[part][k]) for part in ("results", "contrasts") for k in report[part]]
    pairs += [(f"followup/{k}", old[k], followup[k]) for k in ("verified", "mean_regret", "regret_reduction_vs_logged_models", "ci95")]
    return {"schema": "router-erratum/1", "date": DATE, "what": WHAT, "found_by": "adversarial review before the merge",
            "corrects": {"report.json": run_router.sha("eval/router/report.json"), "followup.json": run_router.sha("eval/router/followup.json")},
            "changed": {k: {"published": a, "corrected": b} for k, a, b in pairs if a != b}, "report": report, "followup": followup}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--write", action="store_true")
    value = corrected()
    if ap.parse_args().write:
        run_router.write_once("erratum.json", value)
    print(json.dumps(value["changed"], indent=1))


if __name__ == "__main__":
    main()
