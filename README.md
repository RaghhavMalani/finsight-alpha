# FinSight Forge

**A research system that tries to prove its own findings wrong, and shows what is left.**

Most backtests look good because many were tried and one was kept. Forge counts every try, seals its predictions before the outcome is known, rebuilds its numbers from frozen files, and publishes what failed next to what held up.

[Live demo](https://finsight-alpha-web.vercel.app) (recorded results, no login) · [3-minute video](docs/demo/finsight-forge-demo.mp4) · [Results](#results-so-far) · [Limits](#limits)

## Check it yourself

You need a current Python 3.11 or 3.12. Everything below runs offline, without an account or a key.

```bash
git clone https://github.com/RaghhavMalani/finsight-alpha && cd finsight-alpha
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e ".[research]" -c constraints.txt
python -m finsight verify
```

`verify` takes about half a minute. It checks the results, the numbers on the web pages, the recorded inputs and the code against recorded hashes, works out the tournament's selections, corrections and verdicts again, rebuilds the synthetic worlds and the prediction ledger byte for byte, and compares the web pages with the results, except for a few charts drawn from prices. It also tests the grader on 40 strategies without skill, which it must refuse, and on a planted edge, which it must pass. It does not refit the models, because the licensed prices and the loss of each forecast are not published.

## Grade your own backtest

```bash
python -m finsight grade trials.csv
```

The file has one column of returns for each version you tried, the bad ones too. The example file holds 40 strategies with no skill. The seed was chosen so that the best one looks convincing alone:

```
rule_05  (highest Sharpe ratio in the file; 504 periods, 40 tried)

  Typical move, per period              0.98%
  Sharpe ratio, per year                2.10
  Best of 40 by luck alone, per year    1.55
  One-sided p if it were the only try   0.0026

  fail          multiple testing: 1 - deflated Sharpe = 0.216786, N = 40; mean return p 0.104178 after Bonferroni, N = 40

REJECTED: at least one check failed.
```

The grader is strict, and [its error rates are measured](docs/u17-front-door.md#how-often-the-grader-is-wrong). It refused all 200 searches without an edge. With 40 tries and five years of daily returns it also refused a real edge 95 times in 100 at a Sharpe ratio of 1, and 37 times in 100 at a ratio of 2. So REJECTED means "not shown", not "no edge".

## Watch a live strategy

```bash
python -m finsight watch live.csv --worst-loss 0.10
```

Look every day for ten years, and the usual 5% test calls a strategy without any edge real 41% of the time. [This one](docs/u18-watch.md) does so 3% of the time, however often you look and whenever you stop. It also tells you when a strategy earns less than it promised. It needs patience: in simulations a true Sharpe ratio of 2 took 1.7 years to show in half of all cases, and a ratio of 1 took about six.

## Results so far

None of these is evidence that a strategy makes money. Every such claim flag in the repository is false, and a check fails if one is turned on.

| Question | Answer | Status |
| --- | --- | --- |
| Can eight model families forecast 20-day volatility better than persistence? | **US: barely.** Corrected p = 0.0498 against a limit of 0.05, and a second US series disagreed. **India: no evidence.** | [Exploratory](docs/dynamics-d0-5-results.md). 16 [predictions](docs/u9-outcome-ledger.md) are sealed for data up to the end of 2027 |
| Does a Heston model describe US returns better than a normal curve? | Yes, slightly (corrected p = 0.019), but 5 falls out of 412 forecasts supply most of the gain | [Exploratory](docs/dynamics-d1-results.md) |
| Do jump models, an Ising early-warning signal, or information flow between industries help? | No. None of the 90 links between industries survived correction | [Exploratory](docs/dynamics-d1-results.md) |
| Does the best equation-finding recipe for the US market, refitted to other industries, forecast better there? | No. All 9 were rejected | [Exploratory](docs/dynamics-d1-results.md) |
| How bad is a bad day for ten US industries, held equally? | By a fitted estimate, one day in a thousand loses at least 6.3%. The textbook normal forecast was broken 300 times where 206 were expected | [Example, not advice](docs/u14-risk-depth.md) |
| Can a router learned from logs choose an agent's next experiment? | No. It solved 0 of 12 tasks, though the usual offline estimate said it would do well | [Not used](docs/u13-router.md) |

## What is inside

| Part | What it does |
| --- | --- |
| [Verifier network](docs/u7-verifier-network.md) | Eight statistical checks that read a ledger of everything tried, so a claim cannot leave out its failures |
| [Look-ahead probe](docs/lookahead-probe.md) | Scrambles the future and reruns your function. If a repeatable answer moves by more than rounding, the function reads ahead, and the probe shows which future rows it found being read |
| [World forks](docs/u8-world-forks.md) | Change one assumption, rerun the thesis, and see whether the decision survives. Then search a grid for the smallest change that breaks it |
| [Tail risk](docs/u14-risk-depth.md) | One-in-forty-day loss forecasts, tested against what happened, and the odds of rarer losses and deep drawdowns, which are not |
| [Outcome ledger](docs/u9-outcome-ledger.md) | Predictions in a hash chain, recorded before the outcome and scored with proper rules |
| [Point-in-time data](docs/V2_TRUTH_FOUNDATION.md) | Every row has the time it became knowable. Later rows are hidden, and a missing value is never zero |
| [MCP server](docs/u11-mcp.md) | Lets an AI agent freeze worlds, run experiments and check claims. It cannot trade or write files |
| [Live feeds](docs/q2-live-spine.md) | Streams with source, licence and delay on each item. A feed without a key says so |

## Run the app

Node.js 22 is needed as well.

```bash
cd frontend-v2 && npm ci && cd ..
python -m finsight live              # API, feeds and web app; Ctrl+C stops all of it
python -m finsight live --offline    # replay recorded days instead
```

The API alone: `uvicorn backend.main:app`, with its reference at `/docs`. Keys are optional and come only from the environment ([.env.example](.env.example)). To deploy it, see the [runbook](docs/PROD_RUNBOOK.md).

## Limits

- **Daily data only.** There are no bid-ask spreads, order books or traded volumes, so costs and market impact are not measured.
- **Public history.** Its authors had seen the past before they wrote the tests. Only the sealed predictions escape this, and none is due yet.
- **The ledger trusts what it is told.** It cannot see tries you leave out, or look-ahead inside your signal.
- **No outside review.** No external party has audited the statistics or the security.
- **Not a broker, and not investment advice.**

## How the work is done

Each question is written down and frozen before it is run. Frozen evidence never changes: a correction is a new version beside the old one. Every pull request gets an adversarial review, and the tests include sabotage cases that must fail. CI runs all of it on the [pinned versions](constraints.txt).

```bash
pip install -e . -r requirements-test.txt -c constraints.txt
pytest -q -n auto --dist loadfile --ignore=tests/risk_manager && pytest -q tests/risk_manager
```

More: [earlier research and architecture](docs/project-history.md) · [ideas](docs/ideas.md) · [agent evaluation protocol](docs/AGENT_EVALUATION_PROTOCOL.md) · [third-party notices](THIRD_PARTY_NOTICES.md)

## Licence

The code and documentation are under the [Apache License 2.0](LICENSE), so you may use, change and sell them, also inside a company, as long as you keep its notices and mark the files you change. Parts by other authors keep their own licences, listed in the [third-party notices](THIRD_PARTY_NOTICES.md). Market data is not covered: it stays under the terms of its sources.
