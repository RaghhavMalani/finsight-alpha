"""Find lookahead by changing the future.

``fn(data)`` is run on the real series, then again with every row after ``at`` altered. An honest
answer about row ``at`` cannot move. If it moves, that is proof of a leak, and the probe then finds
which future row it read. If it does not move, no leak was found in the trials made: that is not a
proof that there is none.

Truncating the series is the usual check. It misses a function that behaves well on short input but
reads ahead when the rows are there, and it cannot say how far ahead the function looked.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import numpy as np

# Each mode hides from a different kind of leak: a permutation keeps the mean and variance, a sign flip
# keeps the magnitudes, and a constant keeps nothing.
MODES: dict[str, Callable[[np.ndarray, np.random.Generator], np.ndarray]] = {
    "permute": lambda f, rng: rng.permutation(f, axis=0),
    "flip": lambda f, rng: -f,
    "amplify": lambda f, rng: f * (3.0 + rng.random()),
    "constant": lambda f, rng: np.broadcast_to(f[:1] + 1.0, f.shape).copy(),
}


def _same(a: np.ndarray, b: np.ndarray, tol: float) -> bool:
    return a.shape == b.shape and bool(np.allclose(a, b, rtol=tol, atol=tol, equal_nan=True))


def probe_lookahead(fn: Callable[[np.ndarray], Any], data: Any, at: int, *, trials: int = 8, seed: int = 0,
                    tol: float = 0.0) -> dict[str, Any]:
    """Does ``fn(data)`` depend on rows after ``at``? ``fn`` must return its answer about rows <= ``at``.

    Verdicts: LEAK, NO_LEAK_FOUND, or NOT_REPEATABLE when ``fn`` differs on identical input, in which
    case a changed answer would prove nothing. ``rows_ahead`` is the nearest and the furthest future
    row that changes the answer on its own (None when only a joint change does).
    """
    x = np.array(data, dtype=float)
    n_future = len(x) - 1 - at
    if not 0 <= at or n_future < 2:
        raise ValueError("the probe needs at least two rows after `at`")
    if type(trials) is not int or trials < 1:
        raise ValueError("trials must be a positive integer")

    def run(values: np.ndarray) -> np.ndarray:
        return np.atleast_1d(np.asarray(fn(values.copy()), dtype=float))

    base = run(x)
    out: dict[str, Any] = {"at": at, "future_rows": n_future, "tolerance": tol, "trials": 0, "moved": 0,
                           "modes_that_moved_it": [], "largest_change": None, "rows_ahead": None}
    if not _same(base, run(x), tol):
        return out | {"verdict": "NOT_REPEATABLE"}
    rng = np.random.default_rng(seed)
    moved: set[str] = set()
    largest = 0.0
    for k in range(trials):
        name = list(MODES)[k % len(MODES)]
        y = x.copy()
        y[at + 1:] = MODES[name](x[at + 1:], rng)
        if np.array_equal(y, x, equal_nan=True):
            continue  # this future cannot be altered this way, so nothing was tried
        out["trials"] += 1
        got = run(y)
        if _same(base, got, tol):
            continue
        moved.add(name)
        out["moved"] += 1
        gap = np.abs(got - base) if got.shape == base.shape else np.array([np.nan])
        largest = max(largest, float(np.nanmax(gap)) if np.isfinite(gap).any() else 0.0)
    if not out["trials"]:
        raise ValueError("no trial could change the future rows")
    if not moved:
        return out | {"verdict": "NO_LEAK_FOUND"}
    ahead = []
    for k in _rows_to_try(n_future):
        y = x.copy()
        y[at + k] = np.where(np.isfinite(y[at + k]), y[at + k] * -2.0 + 1.0, 1.0)
        if not _same(base, run(y), tol):
            ahead.append(k)
    return out | {"verdict": "LEAK", "modes_that_moved_it": sorted(moved), "largest_change": largest or None,
                  "rows_ahead": [min(ahead), max(ahead)] if ahead else None, "rows_tried": len(_rows_to_try(n_future))}


def _rows_to_try(n: int, dense: int = 32) -> list[int]:
    """Every near row, then a doubling grid, then the last row."""
    out = list(range(1, min(n, dense) + 1))
    k = dense * 2
    while k < n:
        out.append(k)
        k *= 2
    return sorted({*out, n})
