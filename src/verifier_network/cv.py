"""Purged walk-forward / k-fold splits with an embargo, shared by every verifier and search.

A label at origin ``i`` uses data through ``i + horizon``. A test block of origins [a, b) uses
data in (a, b - 1 + horizon]. A training origin leaks if its label window overlaps that span on
either side: before the block (t + horizon >= a) or after it (t < b + horizon, whose label shares
returns with the block's last labels). After that purge an ``embargo`` of further origins is
dropped too, since serial correlation carries information forward. ``leaks`` names every
violating origin; it and ``purged_kfold`` use one rule.
"""

from __future__ import annotations

from typing import Iterator

import numpy as np


def _purged(t: np.ndarray, a: int, b: int, horizon: int, embargo: int) -> np.ndarray:
    """Origins whose label window overlaps the test span (a, b - 1 + horizon], or sit in the embargo after it."""
    return (t + horizon >= a) & (t < b + horizon + embargo)


def purged_kfold(n: int, k: int, *, horizon: int, embargo: int) -> Iterator[tuple[np.ndarray, np.ndarray]]:
    if n <= 0 or k < 2 or k > n:
        raise ValueError("need n > 0 and 2 <= k <= n")
    if horizon < 0 or embargo < 0:
        raise ValueError("horizon and embargo are non-negative")
    edges = np.linspace(0, n, k + 1).astype(int)
    idx = np.arange(n)
    for a, b in zip(edges[:-1], edges[1:]):
        yield idx[~_purged(idx, a, b, horizon, embargo)], idx[a:b]


def purged_walk_forward(n: int, *, initial: int, step: int,
                        horizon: int) -> Iterator[tuple[np.ndarray, np.ndarray]]:
    """Expanding window: train strictly before the test block, purged by the label horizon.

    Training never follows the test block here, so no embargo is needed.
    """
    if initial <= horizon or step < 1:
        raise ValueError("need initial > horizon and step >= 1")
    start = initial
    while start < n:
        end = min(n, start + step)
        yield np.arange(0, start - horizon), np.arange(start, end)
        start = end


def leaks(train: np.ndarray, test: np.ndarray, *, horizon: int, embargo: int) -> list[int]:
    """Training origins whose label window touches the test block or sits in its embargo."""
    if len(test) == 0:
        return []
    a, b = int(np.min(test)), int(np.max(test)) + 1
    t = np.asarray(train)
    return [int(x) for x in t[_purged(t, a, b, horizon, embargo)]]
