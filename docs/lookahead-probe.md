# Lookahead probe

`src/leakcheck/probe.py` tests for lookahead by experiment. It runs a function, changes every row after a chosen time, and runs it again. An honest answer about the past cannot move.

- **LEAK**: the answer moved by more than rounding (by default, one part in 10¹² of the largest answer in its column). For a function that gives the same answer twice, this is proof. The probe also reports the nearest and furthest future row that changes the answer on its own. It tries every future row up to 512; beyond that it tries a spread of them, says so, and the true range may be wider.
- **NO_LEAK_FOUND**: nothing moved at all in the trials made. This is not proof that there is no leak.
- **ONLY_ROUNDING**: the answer moved, but by less than that. An FFT over the whole series does this to honest answers. `rounding_change` gives the size; check it if one column mixes quantities of very different size. The reverse can happen too: if an answer is exactly zero up to the as-of row and some input column is a million times smaller than the others, rounding alone can read as a leak. Give such columns similar units first.
- **NOT_REPEATABLE**: the function differs on identical input, so a changed answer would prove nothing.

The future is reordered, sign-flipped, amplified and flattened in turn, because each kind of leak hides from at least one of them. For example, a full-sample standard deviation does not move when the future is only reordered.

Cutting the series short is the usual check. It misses a function that reads ahead only when the rows are there, and it cannot say how far ahead the function looked.

## What it was run on (tests/leakcheck)

| Target | Result |
|---|---|
| Four functions with planted leaks | LEAK in each, with the right rows named |
| The eight D0.5 model families, one configuration each, predictions on synthetic returns | NO_LEAK_FOUND |
| The signal research features, without targets | NO_LEAK_FOUND |

One thing turned up along the way. `add_regime_features_to_ml_dataset` said it merged "without lookahead bias", but it only joins on the date. If the regime model was fitted on the whole sample, its past labels already know the future. No script or route calls it. The file is sealed by earlier freezes, so its docstring still makes that claim.
