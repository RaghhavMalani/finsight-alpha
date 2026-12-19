"""D3: lag-one transfer entropy between industries, with circular-shift surrogates and a confirmation half."""

from __future__ import annotations

from typing import Any

import numpy as np

from src.verifier_network.stats import holm

from . import spec
from .ising import market_adjusted, trailing


def symbols(x: np.ndarray, bins: int = spec.BINS) -> np.ndarray:
    """Equal-count bins per column, 0 the lowest."""
    ranks = np.argsort(np.argsort(x, axis=0, kind="stable"), axis=0, kind="stable")
    return (ranks * bins // len(x)).astype(np.int64)


def _entropy(counts: np.ndarray, axis: int) -> np.ndarray:
    total = counts.sum(axis=axis, keepdims=True)
    p = counts / total
    return -np.where(p > 0, p * np.log2(np.where(p > 0, p, 1)), 0).sum(axis=axis)


def transfer_entropy(target: np.ndarray, sources: np.ndarray, bins: int = spec.BINS) -> np.ndarray:
    """Bits from each column of ``sources`` (time t) to ``target`` (t+1), given target at t. Plug-in estimate."""
    code = target[1:] * bins + target[:-1]  # (next, own past)
    k, cells = sources.shape[1], bins ** 3
    flat = (sources[:-1] + bins * code[:, None]) + cells * np.arange(k)
    c = np.bincount(flat.ravel(), minlength=cells * k).reshape(k, bins, bins, bins)  # source col, next, past, source
    joint = _entropy(c, axis=1)  # H(next | past, source) per (past, source)
    alone = _entropy(c.sum(axis=3), axis=1)  # H(next | past) per past
    n = len(code)
    return ((c.sum(axis=(1, 3)) / n) * alone).sum(axis=1) - ((c.sum(axis=1) / n) * joint).sum(axis=(1, 2))


def p_values(s: np.ndarray, pairs: list[tuple[int, int]], rng: np.random.Generator, n: int = spec.SURROGATES,
             batch: int = 200) -> dict[tuple[int, int], dict[str, float]]:
    """(source, target) -> observed TE, surrogate mean and the one-sided p with the observed value counted."""
    T = len(s)
    shifts = rng.integers(spec.MIN_SHIFT, T - spec.MIN_SHIFT + 1, size=n)
    out = {}
    for j, i in pairs:
        seen = float(transfer_entropy(s[:, i], s[:, [j]])[0])
        null = np.empty(n)
        for a in range(0, n, batch):
            block = shifts[a: a + batch]
            idx = (np.arange(T)[:, None] - block[None, :]) % T
            null[a: a + len(block)] = transfer_entropy(s[:, i], s[:, j][idx])
        out[j, i] = {"te_bits": seen, "surrogate_mean": float(null.mean()), "p": float((1 + (null >= seen - 1e-15).sum()) / (n + 1))}
    return out


def run_test(industries: np.ndarray, market: np.ndarray, *, seed: int = spec.SEEDS["surrogates"],
             n: int = spec.SURROGATES) -> dict[str, Any]:
    e = market_adjusted(industries, market)
    e = e[int(np.argmax(np.isfinite(e).all(axis=1))):]
    sd = trailing(e, spec.SD_WINDOW, "sd")
    z = e[spec.SD_WINDOW:] / sd[spec.SD_WINDOW - 1: -1]  # scaled by the sessions before it
    half = len(z) // 2
    k = z.shape[1]
    rng = np.random.default_rng(seed)
    pairs = [(j, i) for j in range(k) for i in range(k) if i != j]
    first = p_values(symbols(z[:half]), pairs, rng, n)
    adjusted = holm({pr: v["p"] for pr, v in first.items()})
    found = [pr for pr in pairs if adjusted[pr] <= spec.ALPHA]
    second = p_values(symbols(z[half:]), found, rng, n) if found else {}
    confirmed = holm({pr: v["p"] for pr, v in second.items()})
    edges = []
    for j, i in pairs:
        row = {"source": spec.INDUSTRIES[j], "target": spec.INDUSTRIES[i], "discovery": {**first[j, i], "p_holm": adjusted[j, i]},
               "confirmation": {**second[j, i], "p_holm": confirmed[j, i]} if (j, i) in second else None}
        row["label"] = ("NOT_DISCOVERED" if row["confirmation"] is None else
                        "CONFIRMED" if confirmed[j, i] <= spec.ALPHA else "NOT_CONFIRMED")
        edges.append(row)
    return {"edges": edges, "n_pairs": len(pairs), "n_discovered": len(found),
            "n_confirmed": sum(e["label"] == "CONFIRMED" for e in edges), "sessions_per_half": [half, len(z) - half]}
