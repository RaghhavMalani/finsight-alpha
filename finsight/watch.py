"""Watch a live strategy, and look as often as you like.

    python -m finsight watch live.csv --worst-loss 0.10
    python -m finsight watch live.csv --worst-loss 0.10 --promised 0.15 --best-gain 0.10

``live.csv`` holds the returns since you fixed the rule, as decimals, after costs and above cash, in one
column (and dates, if you like). Returns you used to choose the rule do not belong here: ``finsight grade`` is for those.

An ordinary test allows one look, planned in advance. Check it every day and stop at a good moment, and it
will call luck an edge far more often than it says. This one is a bet instead. It starts with 1 and stakes
part of it each day on the strategy, using only earlier days to choose how much. If no day has a positive
expected return, given the days before it, then the bet cannot grow on average, and it ever reaches 20 with
a chance of at most 1 in 20, however often you look and whenever you stop.

With --promised, a second bet runs the other way: that the strategy earns less than that a year,
compounded. It bets on the logs of the returns, whose average is exactly what compounds.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
from scipy.stats import invgauss

from .grade import InputError, read_trials

MAX_STAKE = 0.75  # of the stake that the worst declared loss would wipe out
PRIOR_DAYS = 20


def evidence(x: np.ndarray, worst: float) -> np.ndarray:
    """The value of the bet after each period, for "the mean of x is at most zero", given every x >= -worst.

    Before each period it stakes mean / (variance + mean^2) of the past, the growth-optimal share, between 0
    and MAX_STAKE / worst. The past starts as PRIOR_DAYS periods with no mean and a spread of worst / 10.
    """
    n = PRIOR_DAYS + np.arange(len(x))
    mean = np.r_[0.0, np.cumsum(x)[:-1]] / n
    square = (PRIOR_DAYS * (worst / 10) ** 2 + np.r_[0.0, np.cumsum(x ** 2)[:-1]]) / n
    stake = np.clip(mean / square, 0.0, MAX_STAKE / worst)
    return np.exp(np.minimum(np.cumsum(np.log1p(stake * x)), 690.0))  # stop short of overflow


def _bet(x: np.ndarray, worst: float, needed: float) -> dict[str, Any]:
    value = evidence(x, worst)
    reached = np.flatnonzero(value >= needed)
    return {"now": float(value[-1]), "highest": float(value.max()), "needed": needed,
            "reached_at": int(reached[0]) + 1 if len(reached) else None}


def watch(x: np.ndarray, *, worst_loss: float, promised: float | None = None, best_gain: float | None = None,
          watched: int = 1, per_year: float = 252, alpha: float = 0.05) -> dict[str, Any]:
    """Both bets on one return series. ``watched`` strategies share ``alpha`` between them."""
    x = np.asarray(x, float)
    if not len(x) or not np.isfinite(x).all():
        raise InputError("the returns must be numbers, with no gaps")
    if not 0 < worst_loss <= 1:
        raise InputError("--worst-loss must be above 0 and at most 1: 0.10 is a loss of 10% in one period")
    if type(watched) is not int or watched < 1 or not 0 < per_year < math.inf or not 0 < alpha < 1:
        raise InputError("--watched must be a whole number from 1, and --per-year above 0 and finite")
    if (promised is None) != (best_gain is None):
        raise InputError("--promised and --best-gain go together")
    _within(x, -worst_loss, "lost more than the worst loss")
    needed = watched / alpha
    edge, decay = _bet(x, worst_loss, needed), None
    if promised is not None and best_gain is not None:
        if not (0 < promised < math.inf and 0 < best_gain < math.inf):
            raise InputError("--promised and --best-gain must be above 0, and finite")
        target, limit = math.log1p(promised) / per_year, math.log1p(best_gain)
        if target >= limit:
            raise InputError("--promised must need less per period than --best-gain")
        _within(-x, -best_gain, "gained more than the best gain")
        decay = {"promised_per_year": promised, "best_gain": best_gain,
                 **_bet(target - np.log1p(x), limit - target, needed)}
    verdict = "BELOW_PROMISE" if decay and decay["reached_at"] else "EDGE_SHOWN" if edge["reached_at"] else "KEEP_WATCHING"
    return {"verdict": verdict, "periods": len(x), "watched": watched, "worst_loss": worst_loss, "edge": edge, "decay": decay}


def _within(x: np.ndarray, floor: float, what: str) -> None:
    if (x < floor).any():
        raise InputError(f"period {int(np.argmax(x < floor)) + 1} {what} you declared, so the bet proves nothing. "
                         "Declare the limit before you start, and choose one that cannot be passed")


def median_wait(sharpe: float, needed: float = 20) -> float:
    """Years until the ideal bet on a true Sharpe ratio reaches ``needed``, in half of all cases.

    The log of that bet drifts at S^2 / 2 a year with a spread of S, so the wait is inverse Gaussian.
    """
    b = math.log(needed)
    return float(invgauss.median(2 / b, scale=b ** 2 / sharpe ** 2))


SAYS = {
    "EDGE_SHOWN": "the returns since you fixed the rule show an edge, counting every look",
    "BELOW_PROMISE": "the strategy is earning less than it promised, counting every look",
    "KEEP_WATCHING": "not settled yet. This is not evidence that there is no edge",
}


def render(w: dict[str, Any], name: str) -> str:
    lines = [f"{name}  ({w['periods']} periods{', one of ' + str(w['watched']) + ' watched' if w['watched'] > 1 else ''})", ""]
    for label, bet in (("It has an edge", w["edge"]), ("It earns less than promised", w["decay"])):
        if bet:
            when = f"reached in period {bet['reached_at']}" if bet["reached_at"] else "not reached"
            lines.append(f"  {label:<28} evidence now {bet['now']:.2f}, highest {bet['highest']:.2f}, needs {bet['needed']:.0f}: {when}")
    limits = f"no period could lose more than {w['worst_loss'] * 100:g}%"
    if w["decay"]:
        limits += f" or gain more than {w['decay']['best_gain'] * 100:g}%"
    wait = [median_wait(r, w["edge"]["needed"]) for r in (1, 2, 3)]
    lines += ["", f"{w['verdict']}: {SAYS[w['verdict']]}.", f"This holds only if {limits}.",
              f"Even the ideal bet has a median wait of {wait[0]:.1f} years for a true Sharpe ratio of 1, {wait[1]:.1f} for 2 and {wait[2]:.1f} for 3."]
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="python -m finsight watch", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("csv")
    p.add_argument("--worst-loss", type=float, required=True, metavar="SHARE",
                   help="the largest loss possible in one period (0.10 is 10%%), fixed before you start")
    p.add_argument("--promised", type=float, metavar="SHARE", help="the compound return a year that was promised (0.15 is 15%%)")
    p.add_argument("--best-gain", type=float, metavar="SHARE", help="the largest gain possible in one period, for --promised")
    p.add_argument("--watched", type=int, default=1, metavar="N", help="how many strategies you watch this way, counting this one")
    p.add_argument("--per-year", type=float, default=252, metavar="N", help="periods in a year (default 252, daily)")
    p.add_argument("--json", metavar="FILE", help="also write the result here")
    a = p.parse_args(argv)
    try:
        table = read_trials(a.csv, fewest=1)
        if len(table.columns) != 1:
            raise InputError(f"watch reads one strategy, and the file has {len(table.columns)} columns")
        w = watch(table.iloc[:, 0].to_numpy(float), worst_loss=a.worst_loss, promised=a.promised, best_gain=a.best_gain,
                  watched=a.watched, per_year=a.per_year)
        if a.json:
            Path(a.json).write_text(json.dumps(w, indent=1, allow_nan=False) + "\n", encoding="utf-8")
    except (InputError, OSError) as error:
        print(f"cannot watch: {error}")
        return 2
    print(render(w, table.columns[0]))
    return {"EDGE_SHOWN": 0, "BELOW_PROMISE": 1, "KEEP_WATCHING": 3}[w["verdict"]]
