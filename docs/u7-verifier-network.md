# U7 · Verifier network and anti-data-mining

`src/verifier_network/` adds eight independent verifiers beside the sealed Forge verifiers (`src/verifiers`). It reuses their `CheckResult` and `VerificationStatus` contracts unchanged.

A `Claim` carries what a producer computed (p-values, losses, Sharpe ratios, a series, parameters, an equation), never the producer's own grade. Each verifier grades one property:
- **PASS**: every check passes.
- **FAIL**: any check fails.
- **NOT_MEASURED**: a required input is missing. The missing input is named; it is never read as zero. A verifier whose other checks passed but one could not run is NOT_MEASURED, never PASS.

Significance is graded at the claim's α, and `Claim` (and the network again, for any `Claim` subclass) refuses any α above the network's `POLICY_ALPHA` (0.05). A producer may test more strictly, never more loosely. Fail-to-reject tests (KPSS, CUSUM, QLR) are always graded at the policy α, because a smaller α would make them looser.

| Verifier | What fails it |
|---|---|
| `StatisticalPower` | Power below 0.8 at the declared smallest effect of interest (never observed-effect power), or n < 30. The declared n may not exceed the sample the ledger recorded for the claim (NOT_MEASURED without one). A null claim also fails if its 80%-power MDE exceeds the SESOI. |
| `MultipleTesting` | A search ledger is always required. It passes only if a significance check ran and passed (a ledger p with Holm or Bonferroni, the deflated Sharpe, or SPA), for a search of any size: bookkeeping checks alone (counts, ledger matches) are NOT_MEASURED. N is never below the hypotheses across the related scopes (see `LedgerRegistry`). Then any one of:<br>• the claim is not a recorded hypothesis in the ledger;<br>• the declared hypothesis count is below the search ledger's count;<br>• the claimed p, or a supplied family, differs from what the ledger recorded. A p the ledger never recorded is not graded;<br>• the claim's returns or losses differ from the data the ledger fingerprinted for it (catches tiled or trimmed returns);<br>• the Holm p is ≥ α. The family is the ledger's recorded p-values, used only when it holds one for every hypothesis; otherwise Bonferroni with the ledger N;<br>• the BH q (same ledger family) is ≥ 0.10;<br>• the claimed Sharpe differs from the one recomputed from `returns` (catches an annualised Sharpe against daily returns), or from the ledger's;<br>• supplied trial Sharpes differ from the ledger's;<br>• the deflated Sharpe is < 0.95 (Bailey and López de Prado). SR0 uses the ledger's recorded Sharpe for every evaluated hypothesis, with N counting failed fits too. A missing Sharpe, or zero dispersion across N > 1 trials, is listed as missing, never read as SR0 = 0;<br>• the loss columns given to SPA are not exactly the evaluated trials the ledger fingerprinted;<br>• the baselines are not exactly the ones the ledger recorded (same names, same losses);<br>• SPA tests only the family's lowest-loss model, so a claim for any other model is NOT_MEASURED (neither approved nor rejected). The loss horizon (SPA block and HAC lags) comes from the ledger, never the claim, and must be at most a quarter of the origins;<br>• the Hansen SPA (White RC) p is ≥ α, over every tried model against the best naive baseline. SPA without baselines recorded in the ledger is missing. |
| `ParameterIdentifiability` | Any one of:<br>• the estimate sits on its estimator box;<br>• the SE is not finite;<br>• the profile-likelihood interval (cutoff 1.92, imported from D0.4.1) reaches the grid edge;<br>• the profile is non-finite or misaligned with its grid.<br>`adapters.hawkes_parameters` maps a D0.4.1 Hawkes fit onto its frozen log box, so D0.5's β = e^−2.3 fails. |
| `Stationarity` | The series is not one the ledger fingerprinted for the claim (NOT_MEASURED without one), ADF does not reject a unit root at the claim's α, or KPSS rejects level stationarity at the policy α. statsmodels clips the KPSS p to [0.01, 0.10]. |
| `StructuralBreak` | The series is not one the ledger fingerprinted, the QLR sup-F exceeds its 5% critical value (15% trimming; Andrews 2003, as tabulated in Stock and Watson, 3rd edition, table 14.5), or the OLS-residual CUSUM rejects at the policy α. |
| `BaselineDominance` | The model's losses or the baselines differ from what the ledger fingerprinted (it is NOT_MEASURED without a ledger that recorded the baselines), a baseline is misaligned with the model's losses (a failed check, never a crash), the mean loss is not below every naive baseline, or the one-sided Diebold–Mariano p is ≥ α. It uses Bartlett (Newey–West) weights with max(h − 1, ⌊n^1/3⌋) lags, where h is the ledger's loss horizon (at most n/4; NOT_MEASURED otherwise) and applies the HLN factor to them. HLN derived that factor for the rectangular window, so this is a common, slightly conservative approximation. |
| `EconomicPlausibility` | A declared sign or magnitude rule is violated. A rule without a reason is refused at construction, and no rule is invented by the verifier. |
| `TheoryComplexity` | More than 6 terms, or a BIC no better than the simpler baseline model. |

## Anti-data-mining

- **`TrialLedger`** is append-only. It counts distinct configurations, failed fits included. Re-running a configuration does not inflate the count, and deleting a failed fit cannot deflate it. `record(..., p_value=)` stores each hypothesis's p. A re-run keeps its largest p, so re-fitting until a smaller p appears does not help. `record(..., sharpe=, data=)` stores each trial's per-period Sharpe (a re-run keeps its smallest) and a fingerprint of its returns or losses (sha256 of the float64 bytes and shape). A failed fit is recorded with `outcome="failed"`: it counts in N but needs no statistics. A claim's `claim_id` is the key `record` returned. `record_baseline(name, losses)` fingerprints each naive baseline. Baselines are not hypotheses and do not count in N; a name cannot be re-recorded with other data.
- **`LedgerRegistry`** holds the harness's ledgers, one per scope. A scope can be registered only once, and every ledger names its `family` (who ran the search) and its `loss_horizon`. The network looks a claim's ledger up by `claim.scope` and ignores any ledger the claim carries; `ledger_provenance` FAILs if the claim brought a different one. N is never smaller than the hypotheses across the **related** scopes: every scope of the same family, plus every scope that fingerprinted any of the claim's data. SPA and the deflated Sharpe correct within one scope's ledger, so each hypothesis in a related scope (or a larger declared count) adds a Bonferroni factor to them. So a search spread over 200 one-entry scopes is corrected with N = 200 whichever statistic it offers, a mined winner re-run alone in a fresh scope is corrected with the original search's N, and a candidate shared by two honest searches is graded over both instead of being blocked. Every fingerprint per hypothesis is kept (returns, losses, series, re-runs), so one does not shadow another. Trust boundary: the harness must assign families honestly; a producer that can open searches under many identities, or re-run on new data, is outside what the ledger can detect.
- **Who writes the ledger.** The verifiers believe what the ledger records, and Holm over recorded p-values is only as honest as the recording. The search harness must write the ledger as it evaluates each configuration, never the producer after it has seen the results. A producer that writes its own ledger can pad it, and no statistic can detect that.
- **Shared splits.** A test block [a, b) uses data in (a, b − 1 + h]. `purged_kfold` drops every training origin whose label window overlaps that span on either side: before the block, and the h origins after it, whose labels share returns with the block's last labels. It then drops an `embargo` of further origins. `purged_walk_forward` trains strictly before the block. `leaks()` applies the same rule and names any origin that violates it.
- **`VerifierNetwork`** runs every verifier and refuses a claim whose `produced_by` names one of its own verifiers. That guard is name-based. The real separation is structural: verifiers read the claim's data and never call the producer's code. The verdict is:
  - REJECTED on any FAIL;
  - VERIFIED only if all eight verifiers and `ledger_provenance` measured and passed;
  - VERIFIED_PARTIAL if at least 3 measured, none failed, and both mandatory results measured: `ledger_provenance` (it needs a registry) and `multiple_testing` (it needs a significance check). A claim with nothing tested is INCOMPLETE. Parameters, profiles, plausibility values and equation log-likelihoods are declared by the producer and cannot be checked against the ledger: those verifiers can reject a claim, but cannot lift it above INCOMPLETE on their own;
  - INCOMPLETE otherwise.

## Sabotage tests (`tests/verifier_network`, 46)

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
  - the mined winner re-run alone into a fresh scope, a claim carrying its own ledger, and a mined winner offered with no search statistic;
- after the fifth review:
  - a loss horizon of 100,000 (and 0, −5, 1.5), which no longer comes from the claim;
  - a mined winner with a declared count but no statistic, and an equation with no recorded test;
  - a search spread over 200 one-entry scopes of one family (Holm/Bonferroni over N = 200, and the same factor on SPA and the deflated Sharpe);
  - α = 0.01 on a series with a mean shift (still rejected);
  - a float32 α of 0.05 (accepted) and a `Claim` subclass that skips the α cap (refused);
  - a candidate shared by two honest searches (graded over both, not blocked);
  - a Sharpe claim and a loss claim on one hypothesis (both fingerprints accepted);
  - a misaligned baseline (a FAIL, not a crash) and a noise model beside a real one under SPA (NOT_MEASURED);
  - one sound preregistered claim that reaches VERIFIED_PARTIAL through the whole network.

Each test uses its own seeded generator, so results do not depend on test order.

A planted signal passes after correction, so the guards are not merely strict.

## Not done here

- Wiring the network into Forge runs and the Outcome Ledger (U9).
- Running it over the D0.5 finalists: their per-origin losses are not in the committed artifact, so `BaselineDominance` and SPA would be NOT_MEASURED there.
