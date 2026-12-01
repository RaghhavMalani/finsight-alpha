# U6 · Dynamics D0.5: a real-market Theory Tournament

D0.5 asks whether any of eight model families forecasts 20-session realized volatility better than persistence, out of sample, after multiple-testing control. The families are naive persistence, HAR on daily squared returns, GARCH(1,1), the Heston/CIR integrated-variance mean, Hawkes, OU on 20-session-sampled variance, a SINDy-selected sparse map and LightGBM. The test runs on two licensed daily series: the US market factor (SPY proxy) and the IIMA India market factor (NIFTY 50 proxy). The binding protocol is `docs/dynamics-d0-5-preregistration.md`.

## Stage 1: preregister and build (nothing run on real or development data)

| Deliverable | Where |
| --- | --- |
| Preregistration | `docs/dynamics-d0-5-preregistration.md` |
| Frozen spec (folds, purge, embargo, grids, metrics, bootstrap block 60, seeds) | `src/dynamics_d05/spec.py` |
| Licensed proxy inputs, sealed by hash (no statistics) | `eval/dynamics_d05/input-manifest.json`; the bytes stay in the user data dir |
| Seal: doc, spec, manifest, code, scripts, the imported `src/dynamics` modules, library versions | `eval/dynamics_d05/preregistration-seal.json` |
| Loader, target, purged walk-forward, contenders, ledger, metrics, MCS/SPA, Holm, runner | `src/dynamics_d05/` |
| Capture, seal and run CLIs | `scripts/seal_dynamics_d05_inputs.py`, `scripts/seal_dynamics_d05_preregistration.py`, `scripts/run_dynamics_d05.py` |
| Synthetic tests | `tests/test_dynamics_d05.py`, `tests/test_dynamics_d05_contenders.py` |

### Methodology review before the lock (PR #53)

The review changed the following. None of these changes used real or development data.

- The theory contenders now fit forward 20-session transitions on all pairs, with HAC SEs. Tests cover i.i.d. returns and an offset-robust known AR(1).
- The holdout marker has a fixed path and the opening is public: it is fetched, must be on `origin/main` (not a branch), and opens once.
- The French size and industry proxies moved to local-only, under their own French Data Library badge.
- The bootstrap block is 60, with a sensitivity check at {20, 60, 120}.
- Coverage labels come from a block-bootstrap CI.
- Holm is applied across the published series.
- The N_hypotheses ledger now counts every label and the replication: 370.
- The holdout is disclosed as public history, and a prospective evaluation is preregistered.
- The seal scope was widened, and `require_on_main` fetches before it checks.

### Guards that keep stage 1 honest

- Real-data stages, development included, refuse to run until a fresh fetch shows the seal on `origin/main`.
- Development stages slice the returns so that holdout-period returns are physically absent.
- The holdout opens in two phases. The marker is written to `eval/dynamics_d05/holdout-opened.json` and must be on `origin/main` before any holdout forecast. Opening is refused if the marker is on any remote ref.
- The published manifest refuses yfinance, local-only data and any source whose licence key is not registered.
- Local-only results can never be written inside the repo.
- `src/dynamics` is imported read-only. Nothing is written under `eval/dynamics`, `frontend-v2/public` or `data/exports`.

## Stage 2: run and freeze (only after stage 1 is merged to `main`)

1. Re-run `python scripts/seal_dynamics_d05_inputs.py --check` and `python scripts/seal_dynamics_d05_preregistration.py`, in an environment with the sealed library versions.
2. `python scripts/run_dynamics_d05.py --stage development --prereg-sha256 <H>`. This writes `eval/dynamics_d05/development-*.json` and `ledger-published.json`.
3. `--stage open-holdout --open-holdout --prereg-sha256 <H>`, then commit `eval/dynamics_d05/holdout-opened.json` and merge it to `main`.
4. `--stage holdout --prereg-sha256 <H>`. This runs once and writes per-series results, the Holm verdicts, the labels, the sensitivity results and `holdout-report.json`.
5. Run the local-only replication with `--local-only` (development, then holdout). Its results stay outside the repo; only "labels agree / disagree" may be mentioned.
6. Write `docs/dynamics-d0-5-results.md` (results, deviations, power caveat, pseudo-out-of-sample caveat, claim flags all false). Add a verifier, store the finalists' parameters for the prospective evaluation, and freeze as `dynamics-d0.5`. Add `eval/dynamics_d05` and `src/dynamics_d05` to the protected paths only in that freeze PR.

`<H>` is `preregistration_sha256` from the seal. The prospective evaluation (origins after 2026-11-29) is a later, separate artifact.

### Status: done

Steps 1–6 are done. The local-only replication (step 5) reports only whether its labels agree: the US labels disagree and the India labels agree. Two dated deviations are recorded in the results doc, and both labels are exploratory:
- The prospective evaluation, because its parameters come from a refit in a separate registration file.
- The stage 2 verdicts, because BLAS was not limited to one thread as preregistered. Results: `docs/dynamics-d0-5-results.md`. `us_market` is `BEATS_PERSISTENCE`, `in_market` is `NO_EVIDENCE_BEYOND_PERSISTENCE`, and the general label is `SERIES_SPECIFIC`. Every claim flag is false.

- Freeze: `eval/dynamics_d05/freeze.json` (`scripts/freeze_dynamics_d0_5.py`), verified by `scripts/verify_dynamics_d0_5.py` in the CI `frozen` shard and by `tests/test_dynamics_d05_freeze.py`. This replaces the protected-paths entry, because `scripts/research_archive.py` diffs against a baseline commit in which these paths did not exist (recorded as a deviation in the results).
- Prospective registration with the finalists' stored parameters: `eval/dynamics_d05/prospective-registration.json` (`scripts/register_dynamics_d05_prospective.py`).
