# Ideas: what could make FinSight unusual

Ranked by how much each one adds over what is already here, and how soon it can be built honestly with data we hold. I did one quick web search, not a survey, so "rare" below is a judgement and not a finding. None of these needs a paid model call.

| # | Idea | Why it matters here | Builds on | Status |
|---|---|---|---|---|
| 1 | **Breaking point**: the smallest declared shock that flips a thesis | "Fragile" becomes a number: "this thesis breaks when NVDA falls x%". It also gives a map of which assumption breaks it first. | U8 forks | Built: `/worlds` |
| 2 | **Look-any-time evidence** (e-values) | D0.5 waits until 2028 for one look at p ≈ 0.05. An e-process can be checked every day and still keeps its error rate. | U9 ledger, U7 verifiers | Built for live strategies (U18): `finsight watch`. Not applied to D0.5 |
| 3 | **Claim linter**: paste any paragraph, and every number in it is traced to an artifact or marked untraced | Most AI finance text cannot be checked. This works on text from any model, with no model in the loop. | U2 provenance, U11 MCP | First part built with U11: sentences about D0.5 |
| 4 | **Lookahead fuzzer**: scramble everything after the as-of time and require the same answer | It catches leaks by experiment, not by review. It works on any thesis, factor or feature function. | MarketWorld | Built: `docs/lookahead-probe.md` |
| 5 | **Null twin**: beside each result, the same pipeline run on data with the signal destroyed | A reader sees how good a result looks when nothing is there. | U7, D0.5 | Not started |
| 6 | **Lifetime alpha account**: every test the project has ever run spends from one error budget | U7 corrects within a family. Nothing yet corrects across months of research. | U7 registry | Not started |
| 7 | **Graveyard**: a public page of rejected hypotheses with the reason each one died | Research tools show winners. The rejected list is the better evidence of care. | U7, U9 | Not started |
| 8 | **Claim certificate**: one file that lets a stranger re-check a claim offline | Holds the hashes, ledger head, code version and a short check script. Trust stops depending on this site. | U2, U9 | Half built (U17): `finsight verify` checks everything from a clone. One file per claim is still to do |
| 9 | **Disagreement map**: where the models disagree most, and whether disagreement predicted error | It uses model spread as information instead of averaging it away. | D0.5, U9 | Needs per-origin losses |
| 10 | **Logs worth learning from**: let the agent pick a random valid experiment in a small, declared share of runs | U13 failed because every logged model did nearly the same thing, so the logs never showed what a bad choice costs. Randomness with a recorded probability fixes that. | U13 | Waits for a spend cap |
| 11 | **Estimator exam**: grade offline estimators against an exact replay before trusting them anywhere | Usually nobody can check an offline estimate. Forge's sealed tasks can: U13's estimate said 0.79 and the truth was -0.10. | U13 | Started in U13 |
| 12 | **Drop `inspect`** from the agent's tools | It returns what the prompt already said. Without it, all 52 verified runs would sit on the cheapest path if the models otherwise behaved the same. | U13 | Waits for a spend cap |
| 13 | **Grade at the desk's door**: run `finsight grade` as a required check on a firm's own research repository, with the count of tries read from its run history | The count of tries is the one number people forget or understate. | U7, U17 | Not started |
| 14 | **Costs from real quotes**: spreads, depth and capacity for every published signal | It is the first question a trading firm asks, and this project cannot answer it yet. | U14 | Needs a paid intraday source |

## Notes on the top four

**1. Breaking point.** Reverse stress testing is well known in bank risk: start from the loss and search for the scenario. Here it is applied to a research claim. For one shock the search is over a single number. For two shocks it traces the boundary between "holds" and "breaks". Two rules keep it honest: the answer is a property of the thesis rule, not a probability, and a thesis that can flip more than once along the search is reported as such rather than given one number.

**2. Look-any-time evidence.** A p-value is valid for one planned look. An e-process is a running bet against the null: if the null is true its expected value never exceeds 1, so reaching 20 is evidence at the 5% level whenever you look. It has less power than one fixed look, so it complements the registered 2028 test and does not replace it. It must never be used to reclassify D0.5.

**3. Claim linter.** It finds each number in a text, looks for it in the pinned artifacts, and returns the file, pointer and hash, or "untraced". Rounding is allowed and shown. A match says the number exists in the evidence. It does not say the sentence around it is true, and the tool has to say so.

**4. Lookahead fuzzer.** Replace every row after the as-of time with noise, then run the function again. A changed answer proves a leak. An unchanged answer does not prove there is none, so the result is "no leak found in N trials".

## Parked

- Live paper-trading of any signal: no claim flag supports it.
- Language-model agents debating a thesis: waits for a spend cap (U10).
