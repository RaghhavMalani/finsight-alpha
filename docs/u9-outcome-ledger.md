# U9 · Outcome Ledger

`src/outcome_ledger/` records predictions before the fact, resolves them when their outcome is published, and scores them with proper rules. The page is `/learn`, inside F4 Forge.

## The record

- **Append-only and hash-chained** (`store.py`). Each JSONL line names the hash of the line before it. A prediction is one event; its resolution is another, later event.
- **Opening a ledger checks it.** It recomputes every hash, every prediction id and every score, so re-hashing the file after editing a score does not help. A broken or torn ledger is refused, never repaired.
- **No hindsight.** A prediction must be recorded before its target time, and cannot be resolved before it. Times only move forward along the chain, so a late entry cannot be slipped in behind an outcome. An imported prediction carries its import time, its first recording and the head of the ledger it came from. After its target time it is accepted only from the committed seed.
- **One writer.** The live spine locks its folder. As a safety net, a store refuses to write if its file changed size underneath it. After a failed write it stops until the file is opened again, so nothing is written twice.
- **Missing is not a miss.** A prediction with no outcome stays pending with a reason. A resolution without a usable value is refused.
- **What the chain cannot show.** It cannot tell that its newest lines were cut off, or that the whole file was rebuilt. It trusts the clock of the program that writes to it, within the order of the chain. The committed seed is the pinned reference for its 16 predictions.

A prediction holds its claim, `issued_at`, `valid_at`, forecast, target source, world hash, evidence references (path, SHA-256, pointer), model, agent architecture, tool, data source and run id. An absent field is null.

| Forecast | Outcome | Scores |
|---|---|---|
| probability | occurred or not | Brier, log (clipped at 1e-12 and flagged) |
| quantiles | value | mean pinball, outside the lowest or highest level |
| interval | value | covered, width |
| label | label | hit; Brier and log only if a probability was declared |

`reliability()` groups by model, agent, tool or source. It gives counts, mean scores, a ten-bin calibration curve with Wilson 95% intervals, and interval coverage. A group with nothing resolved has null scores. The Wilson interval assumes independent predictions, so it is too narrow when they share a window, as the D0.5 ones do.

## The seed: 16 D0.5 predictions

`eval/outcome_ledger/seed.jsonl`, built by `scripts/build_outcome_ledger_seed.py`.

- Per series (US, India): the published verdict, and for each of seven finalists whether its mean QLIKE is below the benchmark's.
- Each carries the published holdout result forward. All are labelled EXPLORATORY. D0.5 itself is unchanged.
- **No probability.** The registration of 1 December 2026 declared models, metrics and dates, but no probability. None was invented, so these score hit or miss.
- **Dated honestly.** `issued_at` is 18 December 2026, when these statements were written, not the registration date. The prospective window opened on 30 November. No loss in it has been computed.
- **They are not 16 independent tests.** The seven models of a series share the same returns, so their hits will come and go together.
- Research OS has no committed forecast with a target time, so nothing was seeded from it.

## Resolving

`resolver.py` asks the named source once the target time has passed. The D0.5 source reads `eval/dynamics_d05_prospective/report.json`, which does not exist yet. It accepts a report only if it names this registration and its vintage reaches 2027-12-31. A loss that is not a number, an unknown verdict or an unreadable or future date leaves the prediction pending. The registration asks for the first file that qualifies; the resolver cannot tell whether an earlier one existed, so it records which it used. Expected dates are about February 2028 for the US and not before late 2028 for India.

In the live spine, the ledger sits at `<live store>/outcomes/ledger.jsonl`. It imports the seed, then resolves at start and every six hours. Its state is in `/live/health`. If the ledger is broken, that is reported, the API answers 503 instead of falling back to the seed, and the spine keeps running.

## Reading it

- `GET /outcomes/ledger` and `GET /outcomes/reliability?by=model`. There is no write route.
- `/learn` draws from `eval/outcome_ledger/learn-view.json`, pinned by SHA-256. Its lower panel is a seeded ledger labelled SYNTHETIC, which shows a calibrated forecaster, an overconfident one, intervals that are too narrow, and one that names outcomes without a probability, as the seed does. Synthetic and real predictions are never scored together. The page is static: live resolutions appear in the API, not here.

## Not done

- Nothing issues new predictions automatically yet. The candidates are the Risk engine's one-day loss quantiles, which resolve daily.
- Verifier-network verdicts are not recorded here.
