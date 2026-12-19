"""Watch a live strategy, and look as often as you like.

    python -m finsight watch live.csv --worst-loss 0.10
    python -m finsight watch live.csv --worst-loss 0.10 --expected-sharpe 1.5 --best-gain 0.10

``live.csv`` holds the returns since you fixed the rule, as decimals, with one column (and dates, if you
like). Returns you used to choose the rule do not belong here: ``finsight grade`` is for those.

An ordinary test allows one look, planned in advance. Check it every day and stop at a good moment, and it
will call luck an edge far more often than it says. This one is a bet instead. It starts with 1 and stakes
part of it each day on the strategy, using only earlier days to choose how much. If the strategy has no
edge, no way of betting grows the stake on average, so it ever reaches 20 with a chance of at most 1 in 20,
however often you look and whenever you stop.

With --expected-sharpe, a second bet runs the other way: that the strategy earns less than it promised.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any

import numpy as np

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
    return np.exp(np.cumsum(np.log1p(stake * x)))


def _bet(x: np.ndarray, worst: float, needed: float) -> dict[str, Any]:
    value = evidence(x, worst)
    reached = np.flatnonzero(value >= needed)
    return {"now": float(value[-1]), "highest": float(value.max()), "needed": needed,
            "reached_at": int(reached[0]) + 1 if len(reached) else None}


def watch(x: np.ndarray, *, worst_loss: float, expected_sharpe: float | None = None, best_gain: float | None = None,
          watched: int = 1, per_year: float = 252, alpha: float = 0.05) -> dict[str, Any]:
    """Both bets on one return series. ``watched`` strategies share ``alpha`` between them."""
    x = np.asarray(x, float)
    if not len(x) or not np.isfinite(x).all():
        raise InputError("the returns must be numbers, with no gaps")
    if not 0 < worst_loss <= 1:
        raise InputError("--worst-loss must be above 0 and at most 1: 0.10 is a loss of 10% in one period")
    if type(watched) is not int or watched < 1 or not per_year > 0 or not 0 < alpha < 1:
        raise InputError("--watched must be a whole number from 1, and --per-year above 0")
    if (x < -worst_loss).any():
        raise InputError(f"period {int(np.argmax(x < -worst_loss)) + 1} lost more than the worst loss you declared, so the bet proves "
                         "nothing. Declare the limit before you start, and choose one that cannot be passed")
    needed = watched / alpha
    out: dict[str, Any] = {"periods": len(x), "watched": watched, "edge": _bet(x, worst_loss, needed), "decay": None}
    if expected_sharpe is not None:
        if not expected_sharpe > 0 or best_gain is None or not best_gain > 0:
            raise InputError("--expected-sharpe must be above 0, and needs --best-gain, the largest gain possible in one period")
        if (x > best_gain).any():
            raise InputError(f"period {int(np.argmax(x > best_gain)) + 1} gained more than the best gain you declared, so the bet proves nothing")
        out["decay"] = {"expected_sharpe": expected_sharpe, **_decay(x, expected_sharpe / math.sqrt(per_year), best_gain, needed)}
    edge, decay = out["edge"]["reached_at"], (out["decay"] or {}).get("reached_at")
    out["verdict"] = "BELOW_PROMISE" if decay else "EDGE_SHOWN" if edge else "KEEP_WATCHING"
    return out


def _decay(x: np.ndarray, promised: float, best: float, needed: float) -> dict[str, Any]:
    """Evidence that the mean is below ``promised`` standard deviations. The spread comes from earlier periods only."""
    square = np.r_[0.0, np.cumsum(x ** 2)[:-1]]
    n = np.arange(len(x))
    ready = n >= PRIOR_DAYS
    target = np.where(ready, promised * np.sqrt(square / np.maximum(n, 1)), 0.0)
    return _bet((target - x)[ready], best, needed) if ready.any() else {"now": 1.0, "highest": 1.0, "needed": needed, "reached_at": None}


def typical_wait(sharpe: float, needed: float = 20) -> float:
    """Years until a perfectly sized bet on a true Sharpe ratio reaches ``needed``: log(needed) over its growth, S^2 / 2."""
    return 2 * math.log(needed) / sharpe ** 2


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
    lines += ["", f"{w['verdict']}: {SAYS[w['verdict']]}.",
              f"At best, a true Sharpe ratio of 1 takes about {typical_wait(1, w['edge']['needed']):.0f} years to show, "
              f"2 takes {typical_wait(2, w['edge']['needed']):.1f}, 3 takes {typical_wait(3, w['edge']['needed']):.1f}."]
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="python -m finsight watch", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("csv")
    p.add_argument("--worst-loss", type=float, required=True, metavar="SHARE",
                   help="the largest loss possible in one period (0.10 is 10%%), fixed before you start")
    p.add_argument("--expected-sharpe", type=float, metavar="S", help="the Sharpe ratio a year that was promised")
    p.add_argument("--best-gain", type=float, metavar="SHARE", help="the largest gain possible in one period, for --expected-sharpe")
    p.add_argument("--watched", type=int, default=1, metavar="N", help="how many strategies you watch this way, counting this one")
    p.add_argument("--per-year", type=float, default=252, metavar="N", help="periods in a year (default 252, daily)")
    p.add_argument("--json", metavar="FILE", help="also write the result here")
    a = p.parse_args(argv)
    try:
        table = read_trials(a.csv, fewest=1)
        if len(table.columns) != 1:
            raise InputError(f"watch reads one strategy, and the file has {len(table.columns)} columns")
        w = watch(table.iloc[:, 0].to_numpy(float), worst_loss=a.worst_loss, expected_sharpe=a.expected_sharpe, best_gain=a.best_gain,
                  watched=a.watched, per_year=a.per_year)
    except InputError as error:
        print(f"cannot watch: {error}")
        return 2
    if a.json:
        Path(a.json).write_text(json.dumps(w, indent=1) + "\n", encoding="utf-8")
    print(render(w, table.columns[0]))
    return {"EDGE_SHOWN": 0, "BELOW_PROMISE": 1, "KEEP_WATCHING": 3}[w["verdict"]]
