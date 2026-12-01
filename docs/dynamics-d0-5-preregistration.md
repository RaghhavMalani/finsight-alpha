# Dynamics D0.5 — Real-Market Theory Tournament (Preregistration)

## Preregistered scope

D0.5 is a one-shot, preregistered forecast comparison. Eight model families forecast 20-session realized volatility on four licensed daily return series. It is the first Dynamics round on real data. Every value below was fixed before any model was fitted to a real series, and before any real-data forecast, loss or target statistic existed. The only real-data steps taken so far are fetching the sources, hashing them, and counting sessions and first/last dates.

This document becomes binding when the commit that adds it, together with `eval/dynamics_d05/preregistration-seal.json`, reaches `main`. That merge is the public timestamp. The runner refuses every real-data stage until the seal on `origin/main` matches the local seal byte for byte.

| Frozen object | Value |
| --- | --- |
| Spec (`src/dynamics_d05/spec.py`, canonical hash) | `af41aa592718ea1c0a703580e12bc084e5a20d875f587cc0218d0c7ad0e81b78` |
| Input manifest (`eval/dynamics_d05/input-manifest.json`) | `0f8cf527812cdacce2386f6a316cd1cd83b1716f4146e15d6d0509b2fe6bf8d8` |
| Seal | `eval/dynamics_d05/preregistration-seal.json`, which binds the LF-normalized SHA-256 of this file, the spec, the manifest and every `src/dynamics_d05/*.py` |
| Freeze target | `eval/dynamics_d05/`, tag `dynamics-d0.5`. `eval/dynamics` is not touched. |

`src/dynamics` is imported read-only (the Hawkes estimator and the OU likelihood). It is never edited.

## Data

### Published (primary) input set: licensed, labelled proxies

The repo rule is: if the licence is unclear, the data stays local-only behind a visible badge and never enters a published artifact. Yahoo Finance prices for SPY, QQQ, IWM and ^NSEI are licence-unclear. So the published tournament runs on research return series under a clear public-research licence. Each one is a labelled proxy and is never called the ETF or index.

| Series id | Label | Source file | Column(s) | Licence key |
| --- | --- | --- | --- | --- |
| `us_market` | US market factor (French), SPY proxy | `F-F_Research_Data_Factors_daily_CSV.zip` | `Mkt-RF` + `RF` | `ken-french:daily-factors` (registered) |
| `us_hitec` | US business-equipment industry portfolio (French 10-industry HiTec, value-weighted), QQQ proxy | `10_Industry_Portfolios_daily_CSV.zip`, section "Average Value Weighted Returns -- Daily" | `HiTec` | `ken-french:industry10-daily` (same terms) |
| `us_small` | US small-cap portfolio (French ME Lo 30, value-weighted), IWM proxy | `Portfolios_Formed_on_ME_daily_CSV.zip`, section "Average Value Weighted Returns -- Daily" | `Lo 30` | `ken-french:size-portfolios-daily` (same terms) |
| `in_market` | India market factor (IIMA), NIFTY 50 proxy | IIMA `2025-12_FourFactors_and_Market_Returns_Daily_SurvivorshipBiasAdjusted.csv` | `MF` + `RF` | `iima:daily-factors` (registered) |

- **Licences.** `ken-french:daily-factors` and `iima:daily-factors` are registered in `src/data/license_policy.py` `PUBLIC_RESEARCH_SOURCES` as attributed derived publication. The French size and industry portfolios come from the same Kenneth R. French Data Library, under the same terms page and attribution. They are not yet separate keys in that registry; see `docs/questions-for-raghhav.md`. Only derived results are published. Raw CRSP and Prowess bytes are never redistributed.
- **No proxy was dropped.** All four have a licensed series.
- **Total returns.** French `Mkt-RF + RF` and IIMA `MF + RF` add the risk-free rate back to give a total market return. The industry and size portfolio columns are already total returns. All columns are in percent and are divided by 100. IIMA rows with a missing `RF` are not admitted (this affects the first row, 1993-10-01).
- **Window.** Sessions from 2000-01-01 to the last session in the sealed capture: 2026-09-30 for the three French series (the 202609 CRSP vintage, 6,726 sessions) and 2025-12-31 for IIMA (6,466 sessions). A session is a row of the source file. No exchange calendar is substituted (the repo records the XNSE calendar as unavailable).
- **Point in time.** Captures use `CAPTURE_ONLY` clocks. Every observation has `observed_at` = its session date (UTC date-only convention) and `available_at` = `captured_at` (2026-11-29). This is checked by the Data Organ helper `validate_observation`, which enforces observed ≤ available ≤ captured. Each file is a single revised research vintage. Chronological splits order observations within that vintage; they do not reconstruct historical vintages. This is disclosed on every result.
- **Sealing.** The bytes live in the user data dir (`FINSIGHT_D05_DIR`, else `~/.finsight-forge/dynamics-d05/published`) and never in the repo. The manifest records the URL, capture SHA-256, capture time, a hash of the parsed (date, return) series, the session count and the first and last dates. It contains no statistics. Every load re-verifies all of these hashes. The manifest refuses any record that mentions yfinance or Yahoo, is flagged local-only, or lacks an `ACTIVE` `publish_derived` licence.

### Local-only replication set

SPY, QQQ, IWM and ^NSEI come from the existing `src.data.providers.yfinance_provider`. They are stored under `~/.finsight-forge/dynamics-d05/local-only`, outside the repo, with their own hash index and the badge **"LOCAL-ONLY: Yahoo Finance via yfinance, licence unclear; never published or committed"**. They run through the identical pipeline only after the published holdout has been opened. They check whether the published decision labels replicate on the actual instruments. Their results stay outside the repo and never appear in any committed artifact or UI. ^NSEI history on Yahoo starts in 2007-09, so its folds are shorter; this is recorded, not adjusted.

## Target and features

- Daily log return: `r_t = ln(1 + R_t)`, where `R_t` is the simple daily total return in decimal.
- Target at origin `t`, after the close of session `t`:
  `RV_fwd(t) = sqrt( (252/20) · Σ_{i=1..20} r_{t+i}² )`. This is annualized realized volatility in decimal (0.18 = 18%). It is not demeaned.
- Loss scale: `y_t = RV_fwd(t)²`, the annualized variance. Every contender forecasts `y_t`.
- Identity used by OU and SINDy: `RV_fwd(t) = RV_trail(t+20; 20)`, where `RV_trail(t; w) = sqrt((252/w) Σ_{i=0..w-1} r_{t-i}²)`.
- Feature cutoff: a forecast at origin `t` may use `r_0..r_t` only. For every contender, tests check this by scrambling all returns after `t` and confirming the forecast does not change.
- Admissible origins: `t ≥ 252` (a warm-up of one year) and `t + 20 ≤ last session`.

## Walk-forward scheme

| Item | Value |
| --- | --- |
| Horizon h | 20 sessions |
| Purge | 20 sessions (≥ h). Every training label window `[s+1, s+20]` ends before the test block starts. |
| Embargo | 5 sessions on each side of a test block |
| Training origin rule | keep `s` if `s ≤ a − 26` or `s ≥ b + 26` for test block `[a, b]`; walk-forward uses the left side only |
| Outer holdout | the most recent 504 admissible origins, opened once |
| Development | the origins at or before `holdout_start − 26`; dev stages physically see no return after `holdout_start − 6` |
| Initial training span | the first 1,260 development origins (1,235 after purge and embargo) |
| Development folds | 8 contiguous, equal test blocks over the remaining development origins; expanding training window; refit per fold |
| Holdout model | each finalist is refit once on all development origins, with parameters frozen and state filtered forward |

Within a fold, parameters are frozen and only the state (filters, intensities, trailing windows) moves forward through the test block.

| Series | Dev folds (test origins) | Holdout origins | Holdout targets through |
| --- | --- | --- | --- |
| `us_market`, `us_hitec`, `us_small` | 2006-01-09 → 2024-07-23, 8 × 583–584 | 2024-08-28 → 2026-09-01 (504) | 2026-09-30 |
| `in_market` | 2006-01-06 → 2023-10-16, 8 × 550–551 | 2023-11-22 → 2025-12-02 (504) | 2025-12-31 |

These dates come from session indices only. No return value was read to produce them.

**Interval residuals.** In each fold the model is also fit on the training origins at or before `cal_start − 26`. That fit forecasts the last 252 training origins, and its log residuals `ln y − ln ŷ` give the 10% and 90% quantiles. The interval is `[ŷ·e^{q10}, ŷ·e^{q90}]`, a nominal 80% central interval. Using a purged inner split instead of in-sample residuals stops flexible models from getting optimistic intervals.

## Contenders and grids

Every model × parameter × series combination below is one hypothesis.

| Family | Exact specification | Grid | Configs |
| --- | --- | --- | ---: |
| Naive persistence | `ŷ_t = RV_trail(t; w)²`. The benchmark is `w = 20`. | `w ∈ {5, 20, 60}` | 3 |
| HAR-RV (Corsi 2009) | OLS of `y_t` on `[1, RV_d, RV_w(5), RV_m(22)]` (variance scale), or of `ln y_t` on their logs with a Duan smearing back-transform; floor at half the minimum training `y` | `scale ∈ {level, log}` | 2 |
| GARCH(1,1) | `arch_model(100·r, mean="Zero", vol="GARCH", p=1, q=1)`, fitted by MLE; `ŷ_t = (252/20)·Σ_{k=1..20} σ²_{t+k|t} / 100²` (analytic) | `dist ∈ {normal, t}` | 2 |
| Heston variance | CIR dynamics `dv = κ(θ−v)dt + ξ√v dW`, with Δ = 1/252. κ, θ, ξ come from Euler quasi-likelihood (weighted least squares) on a variance proxy. `ŷ_t = θ + (v_t − θ)(1 − e^{−κτ})/(κτ)` with τ = 20/252 and `v_t` = the proxy. No option data are used, and ρ does not enter the variance forecast. | `proxy ∈ {EWMA λ=0.94, RV_trail 22}` | 2 |
| Hawkes | Univariate exponential Hawkes on the sessions where `|r|` exceeds the training q-quantile, fitted with the frozen `src.dynamics.hawkes_identifiability.fit_exponential_hawkes` (three starts, stability barrier 0.995). The expected exceedance rate over the next 20 sessions, `E[N]/20 = m∞ + (λ_t − m∞)(1 − e^{−(β−α)20})/((β−α)20)`, maps to `ln y` by a training-sample OLS line with smearing. | `q ∈ {0.90, 0.95}` | 2 |
| Langevin / OU | OU on `x_t = ln RV_trail(t;20)²` (or its level), dt = 1, fitted by L-BFGS-B on the `src.dynamics.ou_theory` likelihood. Because `y_t = exp(x_{t+20})`, the exact 20-step transition gives `ŷ = exp(m + v/2)`, or `m` for the level form. | `transform ∈ {log, level}` | 2 |
| PySINDy | `pysindy==2.1.0` `DiscreteSINDy`, polynomial library, STLSQ, on the standardized `z_t` (log trailing 20-session variance). The discovered map `z_{t+1} = Θ(z_t)ξ` is iterated 20 times, clipped to the training range ± 0.5, then back-transformed with smearing. Discrete time is used because centered differences of a time-reversible series carry no drift by construction. | `degree ∈ {2, 3}` × `threshold ∈ {0.001, 0.01}` | 4 |
| Gradient-boosted trees | `lightgbm==4.7.0` `LGBMRegressor` on `ln y`. Features: log trailing variance over 1/5/22/60/120 sessions, `r_t`, log of the squared negative return, and the 5-session return sum. learning_rate 0.03, min_child_samples 50, no subsampling, deterministic, one thread, seed 50501. The smearing factor comes from 5 purged out-of-fold blocks. | `num_leaves ∈ {7, 31}` × `n_estimators ∈ {200, 500}` | 4 |

That gives **21 configurations per series.** Every forecast is floored at an annualized variance of 1e-6. A fit that raises, produces a non-finite or non-positive forecast, or exceeds the compute budget is recorded as `FIT_FAILED`. Its loss is never imputed, and it still counts in the ledger.

PySINDy 2.1.0 installed cleanly on Windows / Python 3.12 (with its dependency `derivative` 0.6.3), and the contender is kept. `lightgbm` and `pysindy` are pinned in `requirements.txt` and `requirements-test.txt`.

## Metrics

- **Primary: QLIKE** on the variance scale, `L = y/ŷ − ln(y/ŷ) − 1` (Patton 2011, robust to target noise). The ranking statistic is the mean over pooled out-of-sample origins.
- **RMSE** on the annualized volatility scale, `sqrt(mean((√y − √ŷ)²))`.
- **Interval calibration**: the empirical coverage of the nominal 80% interval, the absolute coverage error, and the mean width in volatility. An interval is called "calibrated" if holdout coverage is in [0.75, 0.85].
- **Fold stability**: the number of the 8 development folds in which a configuration's mean QLIKE beats the benchmark's, plus the standard deviation and coefficient of variation of the fold QLIKE. A result is "stable" if it wins in at least 6 of 8 folds.
- **Compute cost**: process CPU seconds per fold (fit, inner calibration fit and forecasts). Compute cost is reported and breaks exact QLIKE ties. It never overrides a loss difference.

## Multiple-testing control

- **The N_hypotheses ledger** (`src/dynamics_d05/ledger.py`) registers every model × parameter × series combination before any run: **21 × 4 = 84 hypotheses**. Failed fits still count. Evaluating an unregistered combination raises an error. The ledger is written into every report.
- **Selection.** On development data only, each family's finalist is the configuration with the lowest pooled development QLIKE (CPU time breaks ties). Finalists plus the benchmark (naive w = 20) go to the holdout: 8 or 9 models per series.
- **MCS.** `arch.bootstrap.MCS`: α = 0.10 (a 90% model confidence set), method `R`, stationary bootstrap, block 20 (the target overlap), 10,000 reps, seed 50502. It runs on the holdout QLIKE losses of the finalists and benchmark, per series. A descriptive development MCS runs over all 21 configurations. Configurations with byte-identical loss series (identical fitted models) enter once, and the result is mapped back to every alias.
- **Hansen SPA versus the naive benchmark.** `arch.bootstrap.SPA`, studentized, stationary bootstrap, block 20, 10,000 reps, seed 50503. The decision uses the consistent p-value at α = 0.05. It runs on holdout losses (all finalists) and, descriptively, on the pooled development losses of all 20 non-benchmark configurations, which covers the full search.
- **Power caveat.** 504 overlapping 20-session targets amount to roughly 25 independent windows per series. A "no evidence" outcome is a statement about this test's power, not proof that the models are equal.

## Decision rules (holdout, per series)

| Outcome | Rule |
| --- | --- |
| `BEATS_PERSISTENCE` | SPA rejects (consistent p < 0.05) **and** the benchmark is outside the 90% MCS. The MCS members are the superior set. |
| `EVIDENCE_AGAINST_PERSISTENCE_UNSEPARATED` | SPA rejects but the benchmark stays in the MCS |
| `NO_EVIDENCE_BEYOND_PERSISTENCE` | SPA does not reject |
| Theory versus HAR | `THEORY_ADDS_VALUE_OVER_HAR` if a theory finalist (Heston, Hawkes, OU or SINDy) is in the MCS and the HAR finalist is not. `HAR_DOMINATES_THEORY` if HAR is in and no theory finalist is. Otherwise `UNSEPARATED`. |
| Stability / calibration | each finalist is labelled `STABLE`/`UNSTABLE` (≥ 6/8 folds) and `CALIBRATED`/`MISCALIBRATED` (holdout coverage in [0.75, 0.85]) |
| Cross-series | an outcome is "general" only if the same label holds on at least 3 of the 4 series |

**What is claimed.** At most the statement "on these labelled research proxies, over this holdout, model set S forecast 20-session realized variance better than persistence by QLIKE, with this multiplicity control". Every claim flag stays **false**: `etf_level_claim`, `predictive_validity`, `economic_utility`, `causal_identification`. The local-only replication can show whether the labels agree on the instruments, but it never upgrades a flag. Nothing here is a trading signal, an alpha claim or investment advice.

## Seeds and compute budget

- Seeds: LightGBM 50501, MCS 50502, SPA 50503, synthetic dry run 50504. Everything else is deterministic.
- Budget: one thread, at most 600 CPU-seconds per fit (a breach is recorded as `FIT_FAILED`), at most 4 CPU-hours in total. A full-length synthetic dry run (6,726 sessions, 21 configurations, 8 folds plus the holdout) took about 3 minutes per series on the development machine.

## Holdout protocol

`scripts/run_dynamics_d05.py --stage holdout --open-holdout --prereg-sha256 <H>` is the only way in. `H` must equal the `preregistration_sha256` recorded in the seal and the current LF-normalized hash of this file. The spec, input manifest and code hashes must still match the seal. The guard writes `eval/dynamics_d05/holdout-opened.json` with an exclusive create before any holdout forecast is computed, and it refuses a second opening. Development results are frozen to `eval/dynamics_d05/development-<series>.json` before the holdout opens.

## Stop contract

Stage 1, this change, ships the preregistration, the sealed input manifest, the machinery and the synthetic tests, and runs nothing on real data. Stage 2 runs after this document is merged to `main`. It runs development, then the holdout once, then the local-only replication, and freezes the artifact as `dynamics-d0.5` under `eval/dynamics_d05/`. Any deviation from this document is recorded in the stage 2 results as a dated deviation with its reason, and the affected comparison is labelled exploratory.
