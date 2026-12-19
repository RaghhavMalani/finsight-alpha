"""Grade a backtest, counting every version that was tried.

    python -m finsight grade trials.csv
    python -m finsight grade trials.csv --pick fast_20 --also-tried 60 --json grade.json

``trials.csv`` has one row per period and one column per configuration tried, each holding that
configuration's returns as decimals (0.01 is 1%). A first column of dates is optional. Put in every
configuration you tried, the bad ones too: the best of many tries looks good by luck, and the
correction is only as honest as the count. ``--also-tried`` adds tries whose returns were not kept.

Nothing is uploaded. No network, model or account is used.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy.stats import t as student_t

from src.verifier_network import Claim, LedgerRegistry, VerifierNetwork
from src.verifier_network import stats

MIN_PERIODS = 60
MEANING = {
    "VERIFIED": "every check was measured and passed",
    "VERIFIED_PARTIAL": "it survives the count of tries and nothing failed, but some checks had nothing to read",
    "REJECTED": "at least one check failed",
    "INCOMPLETE": "there is not enough here to say yes or no",
}


class InputError(ValueError):
    """The file cannot be graded, with the reason."""


def read_trials(path: str | Path) -> pd.DataFrame:
    try:
        table = pd.read_csv(path, comment="#")
    except (OSError, UnicodeDecodeError, pd.errors.ParserError, pd.errors.EmptyDataError) as error:
        raise InputError(f"cannot read {path}: {error}") from None
    first = table.columns[0]
    if not pd.api.types.is_numeric_dtype(table[first]):
        when = pd.to_datetime(table[first], errors="coerce", format="ISO8601")
        if when.isna().any():
            raise InputError(f"column {first!r} is neither numbers nor ISO dates (2026-01-31)")
        if not when.is_monotonic_increasing or when.duplicated().any():
            raise InputError(f"the dates in {first!r} must increase, with no repeats")
        table = table.drop(columns=first)
    if table.empty or not len(table.columns):
        raise InputError("no returns in the file")
    for name in table:
        column = table[name]
        if not pd.api.types.is_numeric_dtype(column):
            raise InputError(f"column {name!r} holds something other than numbers")
        bad = int((~np.isfinite(column.to_numpy(float))).sum())
        if bad:
            raise InputError(f"column {name!r} has {bad} missing value(s). A gap is not a zero return: fill it from the "
                             "source, or drop the row for every configuration")
        if (column <= -1).any():
            raise InputError(f"column {name!r} loses 100% or more in one period. Returns must be decimals: 0.01 is 1%")
    if len(table) < MIN_PERIODS:
        raise InputError(f"{len(table)} periods; at least {MIN_PERIODS} are needed")
    table.columns = [str(c) for c in table.columns]
    return table


def grade(table: pd.DataFrame, *, pick: str | None = None, also_tried: int = 0, smallest_effect: float | None = None,
          per_year: float = 252) -> dict[str, Any]:
    """The verdict on one column, corrected for all of them."""
    if also_tried < 0:
        raise InputError("--also-tried cannot be negative")
    if smallest_effect is not None and not 0 < smallest_effect <= 0.5:
        raise InputError("--smallest-effect is in standard deviations per period, above 0 and at most 0.5")
    if not per_year > 0:
        raise InputError("--per-year must be positive")
    moving = [c for c in table if table[c].std() > 0]
    if not moving:
        raise InputError("no configuration ever moves")
    ranked = sorted(moving, key=lambda c: -stats.sharpe(table[c].to_numpy(float)))
    if pick is not None and pick not in moving:
        raise InputError(f"no configuration {pick!r} with returns that move; the file has {', '.join(table.columns[:8])}")
    name = pick or ranked[0]
    tried = len(table.columns) + also_tried

    registry = LedgerRegistry()
    ledger = registry.open("trials", "you", planned=tried, smallest_effect=smallest_effect)
    for c in table:
        r = table[c].to_numpy(float)
        ledger.record(c, returns=r, series=r)  # the series lets the break and stationarity checks run
    for i in range(also_tried):
        ledger.record(f"tried, returns not kept, {i + 1}", "failed")
    ledger.close()
    report = VerifierNetwork(registry).run(Claim(name, "you", "trials")).to_dict()

    x = table[name].to_numpy(float)
    wealth = np.cumprod(1 + x)
    alone = stats.mean_test(x)
    return {
        "configuration": name, "chosen": "by you" if pick else "highest Sharpe ratio in the file", "rank": ranked.index(name) + 1,
        "periods": len(x), "tried": tried, "returns_not_kept": also_tried,
        "sharpe_per_year": stats.sharpe(x) * math.sqrt(per_year),
        "luck_alone_per_year": stats.expected_max_sharpe(tried, len(x)) * math.sqrt(per_year) if tried > 1 else 0.0,
        "p_if_it_were_the_only_try": float(student_t.sf(alone["stat"], alone["df"])),
        "max_drawdown": float((1 - wealth / np.maximum.accumulate(np.r_[1.0, wealth])[1:]).max()),
        "verdict": report["verdict"], "meaning": MEANING[report["verdict"]], "checks": report["results"],
    }


NEEDS_MORE = {"parameter_identifiability", "baseline_dominance", "economic_plausibility", "theory_complexity"}


def render(g: dict[str, Any]) -> str:
    facts = (("Sharpe ratio, per year", f"{g['sharpe_per_year']:.2f}"),
             (f"Best of {g['tried']} by luck alone, per year", f"{g['luck_alone_per_year']:.2f}"),
             ("One-sided p if it were the only try", f"{g['p_if_it_were_the_only_try']:.4f}"),
             ("Deepest loss from a peak", f"{g['max_drawdown']:.1%}"))
    lines = [f"{g['configuration']}  ({g['chosen']}; {g['periods']} periods, {g['tried']} tried)", "",
             *(f"  {name:<36}  {value}" for name, value in facts), ""]
    for c in g["checks"]:
        if c["status"] == "not_measured" and c["verifier"] in NEEDS_MORE:
            continue
        said = [k["message"] for k in c["checks"]] + [f"needs {m}" for m in c.get("missing", [])]
        if c["verifier"] == "statistical_power" and c["status"] == "not_measured" and not c["checks"]:
            said = ["needs --smallest-effect, the smallest mean return worth finding"]
        lines.append(f"  {c['status'].replace('_', ' '):<13} {c['verifier'].replace('_', ' ')}: {'; '.join(said)}")
    skipped = [c["verifier"].replace("_", " ") for c in g["checks"] if c["status"] == "not_measured" and c["verifier"] in NEEDS_MORE]
    if skipped:
        lines.append(f"  not measured  {', '.join(skipped)}: a file of returns cannot show these")
    lines += ["", f"{g['verdict']}: {g['meaning']}.",
              "This grades the returns in the file. It cannot see costs left out, look-ahead in the signal, or tries you did not declare."]
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="python -m finsight grade", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("csv")
    p.add_argument("--pick", help="the configuration to grade (default: the best one)")
    p.add_argument("--also-tried", type=int, default=0, metavar="N", help="configurations tried whose returns are not in the file")
    p.add_argument("--smallest-effect", type=float, metavar="SD",
                   help="smallest mean return worth finding, in standard deviations per period; needed to judge power")
    p.add_argument("--per-year", type=float, default=252, metavar="N", help="periods in a year (default 252, daily)")
    p.add_argument("--json", metavar="FILE", help="also write the full result here")
    a = p.parse_args(argv)
    try:
        g = grade(read_trials(a.csv), pick=a.pick, also_tried=a.also_tried, smallest_effect=a.smallest_effect, per_year=a.per_year)
    except InputError as error:
        print(f"cannot grade: {error}")
        return 2
    if a.json:
        Path(a.json).write_text(json.dumps(g, indent=1, default=str) + "\n", encoding="utf-8")
    print(render(g))
    return 0 if g["verdict"].startswith("VERIFIED") else 1
