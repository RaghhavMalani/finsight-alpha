# U6 · Dynamics D0.5: a real-market Theory Tournament

D0.5 asks whether any of eight model families forecasts 20-session realized volatility better than persistence, out of sample, after multiple-testing control. The families are naive persistence, HAR-RV, GARCH(1,1), Heston, Hawkes, Langevin/OU, a PySINDy-discovered map and LightGBM. The test runs on four licensed daily series (proxies for SPY, QQQ, IWM and NIFTY 50). The binding protocol is `docs/dynamics-d0-5-preregistration.md`.

## Stage 1: preregister and build (this change; nothing run on real data)

| Deliverable | Where |
| --- | --- |
| Preregistration | `docs/dynamics-d0-5-preregistration.md` |
| Frozen spec (folds, purge, embargo, grids, metrics, seeds) | `src/dynamics_d05/spec.py` |
| Licensed proxy inputs, sealed by hash (no statistics) | `eval/dynamics_d05/input-manifest.json`; the bytes stay in the user data dir |
| Seal binding doc, spec, manifest and code | `eval/dynamics_d05/preregistration-seal.json` |
| Loader, target, purged walk-forward, contenders, ledger, metrics, MCS/SPA, runner | `src/dynamics_d05/` |
| Capture, seal and run CLIs | `scripts/seal_dynamics_d05_inputs.py`, `scripts/seal_dynamics_d05_preregistration.py`, `scripts/run_dynamics_d05.py` |
| Synthetic tests | `tests/test_dynamics_d05.py`, `tests/test_dynamics_d05_contenders.py` |

Guards that keep stage 1 honest:

- Real-data stages refuse to run until the seal on `origin/main` equals the local seal.
- Development stages slice the returns so that holdout-period returns are physically absent.
- The holdout needs `--open-holdout`, the recorded preregistration hash, and matching spec, manifest and code hashes. It opens once (an exclusive marker file).
- The published manifest refuses yfinance and local-only data, and anything without an `ACTIVE` `publish_derived` licence.
- The yfinance set lives under `~/.finsight-forge/dynamics-d05/local-only` with a LOCAL-ONLY badge. Its results can never be written inside the repo.
- `src/dynamics` is imported read-only. Nothing is written under `eval/dynamics`, `frontend-v2/public` or `data/exports`.

## Stage 2: run and freeze (only after stage 1 is merged to `main`)

1. Re-run `python scripts/seal_dynamics_d05_inputs.py --check` and `python scripts/seal_dynamics_d05_preregistration.py` and confirm both pass.
2. `python scripts/run_dynamics_d05.py --stage development --prereg-sha256 <H>`. This writes `eval/dynamics_d05/development-*.json` and selects one finalist per family.
3. `python scripts/run_dynamics_d05.py --stage holdout --open-holdout --prereg-sha256 <H>`. This runs once and writes the holdout results, MCS, SPA, decision labels and the ledger (N_hypotheses = 84).
4. Run the local-only replication with `--local-only`, for both stages. Its results stay outside the repo; only "labels agree / disagree" may be mentioned, never local-only numbers.
5. Write `docs/dynamics-d0-5-results.md` (results, deviations, power caveat, claim flags all false), add a verifier, and freeze as `dynamics-d0.5`. Add `eval/dynamics_d05` and `src/dynamics_d05` to the protected paths only in that freeze PR.

`<H>` is `preregistration_sha256` from the seal. Stage 2 must not edit `src/dynamics_d05` or the preregistration. Any edit changes the seal and has to be recorded as a dated deviation.
