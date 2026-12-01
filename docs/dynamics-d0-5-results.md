# Dynamics D0.5: results (stage 2, frozen as `dynamics-d0.5`)

This is the evidence record for the preregistered D0.5 Theory Tournament. The protocol is `docs/dynamics-d0-5-preregistration.md` (sealed; `preregistration_sha256` `2669a508691add9d4a9ace702aa8b9f4f81d6a876aa633b468aa6b01a27877f5`, `seal_sha256` `3c2fe775a98fdce2f065631224c02064e719e3da0616ab14f7507387e556dd9d`). Every number below is read from the committed JSON under `eval/dynamics_d05/`, except the development test-origin dates, which come from the preregistration's split table, and the Monte Carlo error estimate in the caveats. `scripts/verify_dynamics_d0_5.py` recomputes the selections, labels, Holm adjustment and verdicts from those files.

Nothing here is a trading signal, an alpha claim or investment advice. Every claim flag is false.

## What was run

| Item | `us_market` (US market factor, SPY proxy) | `in_market` (IIMA India market factor, NIFTY 50 proxy) |
| --- | --- | --- |
| Sealed sample | 2000-01-03 → 2026-09-30 | 2000-01-03 → 2025-12-31 |
| Development test origins | 2006-01-09 → 2024-07-23, 8 folds, 4,665 pooled origins | 2006-01-06 → 2023-10-16, 8 folds, 4,405 pooled origins |
| Holdout-model fit | all development origins, 2001-01-02 → 2024-07-23 (5,925 origins); no return after 2024-08-20 | all development origins, 2001-01-03 → 2023-10-16 (5,665 origins); no return after 2023-11-13 |
| Holdout origins | 2024-08-28 → 2026-09-01 (504) | 2023-11-22 → 2025-12-02 (504) |

- **Development** (`eval/dynamics_d05/development-*.json`): 21 configurations per series, walk-forward with purge 20 and embargo 5. Every fit succeeded; there is no `FIT_FAILED` row on either series.
- **Holdout opening**: the marker `eval/dynamics_d05/holdout-opened.json` (opened 2026-12-01T06:49:54Z) binds the preregistration and seal hashes. It was committed in `ac1228f` together with the development results, and reached `main` when PR #54 merged (`c6b091b`).
- **Holdout**: one pass, after the marker was on `origin/main` (each holdout file records `cleared.marker_on = ["origin/main"]`). It wrote `holdout-us_market.json`, `holdout-in_market.json`, `holdout-report.json` and updated `ledger-published.json`.
- Decisive tests use bootstrap block 60, 10,000 reps, MCS seed 50502 and SPA seed 50503, as preregistered.

## Development selections

Each family's finalist is its lowest pooled development-QLIKE configuration. The last column per series counts the 8 development folds in which the finalist's mean QLIKE beat the benchmark (`naive[window=20]`).

| Family | `us_market` finalist | dev QLIKE | folds beating benchmark | `in_market` finalist | dev QLIKE | folds beating benchmark |
| --- | --- | ---: | ---: | --- | ---: | ---: |
| garch | `garch[dist=normal]` | 0.3428 | 8/8 | `garch[dist=t]` | 0.3107 | 6/8 |
| har | `har[scale=level]` | 0.3556 | 8/8 | `har[scale=log]` | 0.3126 | 6/8 |
| hawkes | `hawkes[quantile=0.95]` | 0.3924 | 8/8 | `hawkes[quantile=0.9]` | 0.3615 | 4/8 |
| heston | `heston[proxy=ewma94]` | 0.3638 | 8/8 | `heston[proxy=ewma94]` | 0.3327 | 6/8 |
| lightgbm | `lightgbm[n_estimators=200,num_leaves=7]` | 0.4115 | 7/8 | `lightgbm[n_estimators=200,num_leaves=7]` | 0.3453 | 6/8 |
| naive | `naive[window=20]` | 0.5259 | 0/8 | `naive[window=20]` | 0.3710 | 0/8 |
| ou | `ou[transform=log]` | 0.3737 | 8/8 | `ou[transform=log]` | 0.3180 | 6/8 |
| sindy | `sindy[degree=2,threshold=0.05]` | 0.3710 | 8/8 | `sindy[degree=3,threshold=0.05]` | 0.3221 | 6/8 |

The descriptive development tests over all 21 configurations (not decisive) gave an SPA consistent p of 0.2897 (`us_market`) and 0.2272 (`in_market`).

## Holdout

Rows are sorted by holdout QLIKE. Coverage is the empirical coverage of the nominal 80% interval, with its 90% stationary-bootstrap CI (block 60). The naive finalist is the benchmark itself.

### `us_market`

| Configuration | Role | QLIKE | RMSE (vol) | 80% coverage [90% CI] | MCS p (block 60) | In 90% MCS |
| --- | --- | ---: | ---: | --- | ---: | --- |
| `garch[dist=normal]` | garch | 0.3051 | 0.0805 | 0.599 [0.508, 0.681] | 1.0000 | yes |
| `sindy[degree=2,threshold=0.05]` | sindy | 0.3084 | 0.0832 | 0.617 [0.512, 0.712] | 0.9549 | yes |
| `ou[transform=log]` | ou | 0.3096 | 0.0783 | 0.597 [0.506, 0.681] | 0.9549 | yes |
| `har[scale=level]` | har | 0.3189 | 0.0797 | 0.669 [0.571, 0.754] | 0.8846 | yes |
| `lightgbm[n_estimators=200,num_leaves=7]` | lightgbm | 0.3255 | 0.0824 | 0.581 [0.423, 0.722] | 0.8846 | yes |
| `heston[proxy=ewma94]` | heston | 0.3368 | 0.0829 | 0.573 [0.417, 0.710] | 0.7968 | yes |
| `hawkes[quantile=0.95]` | hawkes | 0.3470 | 0.0799 | 0.615 [0.488, 0.736] | 0.1449 | yes |
| `naive[window=20]` | naive + benchmark | 0.4098 | 0.0892 | 0.550 [0.452, 0.639] | 0.0331 | no |

- Hansen SPA versus the benchmark: consistent p = 0.0249.
- SPA's per-model "better" flags are descriptive only. They are not in the N_hypotheses ledger and carry no multiplicity control. At 5% they flag `garch[dist=normal]`, `har[scale=level]`, `ou[transform=log]` and `sindy[degree=2,threshold=0.05]`.
- Holm-adjusted across the two series: SPA p = 0.0498, benchmark MCS p = 0.0662.
- Label: **`BEATS_PERSISTENCE`** (Holm SPA p < 0.05 and Holm benchmark MCS p < 0.10).
- Superior set (per-series 90% MCS, not Holm-adjusted): every finalist except the benchmark.

### `in_market`

| Configuration | Role | QLIKE | RMSE (vol) | 80% coverage [90% CI] | MCS p (block 60) | In 90% MCS |
| --- | --- | ---: | ---: | --- | ---: | --- |
| `lightgbm[n_estimators=200,num_leaves=7]` | lightgbm | 0.2963 | 0.0630 | 0.687 [0.587, 0.782] | 1.0000 | yes |
| `heston[proxy=ewma94]` | heston | 0.2987 | 0.0649 | 0.581 [0.456, 0.716] | 0.8959 | yes |
| `garch[dist=t]` | garch | 0.3098 | 0.0693 | 0.571 [0.438, 0.708] | 0.5669 | yes |
| `har[scale=log]` | har | 0.3209 | 0.0685 | 0.627 [0.490, 0.756] | 0.4490 | yes |
| `ou[transform=log]` | ou | 0.3274 | 0.0693 | 0.611 [0.460, 0.756] | 0.5590 | yes |
| `sindy[degree=3,threshold=0.05]` | sindy | 0.3323 | 0.0718 | 0.613 [0.460, 0.758] | 0.2782 | yes |
| `hawkes[quantile=0.9]` | hawkes | 0.3534 | 0.0725 | 0.635 [0.496, 0.772] | 0.0031 | no |
| `naive[window=20]` | naive + benchmark | 0.5203 | 0.0758 | 0.631 [0.454, 0.790] | 0.3003 | yes |

- Hansen SPA versus the benchmark: consistent p = 0.0708. No model is flagged better at 5%.
- Holm-adjusted across the two series: SPA p = 0.0708, benchmark MCS p = 0.3003.
- Label: **`NO_EVIDENCE_BEYOND_PERSISTENCE`**.
- Superior set (per-series 90% MCS, not Holm-adjusted): every finalist except `hawkes[quantile=0.9]`. The benchmark stays in the set.
- The `sindy[degree=3,threshold=0.05]` finalist is effectively a linear AR(1) model, as the preregistration requires it to be reported: no nonlinear term survives thresholding. In the stored fit its persistence equals that of `ou[transform=log]` (0.640916). It is not evidence for nonlinear dynamics.

The benchmark has the highest holdout QLIKE on both series. On `in_market` that gap is not statistically separated at the preregistered block: the benchmark stays in the MCS and SPA does not reject.

### Overall

| Series | Label |
| --- | --- |
| `us_market` | `BEATS_PERSISTENCE` |
| `in_market` | `NO_EVIDENCE_BEYOND_PERSISTENCE` |
| General (published scope) | **`SERIES_SPECIFIC`** |

`SERIES_SPECIFIC` means `BEATS_PERSISTENCE` holds on one of the two published series, not both. There is no general claim.

**All three verdicts are labelled exploratory.** The runs did not limit BLAS to one thread as preregistered (deviation 2 below), and the GARCH finalist in every decisive test is not bit-reproducible under multithreading.

## Robustness

### Bootstrap block sensitivity (reported, never decisive)

| Series | Test | Block 20 | Block 60 (decisive) | Block 120 |
| --- | --- | ---: | ---: | ---: |
| `us_market` | SPA consistent p | 0.0599 | 0.0249 | 0.0068 |
| `us_market` | benchmark MCS p | 0.1712 | 0.0331 | 0.0060 |
| `in_market` | SPA consistent p | 0.0395 | 0.0708 | 0.0599 |
| `in_market` | benchmark MCS p | 0.2187 | 0.3003 | 0.2700 |

- **`us_market`**: the `BEATS_PERSISTENCE` label holds at the preregistered block 60 and at block 120. It does **not** hold at block 20: the SPA p is 0.0599, and the MCS keeps the naive benchmark (MCS at block 20 excludes nothing). At block 120 the MCS also excludes `hawkes[quantile=0.95]`.
- **`in_market`**: at block 20 the raw SPA p is 0.0395, which would reject at 5% before the Holm step (Holm across the two block-20 SPA p-values gives 0.079 for both series). At blocks 60 and 120 SPA does not reject. The benchmark stays in the MCS at every block.
- Under the preregistered Holm rule, the `in_market` label is `NO_EVIDENCE_BEYOND_PERSISTENCE` at all three blocks. Only the raw, unadjusted SPA p rejects, and only at block 20. The `us_market` label is the block-fragile one: it fails at block 20.
- The preregistered block-60 result is the one reported. The block was fixed in advance and is not changed after seeing these numbers.

### Calibration

Every finalist and the benchmark is `MISCALIBRATED` at the nominal 80% interval on both series: no 90% CI contains 0.80. All intervals under-cover.

- `us_market`: empirical coverage from 0.550 (benchmark) to 0.669 (`har[scale=level]`).
- `in_market`: empirical coverage from 0.571 (`garch[dist=t]`) to 0.687 (`lightgbm[n_estimators=200,num_leaves=7]`). The benchmark's CI upper bound is 0.790.

The interval quantiles come from about 12 independent windows per fold, which the preregistration disclosed as coarse.

### Stability labels (descriptive)

| Series | `STABLE` (≥ 6/8 folds) | `UNSTABLE` |
| --- | --- | --- |
| `us_market` | garch, har, hawkes, heston, lightgbm, ou, sindy | naive |
| `in_market` | garch, har, heston, lightgbm, ou, sindy | hawkes (4/8), naive |

- `STABLE` uses the same development folds that selected the finalist, so it is optimistic.
- `naive[window=20]` is both the naive finalist and the benchmark. It cannot beat itself in any fold, so it is `UNSTABLE` by construction. Its calibration label is also counted twice in the ledger (`finalist:naive` and `benchmark`).
- Six `in_market` finalists sit exactly at the 6/8 threshold.

### Theory versus HAR

`theory_vs_har` = **`UNSEPARATED`** on both series: the HAR finalist and at least one theory finalist are both in the 90% MCS. On `us_market` all four theory finalists are in it; on `in_market` the Hawkes finalist is the one model excluded.

## Caveats

- **Power.** 504 overlapping 20-session targets are about 25 independent windows per series. "No evidence" on `in_market` is a statement about this test's power, not proof that the models equal persistence.
- **Pseudo-out-of-sample.** The holdout is public history: the US window covers 2024-08 to 2026-09 and the India window 2023-11 to 2025-12. Nothing was tuned on it, but the choice of model families cannot be shown independent of that knowledge. The prospective evaluation below is the real test.
- **Margin and bootstrap noise.** The `us_market` Holm-adjusted SPA p is 0.0498, within 0.0002 of the 0.05 threshold. With 10,000 bootstrap reps, a p-value near 0.025 has a Monte Carlo standard error of about 0.0016, or about 0.003 after the Holm doubling. The margin is far smaller than that, so a different seed could plausibly have produced the other label. The seed was fixed in advance and is not changed.
- **Proxies and vintages.** Both series are labelled research proxies, not the ETFs or indices. Each source file is one revised research vintage; the chronological splits do not reconstruct historical vintages.
- **Multiplicity.** N_hypotheses = 370: 93 in the published scope (2 × 46 + 1, all recorded in `ledger-published.json`) and 277 in the local-only replication scope, which records them in its own ledger outside the repository. Holm controls only the two decisive verdicts; every other label is descriptive and unadjusted.

## Local-only replication

The replication ran on 2026-12-01, after this holdout report existed, with the same sealed code and procedure. Its inputs and results stay outside the repository. As preregistered, only whether its labels agree with the published labels is reported:

- **US market factor vs local-only SPY:** the labels **disagree**.
- **IIMA India market factor vs local-only NIFTY 50:** the labels **agree**.

The US result therefore did not replicate on the local-only ETF series. Together with the block-length sensitivity and the bootstrap-noise caveat above, it should be read as fragile.

## Prospective evaluation (registered, not scored)

`eval/dynamics_d05/prospective-registration.json` records, per published series, the eight finalists and the benchmark, their config ids, and their fitted parameters. The preregistration requires the parameters: the prospective models are the stage 2 finalists "with the parameters fitted at stage 2 and stored in the stage 2 artifact. There is no refit; only the state is filtered forward."

- **Registered.** 2026-12-01T10:29:07Z (`registered_at` in the registration file).
- **Fit.** The holdout-model fit: all development origins, returns up to the development boundary only, single-threaded BLAS (`blas_threads` = 1). No holdout origin is forecast and no loss is computed by the registration. Each fit was run twice and the parameter hashes matched.
- **Origins.** Every admissible origin dated after the 2026-11-29 capture, through 2027-11-30.
- **Scoring.** US: not before the first Kenneth R. French daily FF3 file whose last session is on or after 2027-12-31 (expected about 2028-02). India: not before the first IIMA daily file whose last session is on or after 2027-12-31 (expected vintage label 2027-12; not expected before late 2028). Same QLIKE, MCS/SPA at block 60 and Holm rules; its own ledger.
- **Recorded facts about the fitted finalists.** The `in_market` SINDy finalist reduced to a linear AR(1) (no nonlinear term survives STLSQ); the `us_market` SINDy finalist keeps one quadratic term. The Hawkes decay is 0.10025884372280375 on both series, which is exp(−2.3), the lower bound of the frozen D0.4 estimator's decay parameter.

## Deviations from the preregistration

1. **2026-12-01 — where the prospective parameters are stored.**
   - **What the preregistration says:** the prospective models use the parameters "stored in the stage 2 artifact".
   - **What happened:** the holdout run (`src/dynamics_d05/runner.py` `holdout`) did not save fitted parameters, and the sealed runner cannot be edited.
   - **Where they are now:** `eval/dynamics_d05/prospective-registration.json`, produced by `scripts/register_dynamics_d05_prospective.py`. That script is new and unsealed; it is covered by the freeze, not the seal. It calls the sealed contender code with the same inputs and training origins as the holdout-model fit in `run_fold`.
   - **What cannot be checked:** the holdout files store neither parameters nor forecasts, so equality with the in-run fit cannot be verified directly. Determinism was checked by fitting twice. Checking equality would mean computing holdout forecasts again, which the one-pass protocol forbids. The original holdout run used multithreaded BLAS, under which the GARCH fits are not bit-reproducible across processes (see deviation 2). Even the in-run GARCH parameters could therefore not be re-derived bit-for-bit.
   - **How the registration was made reproducible:** it is fitted with single-threaded BLAS. Two runs in separate processes produced byte-identical files. That check was run on 2026-12-01 and is not recorded in the committed artifacts. The prospective evaluation uses the stored parameters, not a refit.
   - **Affected comparison:** the prospective evaluation. As the preregistration's deviation rule requires, it is **labelled exploratory**, here and in the registration file's `deviations` field.
2. **2026-12-01 — BLAS threads during the development and holdout runs.**
   - **What the preregistration says:** the compute budget is "One thread" (also `spec.COMPUTE_BUDGET["threads"] = 1`).
   - **What happened:** the sealed runner set LightGBM's `n_jobs=1` but did not limit the BLAS thread pool. Both the development run and the one-time holdout run used the default multithreaded BLAS.
   - **Measured effect:** two runs of the same fits in separate processes under multithreaded BLAS gave bit-identical parameters for every contender except GARCH. GARCH parameters differed by about 1e-7 to 2e-5 relative, the largest being the Student-t `nu` of the `in_market` GARCH finalist. With single-threaded BLAS, the same fits were byte-identical. These measurements come from the prospective-registration fits, which use the holdout-model training window. They were not repeated on the development folds or on holdout forecasts, because that would mean scoring the holdout again.
   - **Assessment:**
     - A perturbation this small is not expected to change any reported QLIKE beyond the printed digits.
     - The bootstrap p-values are counts out of 10,000. The `us_market` Holm SPA p of 0.0498 is one count (raw 249 against a threshold of 250) from the other side of 0.05, so a change in a single bootstrap comparison could in principle flip that label. This cannot be ruled out without re-scoring the holdout, which the one-pass protocol forbids.
   - **Affected comparison:** every decisive test includes the GARCH finalist: both series' MCS and SPA, the Holm step, and so the general label. As the stop contract requires, **the stage 2 verdicts (`BEATS_PERSISTENCE` on `us_market`, `NO_EVIDENCE_BEYOND_PERSISTENCE` on `in_market`, and `SERIES_SPECIFIC`) are labelled exploratory.** They are reported exactly as computed.
   - **Prevention:** the prospective evaluation must run with single-threaded BLAS.

Departure from the stage 1 guide (`docs/u6-dynamics-d05.md`), not from the preregistration:

- **2026-12-01 — protected paths.** The guide said to add `eval/dynamics_d05` and `src/dynamics_d05` to the protected paths in the freeze PR. `scripts/research_archive.py` diffs `SHARED_PATHS` against a fixed baseline commit (`651df08`, 2026-10-09) in which these paths did not exist, so listing them there would count as a protected-evidence change and fail the audit. Protection is instead `eval/dynamics_d05/freeze.json`, verified by `scripts/verify_dynamics_d0_5.py` in the CI `frozen` shard. No comparison is affected.

Notes that are not deviations:

- The development results and the holdout marker reached `main` in the same commit (`ac1228f`). The holdout pass ran only after that commit was on `origin/main`.
- This document was written while the local-only replication was still running; its section above was filled in after the run finished.

## Freeze and verification

- `eval/dynamics_d05/freeze.json` (`scripts/freeze_dynamics_d0_5.py`) hashes every file under `eval/dynamics_d05` and `src/dynamics_d05`, the runner, the two seal scripts and the registration script, the preregistration, this document and the prospective registration, after CRLF → LF normalization.
- `scripts/verify_dynamics_d0_5.py` runs in the CI `frozen` shard without network or input data. It checks those hashes, the seal, the marker, the selections, the Holm-adjusted verdicts, the general rule, the ledger and the claim flags. `tests/test_dynamics_d05_freeze.py` tampers with a copy of the evidence and shows the verifier fails.
- The freeze and verify scripts are deliberately left out of the freeze, so the checker can be fixed without changing the evidence.

## Claim flags

`etf_level_claim`, `predictive_validity`, `economic_utility` and `causal_identification` are all **false**, in the seal, the holdout report, every verdict, the prospective registration and the freeze.
