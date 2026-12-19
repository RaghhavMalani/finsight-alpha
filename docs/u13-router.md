# U13: which experiment next?

Forge v0.2.5.1 logged 72 runs of three models on twelve sealed research tasks. 52 were verified and
exactly 1 of those took the cheapest valid path. Can a router learned from such logs waste less?

## What can be learned from

| Logs | Runs | Tasks | Use |
| --- | ---: | ---: | --- |
| v0.2.5 | 54 | 6 | training only |
| v0.2.5.1 | 72 | 12 | training and the score |
| v0.3 | 0 | 0 | none exists |

Actions: inspect, screen, event replay, test costs, test latency, stress, then accept, reject, abstain
or not comparable (the four ways to stop). The brief also lists querying fundamentals, macro and
Dynamics. No logged run ever did, so nothing can be learned about them and the router does not offer
them.

## How it is scored

Every experiment's result was sealed before any model ran. A policy can therefore be replayed exactly
on paths no model took, at no cost. The tests check that the replay gives all 126 logged runs the
grade they were given, and the v0.2.5.1 runs the spend they were charged (v0.2.5 did not price its
experiments, so it borrows the later price list), and that no path beats a sealed oracle.

`U = Q - 0.2 * dollars / 0.20 - 0.1 * calls / 7 - 1.0 * (accepted something that should be refused)`

Q is 1 when the original suite would have verified the run and 0 otherwise. Regret is the oracle's U
minus the policy's.

## Fixed before any learned policy was scored

- **Learner:** ridge regression (penalty 1) of utility on the features in `src/router/policy.py`, and
  then the best predicted action. Two versions: from the logs alone, and from every path through the
  frozen evidence of the training tasks.
- **Held out:** each task in turn, along with its matched pair if it has one. 10 groups.
- **Main comparison:** mean regret of the router learned from logs against the logged models, with a
  95% bootstrap interval over the groups. A reduction counts only if the interval excludes zero.
- **It also has to beat** the logged runs with the `inspect` call simply removed (it returns what the
  prompt already said), and a hand-written rule that reads the gate text and runs the named
  experiments.
- **Offline estimators:** direct, importance-weighted and doubly robust estimates from the logs are
  compared with the exact value. Usually nobody can check these; here the truth is known.

## Limits known in advance

- Twelve tasks, written by hand. The features and the rule were also written by hand after reading
  those tasks, so holding a task out does not hide it from the author. Nothing here shows that the
  router works on a new kind of task.
- The logged models hardly vary: in most states all six runs did the same thing. Logs like that say
  little about what else would have worked.

## Result

Scored once, after the freeze commit, on twelve held-out tasks (`eval/router/report.json`), then
**corrected on 2026-12-19** (`eval/router/erratum.json`). The figures here are the corrected ones.

| Policy | Verified | At zero regret | Accepted wrongly | Mean regret (95%) |
| --- | ---: | ---: | ---: | ---: |
| Logged models | 52 of 72 | 1 | 0 | 0.273 (0.075 to 0.505) |
| Logged models, `inspect` removed | 52 of 72 | 52 | 0 | 0.259 (0.061 to 0.491) |
| Hand-written gate rule | 11 of 12 | 11 | 0 | 0.081 (0.000 to 0.263) |
| Run every experiment | 10 of 12 | 0 | 1 | 0.414 (0.173 to 0.805) |
| **Learned from logs** | **0 of 12** | **0** | **1** | **1.000 (0.897 to 1.204)** |
| Learned from v0.2.5 logs only | 0 of 12 | 0 | 0 | 0.916 (0.892 to 0.947) |
| Learned from every training path | 9 of 12 | 0 | 0 | 0.431 (0.191 to 0.753) |

### Erratum

The replay left out one task's spending cap. `v0251_case_009` allows $0.09 of experiments, where
the other eleven scored tasks allow $0.20. Three published paths on that task spend $0.12, which the original suite would have
stopped. A review found it before the merge. `src/router/budget.py` now enforces the cap. How
policies learn, the score and the held-out groups are unchanged, and the frozen report stays as it was.
The router trained on every path was refitted, because its training paths now respect the cap.

| Figure | Published | Corrected |
| --- | ---: | ---: |
| Run every experiment, verified | 11 of 12 | 10 of 12 |
| Run every experiment, mean regret | 0.338 (0.148 to 0.739) | 0.414 (0.173 to 0.805) |
| Learned from every training path, mean regret | 0.436 (0.194 to 0.755) | 0.431 (0.191 to 0.753) |
| The same, reduction against the logged models | -0.163 (-0.429 to 0.026) | -0.158 (-0.426 to 0.030) |
| Follow-up router, mean regret | 0.353 | 0.345 |
| The same, reduction against the logged models | -0.080 (-0.401 to 0.256) | -0.072 (-0.386 to 0.257) |

The main result and every other row did not move.

### What it says

**The learned router failed.** It answers eleven tasks with "reject" and one with "accept", and never
runs an experiment. Its regret is worse than the logged models' by 0.727 (0.447 to 1.042), worse than
the same runs without `inspect` by 0.741 (0.461 to 1.056) and worse than the gate rule by 0.919
(0.894 to 0.951). Its one "accept" is wrong.

Why: in the logs, "reject" mostly followed evidence and was mostly right. No model rejected an idea
before testing it, so nothing in the logs says that this fails, and a formula fills the gap with
optimism.

**The offline estimate did not see it.** From the logs alone, the direct estimate puts this router at
about 0.79 per task. Exact replay gives -0.10 on average. No logged run follows its path, so the
importance-weighted estimate does not exist for any task, and the doubly robust one has nothing to
correct with and repeats the direct one. That missing number was the only warning.

**What does help needs no learning.** The prompt already contains everything `inspect` returns. Take
that call out of the 52 verified runs and all 52 are on the cheapest valid path, instead of 1. That
assumes the models would otherwise have done the same thing, which nobody has tested. The other 20
runs lose on the verdict or its evidence, not on spend.

The gate rule's reduction against the logged models is 0.192, with an interval that includes zero
(-0.120 to 0.477). It was also written by someone who had read these tasks.

### Follow-up, designed after seeing the above

`eval/router/followup.json` is exploratory. A router limited to actions the logs support in the same
kind of state verifies 9 of 12 tasks with no false accepts. Its corrected regret is 0.345, no better
than the logged models (reduction -0.072, interval -0.386 to 0.257).

**Decision:** no learned router is used anywhere in Forge. A fair retry needs logs in which
experiments were sometimes chosen at random, and new tasks nobody tuned a rule on.

## In the app

`/learn` (F4) shows the corrected result: the regret of six of the seven policies (not the one trained on
v0.2.5 logs only), the path it took on every held-out task
beside the cheapest valid one, and the offline estimate beside the exact value. The page draws a
pinned copy made by `scripts/export_router_view.py`.
