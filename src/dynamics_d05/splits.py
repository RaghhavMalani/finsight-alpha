"""Purged, embargoed, expanding walk-forward over forecast origins.

A training origin s is kept for a test block [a, b] only if
    s <= a - PURGE - EMBARGO - 1   or   s >= b + HORIZON + EMBARGO + 1.
With PURGE >= HORIZON, every kept label window [s+1, s+h] ends before a: no train label
overlaps any test label window [t+1, t+h], t in [a, b]. Walk-forward folds use the left side only.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from . import spec


@dataclass(frozen=True)
class Fold:
    name: str
    train: np.ndarray
    test: np.ndarray

    @property
    def max_label_index(self) -> int:
        """Largest return index any training label touches."""
        return int(self.train.max()) + spec.HORIZON


@dataclass(frozen=True)
class Plan:
    folds: tuple[Fold, ...]
    holdout: Fold
    dev_last_return_index: int  # development stages never see returns beyond this index


def purge(candidates: np.ndarray, a: int, b: int, *, horizon: int = spec.HORIZON,
          purge_len: int = spec.PURGE, embargo: int = spec.EMBARGO) -> np.ndarray:
    if purge_len < horizon:
        raise ValueError("purge must be >= horizon because target windows overlap")
    candidates = np.asarray(candidates)
    keep = (candidates <= a - purge_len - embargo - 1) | (candidates >= b + horizon + embargo + 1)
    return candidates[keep]


def label_overlap(train: np.ndarray, test: np.ndarray, horizon: int = spec.HORIZON) -> bool:
    """True if any train label window [s+1, s+h] intersects any test label window [t+1, t+h]."""
    if len(train) == 0 or len(test) == 0:
        return False
    # [s+1, s+h] and [t+1, t+h] intersect iff |s - t| < h.
    test = np.sort(np.asarray(test))
    train = np.asarray(train)
    idx = np.searchsorted(test, train - horizon + 1, side="left")
    ok = idx < len(test)
    return bool(np.any(ok & (test[np.minimum(idx, len(test) - 1)] <= train + horizon - 1)))


def make_plan(n_returns: int, *, horizon: int = spec.HORIZON, warmup: int = spec.WARMUP,
              initial: int = spec.INITIAL_TRAIN_ORIGINS, folds: int = spec.DEV_FOLDS,
              holdout: int = spec.HOLDOUT_ORIGINS, purge_len: int = spec.PURGE,
              embargo: int = spec.EMBARGO) -> Plan:
    origins = np.arange(warmup, n_returns - horizon)
    if len(origins) < initial + folds * 20 + holdout + purge_len + embargo:
        raise ValueError("series too short for the preregistered plan")
    hs = int(origins[-holdout])
    dev = origins[origins <= hs - purge_len - embargo - 1]
    test_region = dev[initial:]
    edges = np.linspace(0, len(test_region), folds + 1).astype(int)
    out = []
    for k in range(folds):
        test = test_region[edges[k]: edges[k + 1]]
        a, b = int(test[0]), int(test[-1])
        train = purge(dev[dev < a], a, b, horizon=horizon, purge_len=purge_len, embargo=embargo)
        out.append(Fold(f"fold{k + 1}", train, test))
    hold = origins[origins >= hs]
    hold_train = purge(dev, hs, int(hold[-1]), horizon=horizon, purge_len=purge_len, embargo=embargo)
    return Plan(tuple(out), Fold("holdout", hold_train, hold), int(dev[-1]) + horizon)
