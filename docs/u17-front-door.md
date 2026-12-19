# U17 · Front door

A stranger should be able to check this project, and use a part of it, within minutes. Two commands and one file do that.

## `python -m finsight verify`

It runs the checks CI runs, on the committed files, four at a time. It is offline and writes nothing unless you pass `--json FILE`. Exit code 0 means that every check passed.

It shows that the published numbers follow from the committed files. It does not refit the models: those need licensed prices that are not in the repository. Left out because they take minutes: `scripts/verify_factors.py`, `scripts/verify_regimes.py`, `scripts/verify_data_organ.py` and the tests. CI runs those.

`scripts/verify_engine_certification.py` reports `SOURCE_DRIFT`, and that is expected. It certifies the v0.2.4 execution engine together with the files around it, and some of those have changed since. The old certificate stays as it was and does not cover the current code.

## `python -m finsight grade trials.csv`

| | |
| --- | --- |
| Input | One row per period and one column of returns for each configuration tried, as decimals. A first column of ISO dates is optional |
| `--pick NAME` | Grade this column instead of the best one. The correction still counts them all |
| `--also-tried N` | Tries whose returns were not kept. They count in the correction |
| `--smallest-effect SD` | The smallest mean return worth finding, in standard deviations per period. Without it, power is not measured |
| Exit code | 0 verified, 1 not verified, 2 the file cannot be graded |

A gap in the returns is refused, not filled with zero. The checks come from the [verifier network](u7-verifier-network.md). A check with nothing to read says "not measured", and then the best verdict possible is `VERIFIED_PARTIAL`.

### How often the grader is wrong

Measured on seeded normal returns with 40 configurations tried and 1% daily volatility. The best column is graded:

| Search | Days | Searches | Passed | Refused |
| --- | ---: | ---: | ---: | ---: |
| No edge anywhere | 504 | 200 | 0 | 200 |
| One true edge of 0.30% a day | 504 | 200 | 182 | 18 |
| One true edge of 0.15% a day | 1,260 | 100 | 77 | 23 |

Most wrong refusals come from running several checks, each at its own 5% limit. In the last row, 14 were structural breaks, 9 stationarity and 8 multiple testing (some failed more than one). Both edges are large: Sharpe ratios of about 4.8 and 2.4 a year. Real returns have fatter tails and changing volatility, which these simulations do not.

## `constraints.txt`

These are the versions of a green CI run. CI installs with them, so a new release of a dependency cannot change a result unnoticed. One CI job installs only what the README says, in a clean environment, and runs both commands.
