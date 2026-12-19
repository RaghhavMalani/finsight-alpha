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
