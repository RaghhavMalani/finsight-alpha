# U7 · Verifier network and anti-data-mining

`src/verifier_network/` adds eight independent verifiers beside the sealed Forge verifiers (`src/verifiers`). It reuses their `CheckResult` and `VerificationStatus` contracts unchanged.

A `Claim` carries what a producer computed (p-values, losses, Sharpe ratios, a series, parameters, an equation), never the producer's own grade. Each verifier grades one property:
- **PASS**: every check passes.
- **FAIL**: any check fails.
- **NOT_MEASURED**: a required input is missing. The missing input is named; it is never read as zero.

| Verifier | What fails it |
|---|---|
| `StatisticalPower` | Power below 0.8 at the declared smallest effect of interest (never observed-effect power), or n < 30. A null claim also fails if its 80%-power MDE exceeds the SESOI. |
| `MultipleTesting` | Any one of:<br>• the declared hypothesis count is below the search ledger's count;<br>• the Holm (family) or Bonferroni (ledger N) p is ≥ α;<br>• the BH q is ≥ 0.10;<br>• the deflated Sharpe is < 0.95 (Bailey and López de Prado, with N = max(ledger, trials));<br>• the Hansen SPA (White RC) p over every tried model against the best naive baseline is ≥ α. |
| `ParameterIdentifiability` | Any one of:<br>• the estimate sits on its estimator box;<br>• the SE is not finite;<br>• the profile-likelihood interval (cutoff 1.92, imported from D0.4.1) reaches the grid edge.<br>`adapters.hawkes_parameters` maps a D0.4.1 Hawkes fit onto its frozen log box, so D0.5's β = e^−2.3 fails. |
| `Stationarity` | ADF does not reject a unit root, or KPSS rejects level stationarity. |
| `StructuralBreak` | The QLR sup-F exceeds its 5% critical value (15% trimming; Stock and Watson table 14.5, from Andrews 2003), or the OLS-residual CUSUM rejects. |
| `BaselineDominance` | The mean loss is not below every naive baseline, or the one-sided Diebold–Mariano p (Newey–West, HLN correction) is ≥ α. |
| `EconomicPlausibility` | A declared sign or magnitude rule is violated. A rule without a reason is refused at construction, and no rule is invented by the verifier. |
| `TheoryComplexity` | More than 6 terms, or a BIC no better than the simpler baseline model. |

## Anti-data-mining

- **`TrialLedger`** is append-only. It counts distinct configurations, failed fits included. Re-running a configuration does not inflate the count, and deleting a failed fit cannot deflate it.
- **Shared splits.** `purged_kfold` and `purged_walk_forward` purge every training origin whose label window overlaps the test block, and embargo the origins just after it. `leaks()` names any origin that violates this.
- **`VerifierNetwork`** runs every verifier and refuses a claim whose `produced_by` is one of its own verifiers: the worker never grades itself. The verdict is:
  - REJECTED on any FAIL;
  - VERIFIED only if all eight measured and passed;
  - VERIFIED_PARTIAL if at least 3 measured and none failed;
  - INCOMPLETE otherwise.

## Sabotage tests (`tests/verifier_network`, 16)

Each verifier has a sound claim that passes and a sabotaged twin that must fail:
- a too-small sample;
- the best of 200 skill-less strategies: its raw p is < 0.05, but the FWER and deflated Sharpe checks fail it;
- an under-reported search;
- 20 noise models under SPA;
- a parameter on its bound, and a flat profile;
- a random walk;
- a mean shift;
- a model no better than naive;
- an implausible Sharpe;
- a 9-term equation;
- an unpurged split, which `leaks()` must catch;
- a self-grading producer.

A planted signal passes after correction, so the guards are not merely strict.

## Not done here

- Wiring the network into Forge runs and the Outcome Ledger (U9).
- Running it over the D0.5 finalists: their per-origin losses are not in the committed artifact, so `BaselineDominance` and SPA would be NOT_MEASURED there.
