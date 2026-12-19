# U7 · Verifier network and anti-data-mining

`src/verifier_network/` adds eight verifiers beside the sealed Forge ones (`src/verifiers`) and reuses their result contracts.

**The design rule:** a claim names a hypothesis; it carries no data. The harness records each trial's data in a ledger while it searches, and the verifiers read it there. So a producer has nothing to tile, trim, swap or leave out.

```python
registry = LedgerRegistry()
ledger = registry.open("momentum-2026", family="agent-7", planned=len(grid), loss_horizon=20, smallest_effect=0.1)
ledger.record_baseline("naive", naive_losses)
for config in grid:
    key = ledger.record(config, losses=evaluate(config))
ledger.close()
VerifierNetwork(registry).run(Claim(key, "agent-7", "momentum-2026")).verdict
```

## The ledger

- **Written once.** Recording other data for the same hypothesis is refused. A run with another seed is another hypothesis, so a lucky re-run cannot replace a bad one.
- **N counts everything tried**, failed fits included. It covers every scope reachable through a shared family or a shared trial, however many steps away. Two trials are the same when their correlation passes 0.99999 in size, so a rescaled, shifted or flipped copy still matches, and so does one rounded to 1% of its spread. So splitting a search into one-entry scopes, or re-running the winner under another name, does not lower N.
- **Closed before grading.** An open search in any related scope leaves the claim INCOMPLETE.
- **When you grade does not matter.** A producer who watches results come in can stop at a lucky moment, so the correction depends on N alone. A family says before its first trial how many it plans: `open(..., planned=100)`, or one if it does not say. Up to that many, a claim pays for 100 tries at 61% of alpha. Where families are linked, the smallest plan counts, so a second family cannot choose its plan after seeing the first one's winner. Beyond the plan the room doubles (200, 400, ...) and the share falls (15%, 7%, ...). The shares add up to one, so a family's chance of any false pass from the corrected tests stays within alpha.
- **Verdicts never change.** A scope keeps the correction it was first graded with.
- **No gaps.** A missing or infinite value is refused on entry, and all losses in a scope must cover the same origins.

## The verifiers

Each gives PASS, FAIL or NOT_MEASURED. A missing input is named and never read as zero or as a pass.

| Verifier | What fails it |
|---|---|
| `MultipleTesting` | Any statistic the ledger holds for the claim that does not survive correction for N:<br>• **p-value:** Holm if all N have one, otherwise Bonferroni;<br>• **returns:** the deflated Sharpe, and a mean test that allows for dependence;<br>• **losses:** Diebold–Mariano against the hardest baseline. SPA over every model of the search must also pass, at plain alpha. |
| `StatisticalPower` | Nothing. It passes with power of 0.8 at the smallest effect fixed when the ledger was opened and 30 separate observations, and otherwise says what is short. Overlapping forecasts count once per horizon. |
| `BaselineDominance` | Not significantly better than each recorded baseline. |
| `Stationarity` | ADF keeps a unit root, or KPSS rejects stationarity. |
| `StructuralBreak` | QLR or CUSUM finds a break in mean or persistence. |
| `ParameterIdentifiability` | A parameter within a tenth of its standard error of a declared bound, a non-finite standard error, or a profile interval that reaches the edge of its grid. |
| `EconomicPlausibility` | A declared sign or size rule is broken. Every rule needs a reason. |
| `TheoryComplexity` | More than six terms, or a BIC no better than the simpler model's. |

**"No effect" claims** need an equivalence test on returns: the mean must be shown to be smaller than the smallest effect that matters. A large p-value is not enough, and a small one counts against the claim.

**Verdicts:**
- REJECTED: any FAIL.
- VERIFIED: all nine results pass (the eight, and `ledger_provenance`).
- VERIFIED_PARTIAL: no FAIL; provenance, `MultipleTesting` and at least one other ledger-backed verifier pass.
- INCOMPLETE: anything else.

Parameters, plausibility values and equations are the producer's own declarations. They can sink a claim but cannot lift it above INCOMPLETE.

## How well calibrated it is

The mean test behind Diebold–Mariano uses an equal-weighted-cosine variance with t critical values (Lazarus, Lewis, Stock and Watson 2018). It needs 20 separate forecast windows and at least 50 origins. In simulation at a nominal 5%:

| | Previous version | Now |
|---|---|---|
| Diebold–Mariano, 100 origins, horizon 20 | 12% | not graded: too few windows |
| Diebold–Mariano, 1,000 origins, horizon 20 | 9% | 5.8% |
| SPA, 100 origins, horizon 20 | 18% | not graded: too few windows |

SPA rejects far too often: at a nominal 3%, the best of 50 noise models passes it 15% of the time at 250 origins and 44% at 400 origins with horizon 20. It can only add a reason to refuse, because the Diebold–Mariano check must pass as well. Together they let 2 to 5% through, and 6 to 7% when losses are skewed to the right.

The deflated Sharpe departs from the published one. That reads the spread of Sharpes from the trials, so genuinely bad trials raise the bar (a strategy at t = 6 was rejected 99% of the time beside 49 losers) and near-copies lower it. Here the spread is what sampling alone gives, and only N matters.

SPA divides each loss difference by its own standard error. Without that, one useless model with ten times the noise hid a good one 87% of the time.

`Stationarity` and `StructuralBreak` also refuse sound series. At 500 points, at least one of them fails 7% of independent series, 14% of GARCH, 28% of AR(0.9) and 46% of AR(0.95). Record a series only when the claim depends on its being stable.

## What it cannot see

- **A harness that records falsely, or assigns families dishonestly.** The verifiers believe the ledger. A search that was never recorded, or run under an unrelated family on different data, leaves no trace.
- **Declared inputs**, as above.
- **Losses that have not happened yet.** A strategy with a steady gain and a 2% chance of a large loss can have a true mean of zero and a sample with no crash in it. In simulation, the best of 100 such strategies over 250 days was verified half the time. No test on those returns can tell.
- **A near-copy with real noise added.** Below a correlation of 0.99999 it counts as a new trial of its own family.
- **Dependence beyond the recorded horizon.** Strong autocorrelation that the horizon does not describe weakens the mean test.

## Splits

`purged_kfold` drops every training origin whose label overlaps the test block on either side, then an embargo. `purged_walk_forward` trains strictly before it. `leaks()` names any origin that breaks the rule.

## Tests

`tests/verifier_network` pairs sound claims with sabotaged twins, checks the false-alarm rate of the mean test and of grading as you go, and grades the best of many noise strategies and forecasters. Breaking each of 79 guards and formulas in turn made at least one test fail.

## Not done here

- Wiring the network into Forge runs and the Outcome Ledger.
- Grading the D0.5 finalists: their per-origin losses are not in the committed artifact.
