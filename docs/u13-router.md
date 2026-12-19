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

Scored once, after the freeze commit. `eval/router/report.json`, twelve held-out tasks.

| Policy | Verified | At zero regret | Mean regret (95%) |
| --- | ---: | ---: | ---: |
| Logged models | 52 of 72 | 1 | 0.273 (0.075 to 0.505) |
| Logged models, `inspect` removed | 52 of 72 | 52 | 0.259 (0.061 to 0.491) |
| Hand-written gate rule | 11 of 12 | 11 | 0.081 (0.000 to 0.263) |
| Run every experiment | 11 of 12 | 0 | 0.338 (0.148 to 0.739) |
| **Learned from logs** | **0 of 12** | **0** | **1.000 (0.897 to 1.204)** |
| Learned from every training path | 9 of 12 | 0 | 0.436 (0.194 to 0.755) |

**The learned router failed.** It answers eleven tasks with "reject" and one with "accept", and never
runs an experiment. Its regret is 0.727 worse than the logged models (0.447 to 1.042).

Why: in the logs, "reject" mostly followed evidence and was mostly right. No model rejected an idea
before testing it, so nothing in the logs says that this fails, and a formula fills the gap with
optimism.

**The offline estimate did not see it.** From the logs alone, the direct and doubly robust estimates
put this router at about 0.79 per task. Exact replay gives -0.10 on average. No logged run follows its path, so
the importance-weighted estimate does not exist for any task. That missing number was the only
warning.

**What does help needs no learning.** The prompt already contains everything `inspect` returns.
Without that call, all 52 verified runs would have been on the cheapest valid path instead of 1. The other
20 runs lose on the verdict or its evidence, not on spend.

The gate rule's reduction against the logged models is 0.192, with an interval that includes zero
(-0.120 to 0.477). It was also written by someone who had read these tasks.

### Follow-up, designed after seeing the above

`eval/router/followup.json` is exploratory. A router limited to actions the logs support in the same
kind of state verifies 9 of 12 tasks with no false accepts. Its regret is 0.353, no better than the
logged models (reduction -0.080, interval -0.401 to 0.256).

**Decision:** no learned router is used anywhere in Forge. A fair retry needs logs in which
experiments were sometimes chosen at random, and new tasks nobody tuned a rule on.

## In the app

`/learn` (F4) shows this result: each policy's regret, the path it took on every held-out task beside
the cheapest valid one, and the offline estimate beside the exact value. The page draws a pinned copy
made by `scripts/export_router_view.py`.
