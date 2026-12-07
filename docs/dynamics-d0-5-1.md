# Dynamics D0.5.1: the French size and industry proxies, published

`dynamics-d0.5.1` publishes the derived D0.5 results for two series that D0.5 ran only in its local-only replication. Both come from the Kenneth R. French Data Library:
- `us_hitec`: the 10-industry HiTec portfolio, value-weighted, a QQQ proxy.
- `us_small`: the ME Lo 30 size portfolio, value-weighted, an IWM proxy.

Each is a labelled research proxy, never the ETF. `dynamics-d0.5` is untouched; this is a separate versioned artifact, as the D0.5 preregistration allows ("QQQ and IWM proxies are not published": "they can be promoted later as a new, separately versioned artifact").

## What changed

- **Licence.** `ken-french:size-portfolios-daily` and `ken-french:industry10-daily` are registered in `src/licensing/registry.py` on the owner's decision of 2026-12-07. They use the same terms as `ken-french:daily-factors`: attributed derived publication only, no raw CRSP redistribution.
  - `src/data/license_policy.py` is byte-sealed by the factor and Risk Manager freezes, so the registry lives beside it. It answers only when the sealed policy has no decision for a key (UNVERIFIED or NOT_REGISTERED). Any sealed decision stands, including an organisation's NOT_GRANTED, revoked or expired grant. It refuses a key registered in both places.
  - The freeze does not hash the registry, so registering a later key cannot break it. Each series file carries its licence entry, and the verifier checks that entry against the registry.
- **Nothing was re-scored.** The numbers are the 2026-12-01 local-only run's own result files. Their SHA-256, and those of the input captures, are recorded. The run binds the D0.5 seal and spec. The raw bytes stay in the user data dir.

## Decisive labels: the family fixed before the run

The series were locked into the local-only scope, where Holm runs across its six series. That is the family that decides.

| Series | SPA p | Holm SPA p (×) | Benchmark MCS p, Holm | Label |
|---|---|---|---|---|
| `us_hitec` | 0.1237 | 0.2474 | 0.0618 | NO_EVIDENCE_BEYOND_PERSISTENCE |
| `us_small` | 0.0085 | **0.0510** (×6) | 0.0618 | NO_EVIDENCE_BEYOND_PERSISTENCE, **near threshold** |

`us_small` misses α = 0.05 by 0.001. One Monte Carlo SE of its Holm p is 0.0055: 85 draws out of 10,000 against a cut at 83. So the label is as fragile as D0.5's US label, in the other direction.

## Sensitivity: families chosen after the results (never decisive)

| Family | `us_small` Holm SPA p | `us_small` label |
|---|---|---|
| The two French series | 0.0170 | BEATS_PERSISTENCE |
| The four licensed series (with D0.5's two) | 0.0340 | BEATS_PERSISTENCE |

Either narrower family flips `us_small`. That is the forking-paths problem a family chosen after the results would hide, and it is why the locked family decides. Widening the family would also move D0.5's own p-values: in the four-series family, `us_market`'s Holm SPA p is 0.0747. D0.5's labels are decided in its own preregistered family and are not recomputed here.

## Status

**EXPLORATORY**, for two reasons:
- this is a post-hoc publication of results computed before the keys were registered;
- D0.5's BLAS-thread deviation applies.

All claim flags are false. The tests were already counted in the D0.5 ledger (local-only scope, 277 of 370). The four sensitivity labels are new and are counted in the report.

## Files and checks

- `eval/dynamics_d051/series-us_hitec.json`, `series-us_small.json`, `report.json` and `freeze.json`.
- `python scripts/freeze_dynamics_d0_5_1.py --check` rebuilds from the local result files and compares bytes. It needs the user data dir.
- `python scripts/verify_dynamics_d0_5_1.py` runs in CI from the committed files alone. It checks:
  - the frozen hashes, and that the D0.5 parent freeze is unchanged;
  - the licences;
  - the label rule and the Holm bounds;
  - the near-threshold note;
  - both sensitivity families;
  - that every claim flag is false and no raw series is published.
- `scripts/verify_dynamics_d0_5_1.py` anchors `freeze.json` by its sha (`EXPECTED_FREEZE_SHA256`), as D0.5 does. A series edit followed by a re-hashed `freeze.json` is still caught.
- `tests/test_dynamics_d051.py` adds sabotage cases. Each tamper also re-hashes `freeze.json` and the anchor is bypassed, so each case must be caught by its own guard: a flipped label, a family marked decisive, a Holm p that is not its own step-down product, the near flag, a claim flag set true, a changed licence entry, the EXPLORATORY status and a changed D0.5 freeze. A separate test checks that the anchor catches a re-hashed freeze, and that an organisation's licence denial stands.
