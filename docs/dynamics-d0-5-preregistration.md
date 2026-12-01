# Dynamics D0.5 — Real-Market Theory Tournament (Preregistration)

## Preregistered scope

D0.5 is a one-shot, preregistered forecast comparison. Eight model families forecast 20-session realized volatility on two licensed daily return series. It is the first Dynamics round on real data. Every value below was fixed before any model was fitted to a real series, and before any real-data or development-data forecast, loss or target statistic existed. The only real-data steps taken so far are fetching the sources, hashing them, and counting sessions and first/last dates.

This document becomes binding when the commit that adds it, together with `eval/dynamics_d05/preregistration-seal.json`, reaches `main`. That merge is the public timestamp. The runner refuses every real-data stage, development included, until a fresh `git fetch` shows the same seal on `origin/main`.

| Frozen object | Value |
| --- | --- |
| Spec (`src/dynamics_d05/spec.py`, canonical hash) | `602954de0fcc90209bb897918171d22b85222a522f6439d93ae1ea5e9f6b9549` |
| Input manifest (`eval/dynamics_d05/input-manifest.json`) | `0e0af8f01ba4f04e26d43e5249e4befcb23163af91ab0e398f539082c48a07fa` |
| Seal | `eval/dynamics_d05/preregistration-seal.json` (details under "Seal scope") |
| Freeze target | `eval/dynamics_d05/`, tag `dynamics-d0.5`. `eval/dynamics` is not touched. |

`src/dynamics` is imported read-only (the Hawkes estimator and the OU likelihood). It is never edited.

## Data

### Published (primary) input set: registered licences only

The repo rule is: if the licence is unclear, the data stays local-only behind a visible badge and never enters a published artifact. A source counts as licensed here only if its dataset key is registered in `src/data/license_policy.py` `PUBLIC_RESEARCH_SOURCES`, which permits attributed derived publication. The published tournament uses two such series. Each is a labelled proxy and is never called the ETF or index.

| Series id | Label | Source file | Column(s) | Licence key |
| --- | --- | --- | --- | --- |
| `us_market` | US market factor (French), SPY proxy | `F-F_Research_Data_Factors_daily_CSV.zip` | `Mkt-RF` + `RF` | `ken-french:daily-factors` |
| `in_market` | India market factor (IIMA), NIFTY 50 proxy | IIMA `2025-12_FourFactors_and_Market_Returns_Daily_SurvivorshipBiasAdjusted.csv` | `MF` + `RF` | `iima:daily-factors` |

- **QQQ and IWM proxies are not published.** The French 10-industry HiTec portfolio (QQQ proxy) and the French ME Lo 30 size portfolio (IWM proxy) come from the same Data Library. Their dataset keys are not registered in the policy file, so their licence is treated as unclear. They are recorded under `dropped` in the manifest and run only in the local-only replication. If the owner confirms the Data Library terms, they can be promoted later as a new, separately versioned artifact. This preregistration is not changed by that.
- **Total returns.** `Mkt-RF + RF` and `MF + RF` add the risk-free rate back. All columns are in percent and are divided by 100. IIMA rows with a missing `RF` are not admitted (this affects 1993-10-01).
- **Window.** Sessions from 2000-01-01 to the last session in the sealed capture: 2026-09-30 for French (the 202609 CRSP vintage, 6,726 sessions) and 2025-12-31 for IIMA (6,466 sessions). A session is a row of the source file. No exchange calendar is substituted.
- **Point in time.** Captures use `CAPTURE_ONLY` clocks. Every observation has `observed_at` = its session date (UTC date-only) and `available_at` = `captured_at` (2026-11-29), enforced by the Data Organ helper `validate_observation`. Each file is one revised research vintage. Chronological splits do not reconstruct historical vintages, and every result says so.
- **Sealing.** The bytes live in the user data dir (`FINSIGHT_D05_DIR`, else `~/.finsight-forge/dynamics-d05/published`) and never in the repo. The manifest records URLs, capture SHA-256, capture time, a hash of the parsed series, session counts, and first and last dates. It contains no statistics. It refuses any published record that mentions yfinance or Yahoo, is flagged local-only, or lacks an `ACTIVE` `publish_derived` licence.

### Local-only replication set

Six series, stored under `~/.finsight-forge/dynamics-d05/local-only`. Each carries a badge naming its own source:

- Yahoo Finance SPY, QQQ, IWM and ^NSEI, via `src.data.providers.yfinance_provider`. Badge: "LOCAL-ONLY: Yahoo Finance via yfinance, licence unclear; never published or committed". ^NSEI starts in 2007-09.
- The French HiTec (QQQ proxy) and ME Lo 30 (IWM proxy) portfolios. Badge: "LOCAL-ONLY: Kenneth R. French Data Library (dataset key not registered), licence unverified; never published or committed".

They run through the identical pipeline only after the published holdout report exists. Their results never go inside the repo. Only "labels agree / disagree" may be mentioned publicly. They never change a published verdict or a claim flag.

### The holdout is public history

The holdout spans (below) cover periods whose volatility is publicly known: August 2024, the April 2025 tariff volatility shock, and, for the US, 2025–2026. The designers of this study lived through them. Nothing was tuned on these series, but the choice of model families cannot be proven independent of that knowledge. The holdout is therefore a pseudo-out-of-sample test, and is labelled as one. A truly prospective test is preregistered below.

## Target and features

- Daily log return: `r_t = ln(1 + R_t)`, where `R_t` is the simple daily total return in decimal.
- Target at origin `t`, after the close of session `t`: `RV_fwd(t) = sqrt( (252/20) · Σ_{i=1..20} r_{t+i}² )`. This is annualized volatility in decimal. It is not demeaned and is built from daily squared returns, not intraday data.
- Loss scale: `y_t = RV_fwd(t)²`, the annualized variance. Every contender forecasts `y_t`.
- Identity: `RV_fwd(t) = RV_trail(t+20; 20)`, where `RV_trail(t; w) = sqrt((252/w) Σ_{i=0..w-1} r_{t-i}²)`.
- Feature cutoff: a forecast at origin `t` uses `r_0..r_t` only. Tests scramble all later returns and confirm the forecast does not change.
- Admissible origins: `t ≥ 252` and `t + 20 ≤ last session`.

## Walk-forward scheme

| Item | Value |
| --- | --- |
| Horizon h | 20 sessions |
| Purge | 20 sessions (≥ h). Every training label window ends before the test block starts. |
| Embargo | 5 sessions on each side of a test block (training origin kept only if `s ≤ a − 26` or `s ≥ b + 26`) |
| Outer holdout | the most recent 504 admissible origins, opened once (see "Holdout protocol") |
| Development | the origins at or before `holdout_start − 26`; dev stages physically see no return after `holdout_start − 6` |
| Initial training span | the first 1,260 development origins (1,235 after purge and embargo) |
| Development folds | 8 contiguous, equal test blocks; expanding window; refit per fold |
| Holdout model | each finalist is refit once on all development origins, with parameters frozen and state filtered forward |

| Series | Dev folds (test origins) | Holdout origins | Holdout targets through |
| --- | --- | --- | --- |
| `us_market` | 2006-01-09 → 2024-07-23, 8 × 583–584 | 2024-08-28 → 2026-09-01 (504) | 2026-09-30 |
| `in_market` | 2006-01-06 → 2023-10-16, 8 × 550–551 | 2023-11-22 → 2025-12-02 (504) | 2025-12-31 |

These dates come from session indices only.

**Interval residuals.** In each fold the model is also fit on the training origins at or before `cal_start − 26`. It forecasts the last 252 training origins, and the 10% and 90% quantiles of `ln y − ln ŷ` give the nominal 80% interval `[ŷ·e^{q10}, ŷ·e^{q90}]`. Those 252 overlapping origins contain only about **12 independent 20-session windows**, so the interval quantiles are coarse by construction. This is disclosed with every interval.

## Contenders and grids

Every model × parameter × series combination is a hypothesis (21 configurations per series).

| Family (honest name) | Exact specification | Grid | Configs |
| --- | --- | --- | ---: |
| Naive persistence | `ŷ_t = RV_trail(t; w)²`. The benchmark is `w = 20`. | `w ∈ {5, 20, 60}` | 3 |
| HAR on daily squared returns (not intraday RV) | OLS of `y_t` on `[1, RV_d, RV_w(5), RV_m(22)]` (variance scale), or of `ln y_t` on their logs with Duan smearing; floor at half the minimum training `y` | `scale ∈ {level, log}` | 2 |
| GARCH(1,1) | `arch_model(100·r, mean="Zero", vol="GARCH", p=1, q=1)`, MLE; `ŷ_t = (252/20)·Σ_{k=1..20} σ²_{t+k|t} / 100²` (analytic) | `dist ∈ {normal, t}` | 2 |
| Heston/CIR integrated-variance mean | Under `dv = κ(θ−v)dt + ξ√v dW`, `E[mean variance over τ | v_t] = θ + (v_t − θ)w`, with `w = (1−e^{−κτ})/(κτ)` and τ = 20/252. `w` and θ come from WLS (weights `1/v`) of `y_t` on the proxy `v_t` over **all forward** 20-session transitions (one per training origin; HAC SE); κ inverts `w`. ξ does not enter the mean and is not estimated. The proxy is a noisy measure of `v`, so `w` is attenuated toward 0 (errors in variables). No option data are used. | `proxy ∈ {EWMA λ=0.94, RV_trail 22}` | 2 |
| Hawkes | Univariate exponential Hawkes on the sessions where `|r|` exceeds the training q-quantile, fitted with the frozen `src.dynamics.hawkes_identifiability.fit_exponential_hawkes`. The expected exceedance rate over the next 20 sessions maps to `ln y` by a training OLS line with smearing. | `q ∈ {0.90, 0.95}` | 2 |
| OU on 20-session-sampled trailing variance | `x_t = ln RV_trail(t;20)²` (or the level). Fitted on **all forward** pairs `(x_t, x_{t+20})` with `dt = 20` and the `src.dynamics.ou_theory` likelihood, used as a composite likelihood. For the log state, `x_{t+20} = ln y_t`, so the fitted 20-session transition density gives `ŷ = exp(m + v/2)` (or `m` for the level). | `transform ∈ {log, level}` | 2 |
| SINDy-selected sparse polynomial 20-session map; may reduce to a linear AR(1) | `pysindy==2.1.0` `DiscreteSINDy`, polynomial library, STLSQ, fitting `z_{t+20} = Θ(z_t)ξ` on **all forward** pairs of the standardized log trailing 20-session variance. One map step, clipped to the training range ± 0.5, with smearing. The thresholds are low enough to admit nonlinear terms when the data support them; when STLSQ removes them, the model is a linear AR(1) and is reported as such. | `degree ∈ {2, 3}` × `threshold ∈ {0.005, 0.05}` | 4 |
| Gradient-boosted trees | `lightgbm==4.7.0` on `ln y`. Features: log trailing variance over 1/5/22/60/120 sessions, `r_t`, log of the squared negative return, and the 5-session return sum. learning_rate 0.03, min_child_samples 50, deterministic, one thread, seed 50501. The smearing factor comes from 5 purged out-of-fold blocks. | `num_leaves ∈ {7, 31}` × `n_estimators ∈ {200, 500}` | 4 |

**Why 20-session transitions.** An earlier draft fitted one-day dynamics to the overlapping trailing state. On i.i.d. returns that reports large persistence, for example an OU 20-step decay of about 0.35 where the truth is about 0, because consecutive trailing windows share 19 of 20 returns. Each forward pair `(state_t, y_t)` uses disjoint return windows (`r_{≤t}` and `r_{t+1..t+20}`), so every such pair is free of that artefact. The fits use all of them, one per training origin, which gives about 1,235 pairs in fold 1 and about 5,900 for the holdout model. A non-overlapping subsample would give only 61 and 296. Overlap between consecutive pairs leaves the point estimates unbiased but makes naive standard errors too small, so every reported SE is Newey-West HAC with 20 lags.

The tests check this two ways:

- **i.i.d. returns (24,000 sessions).** Every theory contender's fitted 20-session persistence is within 0.10 of 0: Heston `w`, OU `e^{−20θ}`, the SINDy linear coefficient, and the Hawkes branching ratio. 24,000 sessions hold about 1,200 independent windows, so the HAC SE is about 0.03 and the tolerance is about 3 SEs.
- **Block log-variance AR(1) with φ = 0.6, offset 0, 7 or 13 sessions**, so the fit grid is not aligned with the blocks. The log-state OU and SINDy recover the estimand within 0.08. The estimand is the all-pairs population OLS slope, computed from an independent 30,000-block simulation. It averages over block offsets and is attenuated relative to φ by within-block noise. The level-state forms (Heston, level OU) and the Hawkes branching ratio have no closed form here, so the test checks only that their persistence falls in (0.25, 0.85).

Theory group for the theory-versus-HAR label: Heston, Hawkes, OU and SINDy. Every forecast is floored at an annualized variance of 1e-6. A fit that raises, gives a non-finite or non-positive forecast, or exceeds the compute budget is recorded as `FIT_FAILED`. Its loss is never imputed, and it still counts.

PySINDy 2.1.0 installed cleanly on Windows / Python 3.12 and is kept. `arch==8.0.0`, `lightgbm==4.7.0` and `pysindy==2.1.0` are pinned in `requirements.txt` and `requirements-test.txt`.

## Metrics

- **Primary: QLIKE** on the variance scale, `L = y/ŷ − ln(y/ŷ) − 1`. QLIKE is robust in Patton's (2011) sense: with a conditionally unbiased but noisy variance proxy, it ranks forecasts the same way the true conditional variance would. It does not remove the proxy's noise, which is large for a 20-return realized variance. The ranking statistic is the mean over pooled out-of-sample origins.
- **RMSE** on the annualized volatility scale.
- **Interval calibration.** Empirical coverage of the nominal 80% interval, with a 90% stationary-bootstrap percentile CI (mean block 60, 10,000 reps, seed 50505). The label is `CALIBRATED` if the CI contains 0.80, else `MISCALIBRATED`. 504 overlapping origins hold about 25 independent windows, so the coverage standard error is about 0.08 and a fixed ± band would be meaningless.
- **Fold stability.** The number of the 8 development folds in which a configuration's mean QLIKE beats the benchmark's, plus the fold QLIKE standard deviation and coefficient of variation. `STABLE` means at least 6 of 8 folds. These are the same folds that selected the finalist, so `STABLE` is optimistic and descriptive.
- **Compute cost.** Process CPU seconds per fold. It breaks exact QLIKE ties only.

## Multiple-testing control

- **Selection.** On development data only, each family's finalist is its lowest pooled development-QLIKE configuration (CPU time breaks ties). The finalists plus the benchmark (naive w = 20) go to the holdout.
- **MCS.** `arch.bootstrap.MCS`: α = 0.10, method `R`, stationary bootstrap, **mean block 60**, 10,000 reps, seed 50502. Block 60 is fixed a priori to cover the 20-session target overlap and volatility clustering; no data were used to choose it. MCS runs per series on holdout QLIKE losses. Configurations with byte-identical losses enter once.
- **Hansen SPA versus the naive benchmark.** Studentized, stationary bootstrap, mean block 60, 10,000 reps, seed 50503; the consistent p-value is used.
- **Block sensitivity.** MCS and SPA are repeated at blocks 20 and 120. These results are reported and are **never decisive**.
- **Across series (Holm).** The decisive verdict uses Holm-adjusted p-values across the published series: the SPA consistent p, and the benchmark's MCS p-value.
- **The N_hypotheses ledger** (`src/dynamics_d05/ledger.py`) registers, before any run, everything the runner computes. Per series:
  - 21 forecasts
  - 2 descriptive development tests (MCS and SPA over all 21 configurations)
  - 1 theory label
  - 8 stability labels
  - 9 calibration labels (8 finalists and the benchmark)
  - 4 sensitivity tests
  - 1 verdict

  That is 46 per series, plus one cross-series "general" rule per scope.
  - Published: 2 × 46 + 1 = **93**.
  - Local-only replication: 6 × 46 + 1 = **277**.
  - **Total N_hypotheses = 370.**

  Failed fits count. Recording an unregistered or already-recorded item raises an error. A test checks that a full synthetic run records exactly the registered set. The prospective evaluation keeps its own ledger, because it is computed later by a separate artifact.
- **Power caveat.** 504 overlapping targets amount to about 25 independent windows per series. "No evidence" is a statement about this test's power, not proof that the models are equal.

## Decision rules

| Outcome (per published series) | Rule |
| --- | --- |
| `BEATS_PERSISTENCE` | Holm-adjusted SPA p < 0.05 **and** Holm-adjusted benchmark MCS p < 0.10 (the benchmark is outside the MCS). The reported superior set is the per-series 90% MCS, **not** Holm-adjusted. The verdict uses the Holm-adjusted benchmark p, so the two can disagree about the benchmark. Both are reported, with their bases. |
| `EVIDENCE_AGAINST_PERSISTENCE_UNSEPARATED` | Holm-adjusted SPA p < 0.05 only |
| `NO_EVIDENCE_BEYOND_PERSISTENCE` | otherwise |
| General (published scope) | `GENERAL_BEATS_PERSISTENCE` only if `BEATS_PERSISTENCE` holds on **both** published series; `SERIES_SPECIFIC` if it holds on one; `NONE` otherwise |
| Theory versus HAR (descriptive) | `THEORY_ADDS_VALUE_OVER_HAR` if a theory finalist is in the per-series 90% MCS and the HAR finalist is not; `HAR_DOMINATES_THEORY` if the reverse; otherwise `UNSEPARATED`. Not adjusted across series. |
| Stability / calibration (descriptive) | `STABLE`/`UNSTABLE` (≥ 6/8 of the selecting folds) and `CALIBRATED`/`MISCALIBRATED` (bootstrap CI contains 0.80) |

**What is claimed.** At most: "on these two labelled research proxies, over this pseudo-out-of-sample holdout, model set S forecast 20-session realized variance better than persistence by QLIKE, with Holm and MCS/SPA control". Every claim flag stays **false**: `etf_level_claim`, `predictive_validity`, `economic_utility`, `causal_identification`. Nothing here is a trading signal, an alpha claim or investment advice.

## Prospective evaluation (preregistered now, scored later)

- **Origins:** every admissible origin dated after the 2026-11-29 capture, through 2027-11-30.
- **Data vintages:**
  - US: the first Kenneth R. French daily FF3 file whose last session is ≥ 2027-12-31 (expected about 2028-02).
  - India: the first IIMA daily file whose last session is ≥ 2027-12-31 (expected vintage label 2027-12). On 2026-11-29 the latest IIMA file was the 2025-12 vintage, so India is not expected to be scored before late 2028.
- **Scoring date:** per series, the capture date of its qualifying vintage. India may be scored after the US; neither waits for the other.
- **Models:** the stage 2 holdout finalists and the benchmark, with the parameters fitted at stage 2 and stored in the stage 2 artifact. There is no refit; only the state is filtered forward.
- **Metrics:** the same QLIKE, MCS/SPA (block 60) and Holm-across-series rules.
- **Status:** it is scored in a separate, versioned artifact after the targets exist. It is not part of stage 2, and it keeps its own ledger.

## Seeds and compute budget

- Seeds: LightGBM 50501, MCS 50502, SPA 50503, synthetic 50504, coverage CI 50505.
- One thread; at most 600 CPU-seconds per fit (a breach is recorded as `FIT_FAILED`); at most 6 CPU-hours in total across both scopes. A full-length synthetic dry run took about 3 minutes per series.

## Seal scope

The seal binds the LF-normalized SHA-256 of:

- this document, the spec and the input manifest;
- every `src/dynamics_d05/*.py`;
- `scripts/run_dynamics_d05.py`, `scripts/seal_dynamics_d05_inputs.py`, `scripts/seal_dynamics_d05_preregistration.py` and `src/truth/contracts.py` (which supplies `canonical_hash`);
- every `src/dynamics/*.py`. This is a deterministic superset of what the contenders import (the Hawkes estimator, the OU likelihood and their imports).

It also records exact library versions: arch, lightgbm, pysindy, numpy, scipy and pandas. Real-data runs refuse to start if any hash or library version differs.

## Holdout protocol

1. `scripts/run_dynamics_d05.py --stage open-holdout --open-holdout --prereg-sha256 <H>`. `H` must equal the seal's `preregistration_sha256` and the current hash of this file. The command:
   - runs a fresh `git fetch`;
   - refuses if `eval/dynamics_d05/holdout-opened.json` exists on any remote ref, or locally;
   - writes the marker at that fixed repo path. `--out` never moves it.
2. Commit the marker and merge it to `main`. A marker on any other branch does not count, because a branch can be deleted and leave no record.
3. `--stage holdout --prereg-sha256 <H>`. This runs a fresh `git fetch` and refuses unless the marker is on `origin/main` byte-for-byte and no `holdout-report.json` exists locally or on any remote ref. Only then is any holdout forecast computed. The report is written once, at a fixed path.

Deleting the local marker, changing `--out`, or rerunning cannot reopen the holdout, because the opening is public. Development results are frozen to `eval/dynamics_d05/development-*.json` before the opening.

## Stop contract

Stage 1 ships the preregistration, the sealed input manifest, the machinery and the synthetic tests. It runs nothing on real or development data. Stage 2 starts after this document is merged to `main`. It runs development, opens the holdout publicly and runs it once, then runs the local-only replication, and freezes the result as `dynamics-d0.5` under `eval/dynamics_d05/`. Any deviation is recorded in the stage 2 results as a dated deviation with its reason, and the affected comparison is labelled exploratory.
