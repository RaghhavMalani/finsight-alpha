"""Purged walk-forward / k-fold splits with an embargo, shared by every verifier and search.

A label at origin ``i`` uses data through ``i + horizon``. A training origin leaks if its label
window overlaps the test block, or if it falls inside the embargo after the block (serial
correlation carries information forward). ``leaks`` names every violating origin.
"""

from __future__ import annotations

from typing import Iterator

import numpy as np


def purged_kfold(n: int, k: int, *, horizon: int, embargo: int) -> Iterator[tuple[np.ndarray, np.ndarray]]:
    if n <= 0 or k < 2 or k > n:
        raise ValueError("need n > 0 and 2 <= k <= n")
    if horizon < 0 or embargo < 0:
        raise ValueError("horizon and embargo are non-negative")
    edges = np.linspace(0, n, k + 1).astype(int)
    idx = np.arange(n)
    for a, b in zip(edges[:-1], edges[1:]):
        test = idx[a:b]
        keep = ~((idx + horizon >= a) & (idx < b)) & ~((idx >= b) & (idx < b + embargo))
        yield idx[keep], test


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
    bad = ((t + horizon >= a) & (t < b)) | ((t >= b) & (t < b + embargo))
    return [int(x) for x in t[bad]]
