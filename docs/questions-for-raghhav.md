# Questions for Raghhav

Decisions taken while you were away. Newest last. Each says what I chose and how to undo it.

## 2026-11-14 — Model API spend cap was blank
- Treated as **$0**: no paid model calls. Q5 (Forge v0.3 ablation) will be built and dry-run with a clearly
  labelled mock model; the real run waits for a cap.
- Undo: put a USD cap in the brief (or here) and say "run Q5"; the cost estimate will be in the Q5 PR.

## 2026-11-14 — CI restructure (PR #30)
- Split the 60-min backend job and 25-min frontend job into parallel shards; push CI now runs only on `main`
  (PRs use `pull_request`), with cancel-in-progress for superseded PR runs. No check was removed.
- Undo: revert the `ci.yml` commit on `main`.

## 2026-11-14 — SEC EDGAR needs a contact in its User-Agent (Q1)
- SEC returned 403 to `FinSight-Forge research (github.com/RaghhavMalani/finsight-alpha)`. Its fair-access policy
  asks for a contact email in the User-Agent, and the brief forbids a personal email, so I sent none.
- Chosen: provider and `fundamentals(ticker, field, as_of)` ship working offline (synthetic, labelled fixture);
  no real EDGAR data is fetched. Undo: set `FINSIGHT_SEC_CONTACT` to a project mailbox you're happy to expose
  (the provider appends it to the User-Agent); then `FINSIGHT_NETWORK_TESTS=1` exercises the real API.

## 2026-11-14 — India fundamentals left as a documented gap (Q1)
- NSE and BSE terms forbid automated collection without written consent; nothing was scraped. Undo: none needed.

## 2026-11-18 — Workspaces 5 and 7 use Alt 5 / Alt 7, not F5 / F7 (U1)
- F5 reloads and F7 toggles caret browsing; the shell leaves both to the browser (verify-shell enforces it).
- Chosen: Dynamics and Risk are labelled "Alt 5" / "Alt 7" and reached by Alt+5 / Alt+7, nav, palette, REG/OBS/RISK/DATA.
  Alt+1..7 also open every workspace. Text fields keep F-keys and Alt+digit.
- Undo: in `frontend-v2/src/app/workspaces.ts` set those keys to "F5"/"F7" (they are then captured) and flip the
  native-key assertions in `scripts/verify-shell.mjs`.
- Known limit: on Linux, Chrome and Firefox use Alt+1…8 to switch tabs, so Alt 5 / Alt 7 may be taken by the
  browser there. The nav, the palette and the REG / RISK / DATA mnemonics still reach both workspaces.

## 2026-11-18 — Research ships one look, Neural Bloom (Q3, #37)
- Depth Field and Constellation were removed: their layouts encoded no measured value, which breaks "every visual
  channel encodes a real quantity". In Bloom a trial's distance from the hypothesis is its t-statistic.
- Old `?look=` values fall back to Bloom. Undo: restore the two scene files from commit `932890a^`.

## 2026-11-22 — Global Eye arcs use labelled scenarios until the graph grows (U3)
- No checked Replay quake reaches a cited site: the graph's sources were checked 14–15 Nov 2026, after every
  recorded quake, and no seed site lies inside any recorded quake's radius.
- Chosen: three scenarios, each labelled "hypothetical, not a recorded event" and dated at the graph's cutoff
  (Taiwan M6.8 → AVAILABLE, Hormuz conflict → PARTIAL, Hsinchu M4.8 → BELOW_THRESHOLD), plus a labelled
  retrospective view of recorded quakes against the graph as checked. Recorded quakes stay honest
  (UNAVAILABLE / NO_COVERAGE).
- Undo: empty the scenario list in `scripts/export_geo_projection.py` and re-run it.

## 2026-11-25 — Forge pages are protected evidence; no provenance in place (U2)
- `scripts/research_archive.py` freezes all of `frontend-v2/src/forge` and `frontend-v2/src/agents`
  (`SHARED_PATHS`) as closed phase evidence. U2 converted the Forge routes, CI rejected it, and the
  conversion was taken back out; `/forge`, `/worlds`, `/artifacts`, `/bench` and `/runs` stay
  report-only (363 raw numbers).
- Options, your call: (a) leave them as they are; (b) a versioned successor of the Forge UI outside
  the protected path, with the old one kept for the record; (c) amend the protection to admit a
  presentation-only change. I did not touch the guard.

## 2026-11-27 — Owner chose a versioned Forge UI (U4 stage A)
- Decision (yours, option (b) above): owner chose a versioned Forge UI. The new UI lives in
  `frontend-v2/src/forge2/`; `frontend-v2/src/forge` and `frontend-v2/src/agents` stay byte for
  byte as the record, and `scripts/research_archive.py` is untouched.
- Done: forge2 ports the Forge components (contracts and data layer imported from v1, not copied),
  the eight Forge route files render it, and the reverted U2 provenance is replayed onto it.
  `/forge`, `/worlds`, `/artifacts`, `/bench` and `/runs` are enforced (363 raw numbers to 0), and
  their replay pointers are checked to resolve. See `docs/u4-forge-v2.md`.
- Undo: point the eight route files back at `@/forge/…`, delete `src/forge2`, and move the five
  routes out of `ENFORCED` in `frontend-v2/scripts/verify-num.mjs`.

## 2026-11-29 — D0.5 publishes only registered-licence proxies (U6 stage 1, revised 2026-12-01)
- yfinance prices for SPY, QQQ, IWM and ^NSEI are licence-unclear, so the repo rule applies: local-only with a
  visible badge, never published. The published tournament uses two labelled proxies whose licence keys are
  registered in `src/data/license_policy.py`, with RF added back to get total returns: the French US market factor
  (SPY proxy) and the IIMA India market factor (NIFTY 50 proxy).
- The French 10-industry HiTec portfolio (QQQ proxy) and the ME Lo 30 size portfolio (IWM proxy) share the Data
  Library terms of `ken-french:daily-factors`, but their own keys are not registered. Following the methodology
  review on PR #53, they are treated as licence-unclear. They are LOCAL-ONLY, are listed under `dropped` in the
  sealed manifest, and run only in the replication, together with the four yfinance series. I did not edit the
  policy file.
- Your call: if you confirm the Data Library terms cover the size and industry portfolios, register their keys and
  they can be promoted as a new, separately versioned artifact (for example `dynamics-d0.5.1`). The sealed D0.5
  preregistration does not change.
- PySINDy 2.1.0 installed cleanly on Windows / Python 3.12. `arch==8.0.0`, `lightgbm==4.7.0` and `pysindy==2.1.0`
  are pinned in `requirements.txt` and `requirements-test.txt`. The seal also records exact numpy, scipy and
  pandas versions.
- Undo: to drop D0.5 entirely, delete `src/dynamics_d05`, `eval/dynamics_d05`, the three `scripts/*dynamics_d05*`
  files, the two tests and the two docs, and remove the three pins.

## 2026-12-01 — D0.5 verdicts labelled exploratory (BLAS threads) (U6 stage 2)
- **What happened.** The preregistration's compute budget says "One thread". The sealed runner set LightGBM to one job but did not cap the BLAS thread pool, so the development and holdout runs used multithreaded BLAS. Under it, the GARCH fits are not bit-reproducible across processes (≈1e-7–2e-5 relative). The US Holm SPA p is one bootstrap count from the 0.05 threshold, so the effect cannot be ruled out without re-scoring the holdout, and the one-pass rule forbids that.
- **Decision (conservative).** The stop contract is applied literally. The stage 2 verdicts are recorded as a dated deviation and labelled exploratory, reported exactly as computed. Claim flags were false anyway.
- **Your call.** If "one thread" was meant only as model-level parallelism, the deviation could be reclassified. That would be a docs change plus a re-freeze, made in a reviewed PR.
- **Prevention.** The registration script now pins BLAS to one thread, and the prospective evaluation must do the same.

## 2026-12-19 — decisions made overnight
- **Licence keys beside the sealed policy (#57).** `src/data/license_policy.py` is byte-frozen, so the French size and industry keys live in a registry beside it. A denial in the sealed policy still wins.
- **D0.5.1's decisive family.** It uses the family fixed before the D0.5 run (Holm across the six local-only series). A narrower family chosen now would change at least one label; the report says so.
- **Verifier ledger trust (#58).** The harness writes the trial ledger. A producer that never reports a search it ran elsewhere cannot be caught; the docs say so.
- **422 responses no longer repeat the request (#59).** FastAPI's default echoed the input, which can leak a password and crashed on some Unicode. Undo: remove the handler line in `backend/main.py`.
- **The demo is encoded in Chrome.** No ffmpeg is installed, so `frontend-v2/scripts/webm-to-mp4.mjs` re-encodes the recording with the browser's H.264 encoder.

## 2026-12-20 — decisions made overnight
- **The README was replaced (U17).** It had grown to 575 lines and parts were wrong. The old text is kept in `docs/project-history.md`. Undo: move it back.
- **CI installs pinned versions (U17).** `constraints.txt` holds the versions of a green run. To update them, take the versions from a newer green run. The daily data workflow (`organs.yml`) is byte-frozen, so it still installs the newest ones.
- **`finsight watch` takes a compound yearly return, not a Sharpe ratio (U18).** A ratio needs an estimate of volatility, and when volatility fell that raised false alarms to 70%.
- **Licence:** you chose Apache-2.0. It covers the code and documentation, not the market data.
