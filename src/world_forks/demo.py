"""The seeded SYNTHETIC base world and two example theses used by the U8 demo tree and API.

Nothing here is market data. Prices are seeded GBM paths, the policy rate is a stepped series
and oil is a seeded random walk; every output built from them is labelled SYNTHETIC.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.world.market_world import MarketWorld

from .forks import ThesisResult


def _finite(*xs: float) -> bool:
    return all(np.isfinite(x) for x in xs)

AS_OF = "2025-11-28T23:59:59Z"
SEED = 20251128


def base_world() -> MarketWorld:
    rng = np.random.default_rng(SEED)
    days = pd.bdate_range("2025-01-02", "2025-12-05")  # rows after AS_OF exist and stay invisible
    stamp = [d.strftime("%Y-%m-%dT21:00:00Z") for d in days]
    prices = {"observed_at": stamp, "available_from": stamp}
    for ticker, drift, start in (("NVDA", 0.0016, 135.0), ("AMD", 0.0004, 125.0), ("TSM", 0.0009, 190.0)):
        r = rng.normal(drift, 0.022, len(days))
        prices[ticker] = np.round(start * np.exp(np.cumsum(r)), 4)
    month_ends = pd.date_range("2025-01-31", "2025-11-30", freq="ME")
    rate_stamp = [d.strftime("%Y-%m-%dT20:00:00Z") for d in month_ends]
    rates = pd.DataFrame({"observed_at": rate_stamp, "available_from": rate_stamp,
                          "fed_funds": [4.33] * 8 + [4.08, 3.83, 3.83]})
    oil = pd.DataFrame({"observed_at": stamp, "available_from": stamp,
                        "wti": np.round(72 * np.exp(np.cumsum(rng.normal(0, 0.018, len(days)))), 3)})
    return (MarketWorld(as_of=AS_OF, seed=SEED, name="synthetic-base")
            .with_dataset("prices", pd.DataFrame(prices))
            .with_dataset("rates", rates)
            .with_dataset("commodities", oil))


def semis_momentum(world: MarketWorld) -> ThesisResult:
    """ACCEPT when NVDA's 21-session return is positive and beats AMD's."""
    p = world.data("prices")
    if len(p) < 22:
        return ThesisResult("ABSTAIN", {}, "fewer than 22 visible sessions")
    nvda = float(p["NVDA"].iloc[-1] / p["NVDA"].iloc[-22] - 1)
    amd = float(p["AMD"].iloc[-1] / p["AMD"].iloc[-22] - 1)
    if not _finite(nvda, amd):
        return ThesisResult("ABSTAIN", {}, "a needed NVDA or AMD price is missing")
    ok = nvda > 0 and nvda > amd
    return ThesisResult("ACCEPT" if ok else "REJECT", {"nvda_21d": round(nvda, 6), "amd_21d": round(amd, 6)},
                        "NVDA 21-session return positive and above AMD's" if ok else "condition not met")


def easing_regime(world: MarketWorld) -> ThesisResult:
    """ACCEPT when the latest visible policy rate is below 3.5% and oil is below its 60-session mean."""
    rates, wti = world.data("rates")["fed_funds"], world.data("commodities")["wti"]
    if len(rates) < 1 or len(wti) < 60:
        return ThesisResult("ABSTAIN", {}, "no visible policy rate, or fewer than 60 visible oil sessions")
    rate = float(rates.iloc[-1])
    oil_rel = float(wti.iloc[-1] / wti.iloc[-60:].mean(skipna=False) - 1)
    if not _finite(rate, oil_rel):
        return ThesisResult("ABSTAIN", {}, "a needed policy rate or oil price is missing")
    ok = rate < 3.5 and oil_rel < 0
    return ThesisResult("ACCEPT" if ok else "REJECT", {"fed_funds": round(rate, 6), "wti_vs_60d_mean": round(oil_rel, 6)},
                        "rate below 3.5% and oil below its 60-session mean" if ok else "condition not met")


THESES = {"semis_momentum": semis_momentum, "easing_regime": easing_regime}
