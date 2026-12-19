"""Counterfactual MarketWorld forks with declared scenario shocks, a fork tree, diffs and thesis survival.

Built on the sealed ``src.world.market_world``. The sealed ``fork`` applies a shock to every
visible row, which leaves returns unchanged for a price shock. A ``ScopedShock`` adds scope
``last``: a jump at the latest visible observation only, the way "NVDA -20%" is meant (every row
that shares that latest timestamp, so a long-format frame is shocked whole). Rows the world cannot
see as-of are never touched, the parent is never mutated and shares no frame with the child, and
the child is content-addressed with its parent's id, exactly as the sealed fork does.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from numbers import Number
from typing import Any, Callable, Iterable, Mapping

import numpy as np
import pandas as pd

from src.world.market_world import ColumnShock, MarketWorld, MarketWorldError, _DatasetBinding


@dataclass(frozen=True)
class ScopedShock(ColumnShock):
    """A ColumnShock with a scope: ``all`` visible rows, or only those at the ``last`` visible timestamp."""

    scope: str = "last"

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.scope not in {"all", "last"}:
            raise MarketWorldError("shock scope must be all or last")

    def to_dict(self) -> dict[str, Any]:
        return super().to_dict() | {"scope": self.scope}


@dataclass(frozen=True)
class Scenario:
    """A declared what-if. It is an assumption the researcher states, never a forecast."""

    key: str
    label: str
    shocks: tuple[ScopedShock, ...]
    note: str = "declared scenario shock; an assumption, not a forecast"


SCENARIOS: dict[str, Scenario] = {
    s.key: s
    for s in (
        Scenario("fed_cut_50bp", "Fed funds -50 bp", (ScopedShock("rates", "fed_funds", "add", -0.5),)),
        Scenario("oil_up_30", "WTI +30%", (ScopedShock("commodities", "wti", "multiply", 1.3),)),
        Scenario("nvda_down_20", "NVDA -20%", (ScopedShock("prices", "NVDA", "multiply", 0.8),)),
        Scenario("semis_down_10", "NVDA, AMD and TSM -10%",
                 tuple(ScopedShock("prices", t, "multiply", 0.9) for t in ("NVDA", "AMD", "TSM"))),
    )
}


def fork_world(parent: MarketWorld, name: str, shocks: Iterable[ColumnShock], *,
               parent_id: str | None = None) -> MarketWorld:
    """Fork ``parent``: apply each shock to the visible rows in its scope; nothing else changes.

    ``parent_id`` is the parent's own world id when the caller already holds it: computing it hashes
    every dataset, which dominates the cost of a search over many forks.
    """
    shocks = tuple(shocks)
    if not shocks:
        raise MarketWorldError("a counterfactual fork requires at least one intervention")
    bindings = {key: _DatasetBinding.build(  # deep copies, as the sealed fork makes
        name=b.name, frame=b.frame, observed_at=b.observed_at, available_from=b.available_from,
        snapshot_id=b.snapshot_id) for key, b in parent._bindings.items()}  # noqa: SLF001
    for shock in shocks:
        binding = bindings.get(shock.dataset)
        if binding is None:
            raise MarketWorldError(f"shock targets unknown dataset {shock.dataset!r}")
        if shock.column not in binding.frame.columns:
            raise MarketWorldError(f"shock targets unknown column {shock.column!r} in {shock.dataset!r}")
        frame = binding.frame.copy(deep=True)
        mask = binding.visibility_mask(parent.as_of)
        if getattr(shock, "scope", "all") == "last":
            visible = frame.index[mask]
            if len(visible) == 0:
                raise MarketWorldError(f"no visible row in {shock.dataset!r} to shock")
            observed = pd.to_datetime(frame.loc[visible, binding.observed_at], utc=True)
            mask = pd.Series(False, index=frame.index)
            mask.loc[observed.index[observed == observed.max()]] = True
        if shock.operation != "replace" and mask.any() and frame.loc[mask, shock.column].isna().all():
            # Recording a shock that moves nothing would let a thesis "survive" it.
            raise MarketWorldError(f"shock on {shock.dataset}.{shock.column} has no value to change: it is missing")
        try:
            values = pd.to_numeric(frame.loc[mask, shock.column], errors="raise")
            shocked = (values + shock.value if shock.operation == "add"
                       else values * shock.value if shock.operation == "multiply" else shock.value)
            if pd.api.types.is_integer_dtype(frame[shock.column]):
                frame[shock.column] = frame[shock.column].astype(float)
            frame.loc[mask, shock.column] = shocked
        except (TypeError, ValueError) as exc:
            raise MarketWorldError(f"shock column {shock.dataset}.{shock.column} must be numeric") from exc
        bindings[shock.dataset] = _DatasetBinding.build(
            name=binding.name, frame=frame, observed_at=binding.observed_at,
            available_from=binding.available_from, snapshot_id=None)
    return MarketWorld(as_of=parent.as_of, seed=parent.seed, information_policy=parent.information_policy,
                       name=name, _bindings=bindings, parent_world_id=parent_id or parent.world_id, interventions=shocks)


@dataclass
class WorldTree:
    """Content-addressed fork tree. Node ids are world ids; edges are parent links."""

    worlds: dict[str, MarketWorld] = field(default_factory=dict)
    root_id: str | None = None

    def add_root(self, world: MarketWorld) -> str:
        if self.root_id is not None:
            raise MarketWorldError("the tree already has a root")
        self.root_id = world.world_id
        self.worlds[world.world_id] = world
        return world.world_id

    def fork(self, parent_id: str, name: str, *, scenarios: Iterable[str] = (),
             shocks: Iterable[ColumnShock] = ()) -> str:
        if parent_id not in self.worlds:
            raise MarketWorldError(f"unknown parent world {parent_id[:12]}")
        declared = [sh for key in scenarios for sh in SCENARIOS[key].shocks] + list(shocks)
        child = fork_world(self.worlds[parent_id], name, declared, parent_id=parent_id)
        self.worlds.setdefault(child.world_id, child)
        return child.world_id

    def lineage(self, world_id: str) -> list[str]:
        out = [world_id]
        while (parent := self.worlds[out[-1]].parent_world_id) is not None and parent in self.worlds:
            out.append(parent)
        return out

    def nodes(self) -> list[dict[str, Any]]:
        """Depth first: each world is followed by its own forks, so an indented list reads as the tree."""
        kids: dict[str | None, list[str]] = {}
        for wid, w in self.worlds.items():
            kids.setdefault(w.parent_world_id if w.parent_world_id in self.worlds else None, []).append(wid)
        out: list[dict[str, Any]] = []

        def walk(parent: str | None) -> None:
            for wid in sorted(kids.get(parent, []), key=lambda k: (self.worlds[k].name, k)):
                out.append(self.node(wid))
                walk(wid)

        walk(None)
        return out

    def node(self, world_id: str) -> dict[str, Any]:
        w = self.worlds[world_id]
        return {"world_id": world_id, "name": w.name, "parent_world_id": w.parent_world_id,
                "depth": len(self.lineage(world_id)) - 1, "as_of": w.as_of.isoformat,
                "interventions": [i.to_dict() for i in w.interventions],
                "datasets": {d["name"]: d["visible_hash"] for d in w.manifest()["datasets"]}}


def _relation(tree: WorldTree | None, a: MarketWorld, b: MarketWorld) -> str:
    """How ``b`` stands to ``a``. ``unknown`` when no tree covers both, so ancestry cannot be checked."""
    if a.world_id == b.world_id:
        return "self"
    if b.parent_world_id == a.world_id:
        return "child"
    if a.parent_world_id == b.world_id:
        return "parent"
    if tree is None or a.world_id not in tree.worlds or b.world_id not in tree.worlds:
        return "unknown"
    la, lb = tree.lineage(a.world_id), tree.lineage(b.world_id)
    if a.world_id in lb:
        return "descendant"
    if b.world_id in la:
        return "ancestor"
    if set(la) & set(lb) or (a.parent_world_id is not None and a.parent_world_id == b.parent_world_id):
        return "related"
    if any(tree.worlds[w[-1]].parent_world_id is not None for w in (la, lb)):
        return "unknown"  # a lineage leaves the tree, so a shared ancestor cannot be ruled out
    return "unrelated"


def _path(world: MarketWorld, tree: WorldTree | None) -> list[MarketWorld]:
    """Root to ``world``, as far as the tree knows it; ``world`` itself need not be in the tree."""
    out, parent = [world], world.parent_world_id
    while tree is not None and parent in tree.worlds:
        out.append(tree.worlds[parent])
        parent = out[-1].parent_world_id
    return out[::-1]


def separating_interventions(a: MarketWorld, b: MarketWorld, tree: WorldTree | None = None,
                             ) -> tuple[list[ColumnShock], list[ColumnShock]]:
    """The ordered shocks on each side below the worlds' last common ancestor.

    Read from the lineage, not by comparing shocks: a shock repeated down a branch, or the same
    shocks in another order, are real differences and stay listed. Without a common ancestor each
    side is its whole known path.
    """
    if a.world_id == b.world_id:
        return [], []
    if b.parent_world_id == a.world_id:
        return [], list(b.interventions)
    if a.parent_world_id == b.world_id:
        return list(a.interventions), []
    la, lb = _path(a, tree), _path(b, tree)
    k = 0
    while k < min(len(la), len(lb)) and la[k].world_id == lb[k].world_id:
        k += 1
    return [s for w in la[k:] for s in w.interventions], [s for w in lb[k:] for s in w.interventions]


def _differs(u: Any, v: Any) -> bool:
    try:
        return bool(u != v)
    except (TypeError, ValueError, ArithmeticError):  # array-valued cells, or instants that do not compare
        return repr(u) != repr(v)


def _delta(u: Any, v: Any) -> float | None:
    """|v - u| for two numbers, however the column stores them; None for text, flags and non-finite values."""
    if any(isinstance(z, (bool, np.bool_)) or not isinstance(z, (Number, np.number)) for z in (u, v)):
        return None
    u, v = (z.item() if isinstance(z, np.generic) else z for z in (u, v))  # fixed-width integers wrap around
    try:
        d = float(abs(v - u))
    except (TypeError, ValueError, ArithmeticError):  # e.g. Decimal against float
        try:
            d = abs(float(v) - float(u))
        except (TypeError, ValueError, ArithmeticError):
            return None
    return d if np.isfinite(d) else None


def _column_diff(x: pd.Series, y: pd.Series) -> dict[str, Any] | None:
    """Rows that differ, or None when the column is identical.

    Values are compared as they are stored, so the identifiers "0000320193" and "320193" differ.
    A value that goes missing, or appears, is a change; it is counted in ``missing_flips``.
    ``max_abs_delta`` covers the changed rows with a finite change, and is None (never 0) without one.
    """
    flips = (x.isna() != y.isna()).to_numpy()
    both = (x.notna() & y.notna()).to_numpy()
    xo, yo = x.astype(object).to_numpy(), y.astype(object).to_numpy()
    moved = np.array([bool(both[i]) and _differs(xo[i], yo[i]) for i in range(len(xo))], dtype=bool)
    changed = np.flatnonzero(moved | flips)
    if not len(changed):
        return None
    top = max((d for i in np.flatnonzero(moved) if (d := _delta(xo[i], yo[i])) is not None), default=None)
    return {"status": "changed", "changed_rows": int(len(changed)), "missing_flips": int(flips.sum()),
            "max_abs_delta": top, "first_changed_row": int(changed[0])}


def diff_worlds(a: MarketWorld, b: MarketWorld, tree: WorldTree | None = None) -> dict[str, Any]:
    """What differs between two worlds' visible information, column by column.

    With a tree, the interventions are those below the last common ancestor, so a fork-of-fork
    shows every assumption that separates it from the other world, not just its last edge.
    """
    only_a, only_b = separating_interventions(a, b, tree)
    datasets = []
    for name in sorted(set(a.datasets) | set(b.datasets)):
        if name not in a.datasets or name not in b.datasets:
            datasets.append({"name": name, "status": "only_in_" + ("a" if name in a.datasets else "b")})
            continue
        fa, fb = a.data(name), b.data(name)
        row: dict[str, Any] = {"name": name, "visible_rows": [len(fa), len(fb)], "columns": {}}
        for col in sorted(set(fa.columns) ^ set(fb.columns)):
            row["columns"][col] = {"status": "only_in_" + ("a" if col in fa.columns else "b")}
        if len(fa) != len(fb):
            row["status"] = "row_count_differs"  # rows do not line up, so values are not compared
            datasets.append(row)
            continue
        for col in (c for c in fa.columns if c in fb.columns):
            change = _column_diff(fa[col], fb[col])
            if change is not None:
                row["columns"][col] = change
        row["status"] = "changed" if row["columns"] else "identical"
        datasets.append(row)
    return {"a": a.world_id, "b": b.world_id, "relation": _relation(tree, a, b),
            "interventions_only_in_a": [i.to_dict() for i in only_a],
            "interventions_only_in_b": [i.to_dict() for i in only_b],
            "datasets": datasets}


@dataclass(frozen=True)
class ThesisResult:
    decision: str  # ACCEPT | REJECT | ABSTAIN
    metrics: Mapping[str, float]
    reason: str


Thesis = Callable[[MarketWorld], ThesisResult]


def survival(tree: WorldTree, thesis: Thesis) -> dict[str, Any]:
    """Evaluate one thesis in every world of the tree; it survives if no fork changes the root's
    decision. A fork where it must ABSTAIN counts as a change: the thesis no longer holds there.
    ``survives`` is None when the root itself abstains, since nothing was decided that could survive."""
    if tree.root_id is None:
        raise MarketWorldError("empty tree")
    results = {wid: thesis(w) for wid, w in tree.worlds.items()}
    base = results[tree.root_id].decision
    flips = sorted(wid for wid, r in results.items() if r.decision != base)
    return {"root_decision": base, "survives": None if base == "ABSTAIN" else not flips, "flipped": flips, "n_flipped": len(flips),
            "worlds": {wid: {"decision": r.decision, "metrics": dict(r.metrics), "reason": r.reason}
                       for wid, r in results.items()}}
