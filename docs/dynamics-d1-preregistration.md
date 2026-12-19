# Dynamics D1–D3 preregistration (`dynamics-d1`)

Written and pushed before any result below was computed. The constants live in `src/dynamics_d1/spec.py`; the freeze records that file's hash.

## What was already known
- The US market series was used in D0.5, including its holdout, and one of the ten industry series (HiTec) in D0.5.1. Nobody here has computed spins, transfer entropy or return densities on any of them.
- All of this is public history. So even a positive result is labelled **EXPLORATORY**, and every claim flag stays false.

## Data
- Kenneth R. French Data Library, daily: ten value-weighted industry portfolios (`ken-french:industry10-daily`) and the market return (`ken-french:daily-factors`). Both keys permit derived publication. No raw return is published.
- Sessions from 1990-01-01 to the end of the existing capture. No new download.
- **Not available under a licence we hold:** interest rates, banks, real estate, credit spreads and the Indian sector analogues. The brief's chain (rates, banks, real estate, credit, equities) therefore cannot be measured. It is reported as not measured, not replaced by a look-alike.

## D1: do jump or stochastic-volatility densities beat a normal one?
- **Target:** the 20-session log return of the US market, at non-overlapping origins.
- **Benchmark:** normal, mean = 20 × the window mean, variance = 20 × EWMA(0.94) daily variance at the origin.
- **Contenders**, each fitted only on the 1,000 sessions up to the origin:
  1. `merton`: jump-diffusion, maximum likelihood on daily returns;
  2. `merton_scaled`: the same, with diffusion and jump sizes rescaled so that its variance equals the benchmark's;
  3. `heston`: mean reversion and volatility of variance from the EWMA variance path, correlation from returns, started at the EWMA variance.
- **Score:** log density at the realised return, floored for every model at 1e-6 divided by the benchmark standard deviation. **Test:** one-sided Diebold–Mariano against the benchmark, Holm across the three.
- **Label:** `BEATS_NORMAL` if the Holm p is at most 0.05, otherwise `NO_EVIDENCE_BEYOND_NORMAL`. A failed fit is recorded and the origin dropped for all models; above 2% failures the result is `INCOMPLETE`.
- **Numerics:** the Merton density from the Fokker–Planck (partial integro-differential) solver must agree with the closed-form series, and the variance density from the solver with the exact noncentral chi-square law, before anything is scored.

## D2: does susceptibility rise before broad risk-off days?
- **Spins:** the sign of each industry's return after removing the market with a beta from the previous 252 sessions.
- **Order parameters**, all trailing: magnetisation `m` (mean spin); susceptibility `χ` = 10 × variance of `m` over 60 sessions; mean coupling `J` from a pseudo-likelihood Ising fit on 250 sessions, refitted every 20.
- **Event:** a session on which at least 9 of 10 industries fall by more than one of their own trailing 60-session standard deviations. **Outcome at t:** an event within sessions t+1 to t+20.
- **Design:** logistic regressions fitted on the first 60% of origins and frozen, then a 20-session gap, then the last 40% as the test. The baseline uses log market volatility over 20 and 60 sessions. Each contender adds one predictor: log `χ`, `J`, or the 60-session mean of |`m`|.
- **Test:** one-sided Diebold–Mariano on log loss at horizon 20, Holm across the three. The hypothesis also needs a positive development coefficient.
- **Label:** `RISES_BEFORE_RISK_OFF` if both hold, `NO_EVIDENCE` otherwise, and `TOO_FEW_EVENTS` if the test period has fewer than 10 separate event clusters (more than 20 sessions apart).

## D3: which industries carry information about another's next day?
- **Symbols:** each industry's market-adjusted return, divided by its trailing 60-session standard deviation, cut into three equal bins within each half of the sample.
- **Statistic:** transfer entropy from industry j to industry i at lag one, conditional on i's own previous symbol, for all 90 ordered pairs.
- **Null:** 9,999 circular shifts of the source by at least 250 sessions. This keeps each series' own dependence and breaks only the pairing.
- **Two steps:** discovery on the first half with Holm across 90. Only the pairs discovered are tested on the second half, with Holm across those.
- **Label:** an edge is drawn only if it passes both. An edge means predictive information inside this sample. It is not cause, and lag-one effects between portfolios can come from stocks that trade infrequently.

## D4: equation discovery
- D0.5 did not publish per-origin losses, so its own SINDy equations cannot be graded by the U7 verifier network. Its US finalist (degree 2, threshold 0.05) is instead run unchanged on the nine industries D0.5 and D0.5.1 never used, with D0.5's splits, purge, target and QLIKE loss.
- Every origin in D0.5's eight development folds and its holdout fold is out of sample here, because nothing is selected. All are scored.
- **Claim per industry:** lower loss than persistence (20 sessions), HAR (log) and GARCH (t). Each goes through the network with nine hypotheses on the ledger, all in one round of grading, so the family's level is 3.04% (U7 keeps the rest of the 5% for later rounds). The published label is the network's own verdict. An equation needs `VERIFIED` or `VERIFIED_PARTIAL` to count as supported.
- The industries move with the US market on which the finalist was chosen, so this is a partial replication, not independent evidence.
- PySR needs a Julia backend. If Julia is not already present it is skipped and logged, not installed.

## Shared test
Every Diebold–Mariano test here uses the U7 version: an equal-weighted-cosine variance with t critical values, which rejects a true null 5 to 6% of the time at these lengths.

## Amended before any result
The spec was first frozen in commit `667ea85`. A review of U7 then showed that its Diebold–Mariano test rejected a true null too often on overlapping forecasts. The first run was stopped before it finished a section or wrote anything. The test was replaced. Later fixes to the network, found by simulation and not by looking at this data, changed how D4 claims share the significance level and how SPA scales its inputs. The spec was then frozen again, and nothing else about the questions, data, models or thresholds changed.

## Rules
- Each section corrects for its own tests. Nothing corrects across D1 to D4, so a single small p-value among the four sections is weaker than it looks.
- Before the freeze, the D2 test was run on 30 synthetic panels with clustered volatility and no link: it raised no false alarm. Its power was not measured, so `NO_EVIDENCE` does not mean no effect.
- One run. Seeds are fixed in the spec. BLAS is limited to one thread.
- Whatever comes out is published, including nulls. Changing anything above after the run makes a new version.
