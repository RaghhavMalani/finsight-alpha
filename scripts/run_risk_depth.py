"""Tail risk of one example portfolio: equal weights in ten French industry portfolios, rebalanced daily.

Writes ``eval/risk_depth/report.json`` once. It describes an example, not anybody's holdings, and
publishes risk numbers derived from the returns, never the returns.
"""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.dynamics_d1 import spec  # noqa: E402
from src.dynamics_d1.data import load_panel  # noqa: E402
from src.risk_depth import portfolio, tails  # noqa: E402
from src.world.market_world import MarketWorld  # noqa: E402
from src.world_forks.forks import ScopedShock, WorldTree  # noqa: E402

OUT = ROOT / "eval" / "risk_depth" / "report.json"
LEVEL, WINDOW, RECENT = 0.975, 1000, 1000
EPISODES = {"2000-02 dot-com": ("2000-03-24", "2002-10-09"), "2007-09 credit crisis": ("2007-10-09", "2009-03-09"),
            "2020 pandemic": ("2020-02-19", "2020-03-23"), "2022 rate rises": ("2022-01-03", "2022-10-12")}


def plain(v: Any) -> Any:
    if isinstance(v, dict):
        return {str(k): plain(x) for k, x in v.items()}
    if isinstance(v, (list, tuple, np.ndarray)):
        return [plain(x) for x in v]
    if isinstance(v, (np.bool_, bool)):
        return bool(v)
    if isinstance(v, (int, np.integer)):
        return int(v)
    if isinstance(v, (float, np.floating)):
        return float(f"{v:.6g}") if np.isfinite(v) else None
    return v


def backtest(r: np.ndarray) -> dict[str, Any]:
    """Three one-day-ahead forecasts on the same days. Each uses returns before the day only."""
    filtered = tails.filtered(r, WINDOW, LEVEL)
    z = stats.norm.ppf(LEVEL)
    plain_var, plain_es = np.full(len(r), np.nan), np.full(len(r), np.nan)
    for t in range(WINDOW, len(r)):
        h = tails.historical(r[t - WINDOW: t], LEVEL)
        plain_var[t], plain_es[t] = h["var"], h["es"]
    methods = {"normal with moving volatility": (filtered["sd"] * z, filtered["sd"] * stats.norm.pdf(z) / (1 - LEVEL)),
               "last 1,000 days": (plain_var, plain_es), "past shocks at today's volatility": (filtered["var"], filtered["es"])}
    ok = np.isfinite(filtered["var"]) & np.isfinite(plain_var)
    return {name: {**tails.coverage_test(-r[ok] > v[ok], LEVEL), "shortfall": tails.shortfall_test(r[ok], v[ok], e[ok], LEVEL, reps=5000)}
            for name, (v, e) in methods.items()} | {"_days": int(ok.sum())}


def forks(days: np.ndarray, simple: np.ndarray, names: tuple[str, ...]) -> dict[str, Any]:
    """Re-measure the risk in forked worlds. A shock is an assumption, not a forecast."""
    frame = pd.DataFrame(simple[-RECENT:], columns=list(names))
    frame.insert(0, "observed_at", pd.to_datetime(days[-RECENT:], utc=True))
    frame.insert(1, "available_from", frame["observed_at"] + pd.Timedelta(hours=22))  # a day's return is known at its close
    as_of = datetime.fromisoformat(str(days[-1])).replace(hour=23, tzinfo=UTC)
    root = MarketWorld(name="ten industries", as_of=as_of).with_dataset("returns", frame)
    tree = WorldTree()
    tree.add_root(root)
    every = [ScopedShock("returns", n, "multiply", 2.0, scope="all") for n in names]
    made = {"as measured": root.world_id, "every daily move doubled": tree.fork(root.world_id, "doubled", shocks=every),
            "technology moves doubled": tree.fork(root.world_id, "hitec", shocks=[ScopedShock("returns", "HiTec", "multiply", 2.0, scope="all")]),
            "every industry down 10% on the last day": tree.fork(
                root.world_id, "crash", shocks=[ScopedShock("returns", n, "replace", -0.10) for n in names])}
    out = {}
    for label, wid in made.items():
        x = tree.worlds[wid].data("returns")[list(names)].to_numpy()
        r = x.mean(axis=1)
        out[label] = {"world_id": wid, "volatility": r.std() * np.sqrt(252), **tails.historical(r, LEVEL)}
    return out


def main() -> None:
    if OUT.exists():
        raise SystemExit(f"{OUT} is already written")
    panel = load_panel()
    names = tuple(spec.INDUSTRIES)
    simple, market = np.expm1(panel.industries), np.expm1(panel.market)
    r = simple.mean(axis=1)
    w = np.full(len(names), 1 / len(names))
    recent = slice(-RECENT, None)
    joint = portfolio.copula(simple[recent])
    ends = {k: (panel.dates >= a) & (panel.dates <= b) for k, (a, b) in EPISODES.items()}
    report = {
        "schema": "risk-depth/1", "status": "EXAMPLE_PORTFOLIO", "portfolio": "equal weights in ten industries, rebalanced daily",
        "industries": names, "data": panel.provenance, "var_level": LEVEL, "recent_days": RECENT,
        "tails": {"recent": tails.historical(r[recent], LEVEL), "all_history": tails.historical(r, LEVEL),
                  "extreme_value_99_9": tails.extreme_value(r, 0.999)},
        "backtest": backtest(r),
        "drawdown": portfolio.drawdown_probability(np.log1p(r), 250, (0.10, 0.20, 0.30), reps=20_000),
        "episodes": {k: {"total_return": float(np.prod(1 + r[m]) - 1), "max_drawdown": float(portfolio.max_drawdown(np.log1p(r[m]))),
                         "sessions": int(m.sum())} for k, m in ends.items()},
        "joint_tails": {k: joint[k] for k in ("nu", "delta_bic", "mean_tail_dependence", "tail_dependence", "n")}
        | {"all_history": {k: v for k, v in portfolio.copula(simple).items() if k in ("nu", "delta_bic", "mean_tail_dependence", "n")}},
        "factors": {k: v for k, v in portfolio.factor_split(simple[recent], w, market[recent]).items() if k != "variance"},
        "forks": forks(panel.dates, simple, names),
        "liquidity": portfolio.liquidity_cost(1.0, None, None, float(r[recent].std())),
        "claim_flags": {"forecasts_returns": False, "advice": False, "covers_user_holdings": False},
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("x", encoding="utf-8", newline="\n") as fh:
        json.dump(plain(report), fh, indent=1, sort_keys=True, allow_nan=False)
        fh.write("\n")
    print(json.dumps(plain({k: v for k, v in report.items() if k not in ("data", "industries")})))


if __name__ == "__main__":
    main()
