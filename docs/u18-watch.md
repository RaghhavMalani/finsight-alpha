# U18 · Watch a live strategy, and look as often as you like

```bash
python -m finsight watch live.csv --worst-loss 0.10
python -m finsight watch live.csv --worst-loss 0.10 --expected-sharpe 2 --best-gain 0.10
```

**The problem.** An ordinary test allows one look, planned in advance. A trading desk looks every day. Looked at daily for ten years, the usual 5% test calls a strategy without any edge real 41% of the time.

**The answer.** A bet against luck. It starts at 1 and each day stakes a part of itself on the strategy, choosing how much from earlier days only. Without an edge, no way of betting makes the stake grow on average. So the chance that it ever reaches 20 is at most 1 in 20, however often you look and whenever you stop (Ville's inequality). This is an *e-process*: known in statistics, rare in trading tools.

A second bet runs the other way: that the strategy earns less than the Sharpe ratio it promised.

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

| Promised a ratio of 2, and the truth is | Called below its promise | Middle wait |
| --- | ---: | ---: |
| 2 | 2.3% | |
| 2, with fat tails and clustered volatility | 2.7% | |
| 1 | 72% | 4.5 years |
| 0 | 99.7% | 1.9 years |
| 2 for two years, then 0 | 99% | 2.9 years after it died |

**These waits are long, and that is the point.** Even a perfectly sized bet on a true ratio of S needs about 6 / S² years. No honest daily test of returns alone is much faster. A tool that promises an answer in a month is measuring something else.

## What you must get right

- **The worst loss is a promise.** The guarantee holds only if no period can lose more. If one does, the command refuses to answer. Declare the limit before you start. A tighter one finds an edge sooner.
- **Only returns since the rule was fixed.** Returns used to choose the rule belong in `finsight grade`.
- **Returns after costs.** The bet cannot see costs you leave out.
- **Count what you watch.** With `--watched 10`, the mark moves from 20 to 200, so that ten strategies share one 5% limit.
- **The second bet is approximate.** It turns the promised ratio into a daily return with the spread of past days. If volatility falls for good, the target stays too high for a while and the bet can win wrongly. The first bet has no such gap.

It must not be used to change the label of D0.5. That question has its own registered test, with one look.
