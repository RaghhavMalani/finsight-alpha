"""Find lookahead by changing the future.

``fn(data)`` is run on the real series, then again with every row after ``at`` altered. An honest
answer about row ``at`` cannot move. If it moves by more than rounding, that is proof of a leak, and the
probe then finds which future rows it read. If it does not move, no leak was found in the trials made: that is not a
proof that there is none.

Truncating the series is the usual check. It misses a function that behaves well on short input but
reads ahead when the rows are there, and it cannot say how far ahead the function looked.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import numpy as np

def _step(f: np.ndarray) -> np.ndarray:
    """The largest value in each column, or 1 if it is all zeros. A fixed step of 1 would swamp a series of daily
    variances, and an honest FFT answer would then move by more than its own rounding."""
    size = np.where(np.isfinite(f), np.abs(f), 0.0).max(axis=0, keepdims=True)
    return np.where(size > 0, size, 1.0)


# Each mode hides from a different kind of leak: a permutation keeps the mean and variance, a sign flip
# keeps the magnitudes, and a constant keeps nothing.
MODES: dict[str, Callable[[np.ndarray, np.random.Generator], np.ndarray]] = {
    "permute": lambda f, rng: rng.permutation(f, axis=0),
    "flip": lambda f, rng: -f,
    "amplify": lambda f, rng: f * (3.0 + rng.random()),
    "constant": lambda f, rng: np.broadcast_to(f[:1] + _step(f), f.shape).copy(),
}


def _gap(a: np.ndarray, b: np.ndarray, unit: float, tol: float) -> float:
    """The largest change, as a share of the largest answer in its own column, so a large column cannot hide
    a change in a small one. A column of zeros or rounding is measured against ``unit``, the size of the
    smallest column of the data. Infinite if a value appears or vanishes."""
    if a.shape != b.shape:
        return np.inf
    differ = ~((a == b) | (np.isnan(a) & np.isnan(b)))
    if not differ.any():
        return 0.0
    if not (np.isfinite(a[differ]) & np.isfinite(b[differ])).all():
        return np.inf
    size = np.where(np.isfinite(a), np.abs(a), 0.0).max(axis=0, keepdims=True)
    size = np.broadcast_to(np.where(size > tol * unit, size, unit), a.shape)
    return float((np.abs(a - b)[differ] / size[differ]).max())


def probe_lookahead(fn: Callable[[np.ndarray], Any], data: Any, at: int, *, trials: int = 8, seed: int = 0,
                    tol: float = 1e-12) -> dict[str, Any]:
    """Does ``fn(data)`` depend on rows after ``at``? ``fn`` must return its answer about rows <= ``at``.

    Verdicts: LEAK; NO_LEAK_FOUND; ONLY_ROUNDING when the answer moved, but by no more than ``tol`` of the
    largest answer in its column, as an FFT over the whole series moves the last digits of honest answers;
    or NOT_REPEATABLE when ``fn`` differs on identical input, so that a changed answer would prove nothing.
    ``rounding_change`` is the largest such small change, in the answer's units. Look at it when one column
    or a one-dimensional answer mixes quantities of very different size: a real leak could be that small.
    ``rows_ahead`` is the nearest and the furthest future row that changes the
    answer on its own, or None when only a joint change does. It is exact when ``every_row_tried``;
    with more than 512 future rows only some are tried, and the true range may be wider.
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
    out: dict[str, Any] = {"at": at, "future_rows": n_future, "tolerance": tol, "trials": 0, "moved": 0, "modes_tried": [],
                           "modes_that_moved_it": [], "largest_change": None, "rounding_change": None, "rows_ahead": None}
    largest_by_column = np.where(np.isfinite(x), np.abs(x), 0.0).reshape(len(x), -1).max(axis=0)
    unit = float(min(largest_by_column[largest_by_column > 0], default=1.0))  # the smallest column sets the scale
    if _gap(base, run(x), unit, tol) > tol:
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
        out["modes_tried"] = sorted({*out["modes_tried"], name})
        got = run(y)
        change = np.abs(got - base) if got.shape == base.shape else np.array([np.nan])
        most = float(change[np.isfinite(change)].max()) if np.isfinite(change).any() else 0.0
        if _gap(base, got, unit, tol) <= tol:
            out["rounding_change"] = max(most, out["rounding_change"] or 0.0) or None
            continue
        moved.add(name)
        out["moved"] += 1
        largest = max(largest, most)
    if not out["trials"]:
        raise ValueError("no trial could change the future rows")
    if not moved:
        return out | {"verdict": "ONLY_ROUNDING" if out["rounding_change"] else "NO_LEAK_FOUND"}
    ahead, rows, step = [], _rows_to_try(n_future), _step(x[at + 1:])[0]
    for k in rows:
        y = x.copy()
        new = np.where(np.isfinite(x[at + k]), x[at + k] * -2.0 + step, step)
        y[at + k] = np.where(new == x[at + k], x[at + k] + step, new)  # a third of the step maps to itself
        if _gap(base, run(y), unit, tol) > tol:
            ahead.append(k)
    return out | {"verdict": "LEAK", "modes_that_moved_it": sorted(moved), "largest_change": largest or None,
                  "rows_ahead": [min(ahead), max(ahead)] if ahead else None, "every_row_tried": len(rows) == n_future}


def _rows_to_try(n: int, most: int = 512) -> list[int]:
    """Every row if there are at most ``most``; else the nearest half of that, and the rest spread to the last row."""
    if n <= most:
        return list(range(1, n + 1))
    near = most // 2
    return sorted({*range(1, near + 1), *(int(k) for k in np.linspace(near + 1, n, near))})
