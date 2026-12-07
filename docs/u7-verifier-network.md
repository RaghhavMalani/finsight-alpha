# U7 · Verifier network and anti-data-mining

`src/verifier_network/` adds eight independent verifiers beside the sealed Forge verifiers (`src/verifiers`). It reuses their `CheckResult` and `VerificationStatus` contracts unchanged.

A `Claim` carries what a producer computed (p-values, losses, Sharpe ratios, a series, parameters, an equation), never the producer's own grade. Each verifier grades one property:
- **PASS**: every check passes.
- **FAIL**: any check fails.
- **NOT_MEASURED**: a required input is missing. The missing input is named; it is never read as zero. A verifier whose other checks passed but one could not run is NOT_MEASURED, never PASS.

Significance is graded at the claim's α, and `Claim` refuses any α above the network's `POLICY_ALPHA` (0.05). A producer may test more strictly, never more loosely.

| Verifier | What fails it |
|---|---|
| `StatisticalPower` | Power below 0.8 at the declared smallest effect of interest (never observed-effect power), or n < 30. A null claim also fails if its 80%-power MDE exceeds the SESOI. |
| `MultipleTesting` | A search ledger is required whenever a p-value, Sharpe, trial or model losses, or an equation is graded. When the ledger holds more than one hypothesis, a selection-aware check (a ledger p with Holm or Bonferroni, the deflated Sharpe, or SPA) must run, or the result is NOT_MEASURED. Then any one of:<br>• the claim is not a recorded hypothesis in the ledger;<br>• the declared hypothesis count is below the search ledger's count;<br>• the claimed p, or a supplied family, differs from what the ledger recorded. A p the ledger never recorded is not graded;<br>• the claim's returns or losses differ from the data the ledger fingerprinted for it (catches tiled or trimmed returns);<br>• the Holm p is ≥ α. The family is the ledger's recorded p-values, used only when it holds one for every hypothesis; otherwise Bonferroni with the ledger N;<br>• the BH q (same ledger family) is ≥ 0.10;<br>• the claimed Sharpe differs from the one recomputed from `returns` (catches an annualised Sharpe against daily returns), or from the ledger's;<br>• supplied trial Sharpes differ from the ledger's;<br>• the deflated Sharpe is < 0.95 (Bailey and López de Prado). SR0 uses the ledger's recorded Sharpe for every evaluated hypothesis, with N counting failed fits too. A missing Sharpe, or zero dispersion across N > 1 trials, is listed as missing, never read as SR0 = 0;<br>• the loss columns given to SPA are not exactly the evaluated trials the ledger fingerprinted;<br>• the baselines are not exactly the ones the ledger recorded (same names, same losses);<br>• the claimed model is not the lowest-loss model tried. SPA tests the family's best model, so it approves only that one;<br>• the Hansen SPA (White RC) p is ≥ α, over every tried model against the best naive baseline. SPA without baselines recorded in the ledger is missing. |
| `ParameterIdentifiability` | Any one of:<br>• the estimate sits on its estimator box;<br>• the SE is not finite;<br>• the profile-likelihood interval (cutoff 1.92, imported from D0.4.1) reaches the grid edge;<br>• the profile is non-finite or misaligned with its grid.<br>`adapters.hawkes_parameters` maps a D0.4.1 Hawkes fit onto its frozen log box, so D0.5's β = e^−2.3 fails. |
| `Stationarity` | ADF does not reject a unit root, or KPSS rejects level stationarity. statsmodels clips the KPSS p to [0.01, 0.10]; the policy α (at most 0.05) keeps a pass reachable. |
| `StructuralBreak` | The QLR sup-F exceeds its 5% critical value (15% trimming; Andrews 2003, as tabulated in Stock and Watson, 3rd edition, table 14.5), or the OLS-residual CUSUM rejects. |
| `BaselineDominance` | The model's losses or the baselines differ from what the ledger fingerprinted (it is NOT_MEASURED without a ledger that recorded the baselines), the mean loss is not below every naive baseline, or the one-sided Diebold–Mariano p is ≥ α. It uses Bartlett (Newey–West) weights with max(h − 1, ⌊n^1/3⌋) lags and applies the HLN factor to them. HLN derived that factor for the rectangular window, so this is a common, slightly conservative approximation. |
| `EconomicPlausibility` | A declared sign or magnitude rule is violated. A rule without a reason is refused at construction, and no rule is invented by the verifier. |
| `TheoryComplexity` | More than 6 terms, or a BIC no better than the simpler baseline model. |

## Anti-data-mining

- **`TrialLedger`** is append-only. It counts distinct configurations, failed fits included. Re-running a configuration does not inflate the count, and deleting a failed fit cannot deflate it. `record(..., p_value=)` stores each hypothesis's p. A re-run keeps its largest p, so re-fitting until a smaller p appears does not help. `record(..., sharpe=, data=)` stores each trial's per-period Sharpe (a re-run keeps its smallest) and a fingerprint of its returns or losses (sha256 of the float64 bytes and shape). A failed fit is recorded with `outcome="failed"`: it counts in N but needs no statistics. A claim's `claim_id` is the key `record` returned. `record_baseline(name, losses)` fingerprints each naive baseline. Baselines are not hypotheses and do not count in N; a name cannot be re-recorded with other data.
- **`LedgerRegistry`** holds the harness's ledgers, one per scope, and a scope can be registered only once. The network looks a claim's ledger up by `claim.scope` and ignores any ledger the claim carries. A `ledger_provenance` result FAILs if the claim brought a different ledger, or if the claim's data fingerprint appears in another scope: a mined winner re-run alone into a fresh one-entry ledger is traced back to its search. A re-run with different data (a new sample) is a new hypothesis and is not caught; that is the harness's responsibility.
- **Who writes the ledger.** The verifiers believe what the ledger records, and Holm over recorded p-values is only as honest as the recording. The search harness must write the ledger as it evaluates each configuration, never the producer after it has seen the results. A producer that writes its own ledger can pad it, and no statistic can detect that.
- **Shared splits.** A test block [a, b) uses data in (a, b − 1 + h]. `purged_kfold` drops every training origin whose label window overlaps that span on either side: before the block, and the h origins after it, whose labels share returns with the block's last labels. It then drops an `embargo` of further origins. `purged_walk_forward` trains strictly before the block. `leaks()` applies the same rule and names any origin that violates it.
- **`VerifierNetwork`** runs every verifier and refuses a claim whose `produced_by` names one of its own verifiers. That guard is name-based. The real separation is structural: verifiers read the claim's data and never call the producer's code. The verdict is:
  - REJECTED on any FAIL;
  - VERIFIED only if all eight verifiers and `ledger_provenance` measured and passed;
  - VERIFIED_PARTIAL if at least 3 measured, none failed, and both mandatory results measured: `ledger_provenance` (it needs a registry) and `multiple_testing`. Both are mandatory for every claim, so a claim offered through plausibility rules, parameters and a series alone, with no tested statistic, is INCOMPLETE;
  - INCOMPLETE otherwise.

## Sabotage tests (`tests/verifier_network`, 39)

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
- a self-grading producer;
- after the adversarial review:
  - a family padded with 99 fake p-values of 1e-10;
  - a claimed p that differs from the ledger;
  - a re-run that keeps its largest p;
  - one trial Sharpe against a ledger of 100;
  - an annualised Sharpe;
  - SPA with 20 columns for 200 hypotheses;
  - a NaN or misaligned profile;
  - KPSS at α = 0.10;
  - purging with embargo < horizon;
  - a missing ledger, or only a declared count, that cannot reach VERIFIED_PARTIAL;
- after the re-review:
  - 200 fake zero trial Sharpes;
  - a flat ledger with zero dispersion;
  - a partial pass that must be NOT_MEASURED;
  - a claim missing from its ledger;
- after the third review:
  - returns tiled 40 times;
  - SPA over the winner plus 49 junk columns;
  - a loss fingerprint missing for some trials;
  - SPA without a baseline;
  - a mined best-of-500 forecaster that offers only model losses;
  - a p the ledger never recorded;
  - a failed fit that must not block a sound claim;
  - one preregistered test with a one-entry ledger, which must pass;
- after the fourth review:
  - α = 0.10, 0.5 or 0.99 is refused;
  - a baseline weakened ×1.5 under SPA and Diebold–Mariano, and a ledger with no baselines;
  - SPA passing because of one real model while a noise model is claimed;
  - the mined winner re-run alone into a fresh scope, a claim carrying its own ledger, and a mined winner offered with no search statistic.

Each test uses its own seeded generator, so results do not depend on test order.

A planted signal passes after correction, so the guards are not merely strict.

## Not done here

- Wiring the network into Forge runs and the Outcome Ledger (U9).
- Running it over the D0.5 finalists: their per-origin losses are not in the committed artifact, so `BaselineDominance` and SPA would be NOT_MEASURED there.
