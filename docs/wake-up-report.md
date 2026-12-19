# Wake-up report — 19 Dec 2026

## The two things you asked
- **Vercel:** https://finsight-alpha-web.vercel.app loads for a logged-out visitor. It shows D0.5 with its exploratory label and near-threshold note.
- **MP4 demo:** `docs/demo/finsight-forge-demo.mp4` (162 s, 1280×720, H.264, 29 MB). It now includes the D0.5 scoreboard and physics lab. The WebM is gone.

## Merged since the last report (25 Nov)
- **#47 to #55** The first demo video, provenance on nine routes, the new Forge UI, and D0.5 from preregistration to freeze.
- **#56** F5 D0.5 scoreboard and physics lab, salvaged from the stopped sub-agent.
- **#57** `dynamics-d0.5.1`: French size and HiTec portfolios under registered keys. D0.5 is untouched and still exploratory.
- **#59** U8 world forks: fork tree, diffs and "does the thesis survive?" on `/worlds`.
- **#58** U7 verifier network: eight statistical verifiers and a provenance check, plus a ledger that counts every trial. It trusts what it is told: a runner that records false losses is not detected.

## #58: was the code or the test wrong?
- **The `family` errors:** the tests were out of date. The ledger does need to know who ran a search.
- **`test_baseline_dominance`:** the test was right that misaligned losses must be refused. The ledger now refuses them when they are recorded.
- **`test_spa_approves_only_the_best_tried_model`:** the test was right that a noise model beside a real one must fail. SPA cannot say that about a single model, so each claim's own corrected comparison now does.
- Five review rounds found deeper faults, all fixed. The last: a producer who watched results come in could stop at a lucky moment. The same trick now gets noise through 1 to 4% of the time, against a 5% limit (6 to 7% when losses are very skewed).

## Next, one PR at a time
- Built and waiting their turn: U9 outcome ledger, U11 MCP server, U12 dynamics, U13 router, U14 risk depth. U10 stays a labelled dry run.
- **U12 ran once, as registered.** Heston densities beat a normal curve on US market returns (corrected p 0.019). The jump models, the early-warning signal, the information-flow links and all nine discovered equations did not hold up.
- **U13's learned router failed,** and the usual offline estimate said it would do well. It is not used.
- **U14, still in progress:** the Risk state was filling towards a limit of 100 source records per issue (6 to 19 in 13 days). The fix keeps the newest 30 and checks the rest against the sealed source.
- `docs/ideas.md` arrives with U9.

## Needs you (≤5)
- **`FINSIGHT_SEC_CONTACT` is unset.** SEC EDGAR returns 403, so fundamentals use a labelled fixture.
- **Spend cap is $0.** U10 stays a dry run until you set one.

## Known local failure
- `test_forge_sandbox` fails its memory-limit check on this PC when run from a virtual environment, on `main` as well. The check watches the venv launcher, not the Python process it starts. It passes with the system Python and in CI.

## Spend
- Model API: $0 of $0.
