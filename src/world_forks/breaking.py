"""The breaking point of a thesis: the smallest declared shock that changes its decision.

Reverse stress testing, applied to a research claim instead of a loss. One shock is searched
outward from zero; two shocks give a map of where the decision holds. The answer describes the
thesis rule on this world. It is not a probability and says nothing about how likely the shock is.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from src.world.market_world import MarketWorld, MarketWorldError

from .forks import ScopedShock, Thesis, fork_world


@dataclass(frozen=True)
class Axis:
    """One declared shock of variable size ``x``: ``multiply`` scales by 1 + x, ``add`` adds x."""

    key: str
    label: str
    dataset: str
    column: str
    operation: str
    low: float
    high: float

    def __post_init__(self) -> None:
        if self.operation not in {"multiply", "add"}:
            raise MarketWorldError("an axis multiplies or adds")
        if not self.low < 0 < self.high:
            raise MarketWorldError("an axis range must contain zero, the unshocked world")
        if self.operation == "multiply" and self.low <= -1:
            raise MarketWorldError("a relative shock must stay above -100%")

    def shock(self, x: float) -> ScopedShock:
        return ScopedShock(self.dataset, self.column, self.operation, 1 + x if self.operation == "multiply" else x)

    def to_dict(self) -> dict[str, Any]:
        return {k: getattr(self, k) for k in ("key", "label", "dataset", "column", "operation", "low", "high")}


def prober(world: MarketWorld, thesis: Thesis) -> Callable[..., str]:
    """``probe((axis, x), ...)``: the decision after those moves (a zero move is not applied)."""
    parent_id = world.world_id

    def probe(*moves: tuple[Axis, float]) -> str:
        shocks = [axis.shock(float(x)) for axis, x in moves if x != 0]
        return thesis(fork_world(world, "probe", shocks, parent_id=parent_id) if shocks else world).decision

    return probe


def typical_move(world: MarketWorld, axis: Axis) -> float | None:
    """Standard deviation of the column's visible one-step moves; None when it cannot be estimated."""
    s = pd.to_numeric(world.data(axis.dataset)[axis.column], errors="coerce").dropna().to_numpy(dtype=float)
    moves = np.diff(s) / s[:-1] if axis.operation == "multiply" else np.diff(s)
    moves = moves[np.isfinite(moves)]
    sd = float(np.std(moves, ddof=1)) if len(moves) >= 20 else 0.0
    return sd if sd > 0 else None


def _search(probe: Callable[..., str], axis: Axis, end: float, steps: int, tol: float) -> dict[str, Any]:
    """Every decision change from zero out to ``end``, each refined by bisection."""
    xs = np.linspace(0.0, end, steps + 1)
    seen = [probe((axis, x)) for x in xs]
    changes, again = [], False
    for i in range(steps):
        if seen[i] == seen[i + 1]:
            continue
        near, far = float(xs[i]), float(xs[i + 1])
        after = seen[i + 1]
        while abs(far - near) > tol:
            mid = (near + far) / 2
            d = probe((axis, mid))
            near, far, after = (mid, far, after) if d == seen[i] else (near, mid, d)
        changes.append({"x": far, "holds_to": near, "from": seen[i], "to": after})
        again = again or after != seen[i + 1]  # a second change inside this step
    return {"searched_to": end, "step": abs(end) / steps, "changes": changes,
            "breaks_at": changes[0]["x"] if changes else None,
            "returns": len(changes) > 1 or again}


def breaking_point(world: MarketWorld, thesis: Thesis, axis: Axis, *, steps: int = 60,
                   tol: float = 1e-4) -> dict[str, Any]:
    """Search both directions for the first decision change.

    ``returns`` marks a direction in which the decision changes more than once: the first change is
    then not the whole story. A flip that both starts and ends between two grid points is missed,
    so the grid step is reported.
    """
    base = thesis(world).decision
    out: dict[str, Any] = {"axis": axis.key, "base_decision": base, "down": None, "up": None,
                           "nearest": None, "nearest_in_typical_moves": None, "typical_move": None}
    if base == "ABSTAIN":
        return out | {"status": "NOTHING_DECIDED"}
    probe = prober(world, thesis)
    out["down"] = _search(probe, axis, axis.low, steps, tol)
    out["up"] = _search(probe, axis, axis.high, steps, tol)
    hits = [d["breaks_at"] for d in (out["down"], out["up"]) if d["breaks_at"] is not None]
    if not hits:
        return out | {"status": "HOLDS_IN_RANGE"}
    nearest, scale = min(hits, key=abs), typical_move(world, axis)
    return out | {"status": "BREAKS", "nearest": nearest, "typical_move": scale,
                  "nearest_in_typical_moves": abs(nearest) / scale if scale else None}


def breaking_map(world: MarketWorld, thesis: Thesis, ax: Axis, ay: Axis, *, n: int = 25) -> dict[str, Any]:
    """The decision on an n by n grid of two simultaneous shocks; rows are ``ay``, columns ``ax``."""
    if ax.key == ay.key:
        raise MarketWorldError("a map needs two different axes")
    if n < 3 or n % 2 == 0:
        raise MarketWorldError("the grid size must be odd, so that it contains the unshocked world")

    def ticks(a: Axis) -> list[float]:
        half = n // 2
        return [float(v) for v in [*np.linspace(a.low, 0, half + 1), *np.linspace(0, a.high, half + 1)[1:]]]

    xs, ys = ticks(ax), ticks(ay)
    probe = prober(world, thesis)
    grid = [[probe((ax, x), (ay, y)) for x in xs] for y in ys]
    base = grid[n // 2][n // 2]
    broken = [(i, j) for j, row in enumerate(grid) for i, d in enumerate(row) if d != base]
    joint = None
    if broken:
        # Distance as a share of each axis's declared range: a stated convention, not a likelihood.
        def far(ij: tuple[int, int]) -> float:
            x, y = xs[ij[0]], ys[ij[1]]
            return float(np.hypot(x / (ax.high if x > 0 else ax.low), y / (ay.high if y > 0 else ay.low)))

        i, j = min(broken, key=lambda ij: (far(ij), ij))
        joint = {"x": xs[i], "y": ys[j], "to": grid[j][i], "share_of_range": far((i, j))}
    nothing = base == "ABSTAIN"  # no decision to hold or to break
    return {"x": ax.key, "y": ay.key, "xs": xs, "ys": ys, "grid": grid, "base_decision": base,
            "share_holding": None if nothing else 1 - len(broken) / (n * n), "nearest_joint": None if nothing else joint}
