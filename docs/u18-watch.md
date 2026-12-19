# U18 · Watch a live strategy, and look as often as you like

```bash
python -m finsight watch live.csv --worst-loss 0.10
python -m finsight watch live.csv --worst-loss 0.10 --promised 0.15 --best-gain 0.10
```

**The problem.** An ordinary test allows one look, planned in advance. A trading desk looks every day. Looked at daily for ten years, the usual 5% test calls a strategy without any edge real 41% of the time.

**The answer.** A bet against luck. It starts at 1 and each day stakes a part of itself on the strategy, choosing how much from earlier days only. If no day has a positive expected return, the bet cannot grow on average. So the chance that it ever reaches 20 is at most 1 in 20, however often you look and whenever you stop (Ville's inequality). This is an *e-process*: known in statistics, rare in trading tools.

A second bet runs the other way: that the strategy earns less than the compound yearly return it promised. It bets on the logs of the returns, because their average is exactly what compounds.

| Verdict | Meaning | Exit code |
| --- | --- | ---: |
| `EDGE_SHOWN` | The first bet has reached its mark | 0 |
| `BELOW_PROMISE` | The second one has. It wins if both have | 1 |
| `KEEP_WATCHING` | Neither has. This is not evidence that there is no edge | 3 |
| | The file or the options cannot be used | 2 |

## Measured

Simulated daily returns with 1% volatility over ten years, with `--worst-loss 0.10`. 1,000 runs for the first row, 300 for the others.

| True Sharpe ratio, per year | Shows an edge within 10 years | Middle wait, when it does |
| ---: | ---: | ---: |
| 0 | 3.0% | |
| 0, with fat tails and clustered volatility | 2.7% | |
| 1 | 71% | 4.8 years |
| 1.5 | 96% | 2.8 years |
| 2 | 100% | 1.7 years |
| 3 | 100% | 1.1 years |

The second bet, for a strategy that promised what a ratio of 2 compounds to (36% a year at this volatility). 1,000 runs for the first three rows, 300 for the others.

| The truth | Called below its promise within 10 years | Middle wait |
| --- | ---: | ---: |
| It keeps the promise | 1.2% | |
| It keeps it, with fat tails and clustered volatility | 2.1% | |
| It keeps it, and volatility halves after five years | 2.3% | |
| A ratio of 1 | 69% | 4.3 years |
| No edge | 99.7% | 1.9 years |
| It keeps it for two years, then has no edge | 98% | 3.1 years after it died |

**The waits are long.** Even the ideal bet has a median wait of about 4.5 / S² years for a true ratio of S. The price of looking whenever you like is real: for a ratio of 1, a single look planned in advance has the same 71% chance after about five years that this bet has after ten. If you can commit to one date, do that instead, as D0.5 does.

## What you must get right

- **The worst loss is a promise.** The guarantee holds only if no period *could* lose more, not merely if none has yet. A strategy that earns pennies and hides a rare crash can reach the mark before its first crash. If a declared limit is passed, the command refuses to answer. A tighter limit finds an edge sooner.
- **"No edge" means none on any day, given the days before it.** Returns with momentum can have an average of zero and still an expected gain after a good day. The bet can find that: with a daily autocorrelation of 0.3 it did so in 12% of runs. In the same way, the second bet asks whether the promise holds day by day, not only on average.
- **Only returns since the rule was fixed.** Returns used to choose the rule belong in `finsight grade`.
- **After costs, and above cash.** The bet cannot see what you leave out.
- **Count what you watch.** With `--watched 10`, the mark moves from 20 to 200, so that ten strategies share one 5% limit.
- **A mark once reached stays reached.** The output also shows the evidence now, which can be far lower if the edge has gone since. The second bet is the one to ask about that.

It must not be used to change the label of D0.5. That question has its own registered test, with one look.
