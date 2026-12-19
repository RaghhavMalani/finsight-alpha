# Dynamics D1–D4: results

One run, on 19 December 2026, from the freeze in commit `b38813e`. Questions, models and tests were
fixed first in `docs/dynamics-d1-preregistration.md`. Everything is **EXPLORATORY**: it uses public
history, and no claim flag is raised. Numbers: `eval/dynamics_d1/report.json`. In the app: F5,
Market physics.

| Question | Answer |
| --- | --- |
| D1. Do better models of chance forecast 20-session US market returns better? | Heston does. The jump models do not. |
| D2. Does susceptibility rise before broad sell-offs? | No. It was lower before them. |
| D3. Does one industry's day inform another's tomorrow? | No link survived, out of 90. |
| D4. Does D0.5's best equation-finding recipe for the US market, refitted to each industry, forecast better there? | No. All nine were rejected. |

## D1: densities

Mean log score above a normal curve with current volatility, over 412 separate forecasts:

| Model | Gain | p, Holm | Label |
| --- | ---: | ---: | --- |
| Heston | 0.032 | 0.019 | `BEATS_NORMAL` |
| Merton | -0.088 | 1.000 | `NO_EVIDENCE_BEYOND_NORMAL` |
| Merton, scaled to current volatility | -0.008 | 1.000 | `NO_EVIDENCE_BEYOND_NORMAL` |

Heston's gain is small, about 3% more density on what happened. It is also concentrated: 5 of the
412 forecasts supply 11.2 of the total gain of 13.1. All five were sharp falls. With those five gains set to zero, a check made
afterwards gives a one-sided p of 0.16. No stronger benchmark, such as GARCH
with fat tails, was in this test.

## D2: an Ising market

Fitted on the first 5,239 sessions and tested on the last 3,474, with 45 separate events:

| Added to volatility | Coefficient | Log loss (0.675 without) | p, Holm | Label |
| --- | ---: | ---: | ---: | --- |
| Susceptibility | -0.20 | 0.651 | 0.001 | `NO_EVIDENCE` |
| Mean coupling | -0.11 | 0.666 | 0.017 | `NO_EVIDENCE` |
| Magnetisation | -0.20 | 0.649 | 0.001 | `NO_EVIDENCE` |

The registered hypothesis needed a positive coefficient. All three are negative: when industries moved
in step *after the market was removed*, broad sell-offs were rarer. This opposite effect was noticed
afterwards, so it counts as an idea to register and test on new data. The baseline was also weak here.
Always forecasting the fitting years' average rate scores 0.673, which beats it.

## D3: information flow

None of the 90 pairs passed the first half, so the second half was never used. The smallest
p was 0.0015, or 0.135 after correction for 90 tries. Eleven pairs had an uncorrected p below 0.05, where
chance gives four or five. The pairs overlap, so that is a hint at most and not a test. The graph the brief asked for
(rates, banks, real estate, credit, equities, and Indian sectors) was **not measured**: we hold no
licensed daily data for those series.

## D4: discovered equations

D0.5's best SINDy recipe for the US market ran unchanged on nine industries with 7,697 forecasts each. It beat the simple
20-session average in eight of them (clearly in six), HAR in two and GARCH in none. The verifier network rejected all nine on
`baseline_dominance` and `multiple_testing`. Five of the nine equations have no curved term at all:
they are plain mean reversion. PySR was skipped because Julia is not installed.

## Details the registration left out

- D2 and D3 take out a trailing intercept as well as the trailing beta. The registration names only the beta.
- D3 draws its 9,999 shifts with replacement from 3,972 possible ones. Using every shift once gives the same
  smallest p, 0.0015, and changes no label.
- The solver's agreement with the closed forms was enforced by the tests, not inside the run.
