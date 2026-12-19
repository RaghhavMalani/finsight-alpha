# U17 · Front door

A stranger should be able to check this project, and use a part of it, within minutes. Two commands and one file do that.

## `python -m finsight verify`

It runs the checks CI runs, on the committed files, four at a time. It is offline and writes nothing unless you pass `--json FILE`. Exit code 0 means that every check passed.

It shows that the published numbers follow from the committed files. Three limits:

- **It does not refit the models.** The p-values of the tournament come from the losses of each forecast, which were not published. `verify` takes those p-values as recorded and works out everything after them: the Holm correction, the labels and the selections.
- **The charts drawn from prices are checked by hash only:** the phase portraits, landscapes and densities of the tournament page.
- **D1 to D4 and the router are checked by hash and against their web pages,** not computed again.
- **A hash check sees a changed file.** `finsight/evidence.json` holds the hashes, and `finsight/evidence.py` lists what it covers. Shared helper code outside that list is covered by the tests only. Someone who changes a file and its hash together is caught only by the Git history.

Left out because they take minutes: `scripts/verify_factors.py`, `scripts/verify_regimes.py`, `scripts/verify_data_organ.py` and the tests. CI runs those.

`scripts/verify_engine_certification.py` reports `SOURCE_DRIFT`, and that is expected. It certifies the v0.2.4 execution engine together with the files around it, and some of those have changed since. The old certificate stays as it was and does not cover the current code.

## `python -m finsight grade trials.csv`

| | |
| --- | --- |
| Input | One row per period and one column of returns for each configuration tried, as decimals. A first column of ISO dates, or of increasing whole numbers, is read as row labels |
| `--pick NAME` | Grade this column instead of the best one. The correction still counts them all |
| `--also-tried N` | Tries whose returns were not kept. They count in the correction |
| `--smallest-effect SD` | The smallest mean return worth finding, in standard deviations per period. Without it, power is not measured |
| Exit code | 0 verified, 1 not verified, 2 the file cannot be graded |

A gap in the returns is refused, not filled with zero. So are rows of the wrong width, repeated names, and returns so large that they look like percentages. Small percentages can still slip through, so check the "typical move" in the output. A configuration that traded in fewer than 10 periods is not graded, but it still counts as a try. The checks come from the [verifier network](u7-verifier-network.md). A check with nothing to read says "not measured", and then the best verdict possible is `VERIFIED_PARTIAL`.

### How often the grader is wrong

Measured on seeded normal returns with 40 configurations tried. First, grading the best column of each search:

| Search | Days | Searches | Passed | Refused |
| --- | ---: | ---: | ---: | ---: |
| No edge anywhere | 504 | 200 | 0 | 200 |
| One true edge, Sharpe ratio 4.8 a year | 504 | 200 | 182 | 18 |
| One true edge, Sharpe ratio 2.4 a year | 1,260 | 100 | 77 | 23 |

Then at ratios more like real ones, grading the column that truly has the edge, 100 searches each:

| True Sharpe ratio, per year | 5 years | 10 years |
| ---: | ---: | ---: |
| 1.0 | 5 pass | 16 pass |
| 1.5 | 24 pass | 70 pass |
| 2.0 | 63 pass | not run |

**A refusal means "not shown", not "no edge".** With 40 tries, the luckiest of 40 strategies without skill reaches a ratio of about 1 in five years, so a true 1 cannot stand out. More data helps; so does trying less. A few refusals in each row come from the stationarity and break checks, each at its own 5% limit. Real returns have fatter tails and changing volatility, which these simulations do not.

## `constraints.txt`

These are the versions of a green CI run. CI installs with them, so a new release of a dependency cannot change a result unnoticed. One CI job installs only what the README says, in a clean environment, and runs both commands.
