# U14: how bad can it get, and how sure is that number?

`src/risk_depth/` measures the tail risk of a portfolio. Where the data cannot support a number, the
answer is missing, never zero.

| Question | Method | When there is no answer |
| --- | --- | --- |
| What is a bad day? | VaR and expected shortfall from past returns | Fewer than 10 losses beyond the cut |
| What about a day worse than any in the sample? | A generalised Pareto tail with a 95% profile interval for its shape | Fewer than 50 exceedances; no shortfall if its mean may not exist |
| Was the forecast right? | Kupiec (how often), Christoffersen (do breaks cluster), Acerbi–Székely (how often and how large, together) | Too few breaks to judge |
| How deep could a loss run? | Drawdown probability by block bootstrap | Less than ten blocks of history |
| Do things crash together? | Gaussian against Student t copula | |
| What drives it? | Variance split by factor, the rest, and each holding | |
| What if? | The same numbers re-measured in forked worlds (U8) | |
| What would selling cost? | Half the spread plus square-root impact | No spread, volume or volatility: no estimate |
| What spreads? | Losses passed along a network, each node losing at most everything | |

## The example

`eval/risk_depth/report.json` describes equal weights in ten French industry portfolios, 1990 to 2026.
It is nobody's portfolio and not advice. Only derived numbers are published, never the returns.

**The textbook forecast is too low.** One-day 97.5% VaR over the same 8,232 days:

| Forecast | Breaks (206 expected) | Coverage p | Clustering p | Shortfall p |
| --- | ---: | ---: | ---: | ---: |
| Normal, moving volatility | 300 | < 0.0001 | 0.041 | 0.0002 |
| Last 1,000 days | 230 | 0.093 | < 0.0001 | 0.002 |
| Past shocks at today's volatility | 203 | 0.84 | 0.0002 | 0.49 |

The third gets the number and size of breaks right. Its breaks still cluster, so after one bad day
another is likelier than it says.

- **One day in a thousand:** a loss of 6.3%, and 8.6% on average beyond that. The tail shape is 0.23
  (0.13 to 0.36). That interval treats days as independent; crises cluster, so the truth is less certain.
- **A year ahead:** a 16% chance of a drawdown of at least 20%, and 5% of at least 30%, if the future
  is made of months like the past ones. The 2007–09 crisis took 53%.
- **Crashing together:** when one industry crashes, the fitted t copula puts the chance that any one named
  other does too at 30% over the full history and 11% over the last 1,000 days, averaged over pairs.
  These are limits of a fitted model for the most extreme days, not counted frequencies. In the same limit a Gaussian copula gives zero.
- **What drives it:** over the last 1,000 days, the market explains 86% of the variance.
- **Liquidity is not measured.** The French files carry no spread or volume.

Change over time matters more than these decimals: the same calculation gives a dependence three times
higher on one window than on the other.

## Where it shows

The Risk workspace has a **Tail risk** tab. It reads a SHA-pinned copy of the report
(`scripts/export_risk_depth_view.py`) and says at the top that this is an example portfolio.

Contagion has a model and tests but no result. It needs a real network, and the D3 test of information
flow between these industries found none.

## The Risk state no longer fills up

The 1 MiB limit was not the real clock. Each Issue copied every source record behind it, up to a limit
of 100, and the fastest grew from 6 to 19 in 13 days. Each record's list of evidence ids had no limit.

`src/risk_manager/retention.py` now keeps the newest 30 records of an Issue, and the newest 30 ids of a
record. Nothing is lost: the sealed Data issues artifact that the Issue cites still holds them all.
`scripts/risk_archive.py` checks this on every state. A record may be missing only if a full Issue of
its source and kind is short by it and kept only newer ones, and the counts must match. Changing or duplicating a record is refused, and so is
dropping the wrong one, with one gap: if two full Issues of one source cover overlapping dates, a swap between
them can pass. No source has two today.
