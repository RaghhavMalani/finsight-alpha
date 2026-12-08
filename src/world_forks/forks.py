"""Counterfactual MarketWorld forks with declared scenario shocks, a fork tree, diffs and thesis survival.

Built on the sealed ``src.world.market_world``. The sealed ``fork`` applies a shock to every
visible row, which leaves returns unchanged for a price shock. A ``ScopedShock`` adds scope
``last``: a jump at the latest visible observation only, the way "NVDA -20%" is meant. Rows the
world cannot see as-of are never touched, the parent is never mutated, and the child is
content-addressed with its parent's id, exactly as the sealed fork does.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Mapping

import numpy as np
import pandas as pd

from src.world.market_world import ColumnShock, MarketWorld, MarketWorldError, _DatasetBinding


@dataclass(frozen=True)
class ScopedShock(ColumnShock):
    """A ColumnShock with a scope: ``all`` visible rows, or only the ``last`` visible row."""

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


def fork_world(parent: MarketWorld, name: str, shocks: Iterable[ColumnShock]) -> MarketWorld:
    """Fork ``parent``: apply each shock to the visible rows in its scope; nothing else changes."""
    shocks = tuple(shocks)
    if not shocks:
        raise MarketWorldError("a counterfactual fork requires at least one intervention")
    bindings: dict[str, _DatasetBinding] = dict(parent._bindings)  # noqa: SLF001 - same-package successor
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
            target = observed.idxmax()
            mask = pd.Series(False, index=frame.index)
            mask.loc[target] = True
        values = pd.to_numeric(frame.loc[mask, shock.column], errors="raise")
        frame.loc[mask, shock.column] = (values + shock.value if shock.operation == "add"
                                         else values * shock.value if shock.operation == "multiply"
                                         else shock.value)
        bindings[shock.dataset] = _DatasetBinding.build(
            name=binding.name, frame=frame, observed_at=binding.observed_at,
            available_from=binding.available_from, snapshot_id=None)
    return MarketWorld(as_of=parent.as_of, seed=parent.seed, information_policy=parent.information_policy,
                       name=name, _bindings=bindings, parent_world_id=parent.world_id, interventions=shocks)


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
        child = fork_world(self.worlds[parent_id], name, declared)
        self.worlds.setdefault(child.world_id, child)
        return child.world_id

    def lineage(self, world_id: str) -> list[str]:
        out = [world_id]
        while (parent := self.worlds[out[-1]].parent_world_id) is not None and parent in self.worlds:
            out.append(parent)
        return out

    def nodes(self) -> list[dict[str, Any]]:
        rows = []
        for wid, w in self.worlds.items():
            rows.append({"world_id": wid, "name": w.name, "parent_world_id": w.parent_world_id,
                         "depth": len(self.lineage(wid)) - 1, "as_of": w.as_of.isoformat,
                         "interventions": [i.to_dict() for i in w.interventions],
                         "datasets": {d["name"]: d["visible_hash"] for d in w.manifest()["datasets"]}})
        return sorted(rows, key=lambda r: (r["depth"], r["name"], r["world_id"]))


def _relation(tree: WorldTree | None, a: MarketWorld, b: MarketWorld) -> str:
    if b.parent_world_id == a.world_id:
        return "child"
    if a.parent_world_id == b.world_id:
        return "parent"
    if tree is not None and a.world_id in tree.worlds and b.world_id in tree.worlds:
        la, lb = tree.lineage(a.world_id), tree.lineage(b.world_id)
        if a.world_id in lb:
            return "descendant"
        if b.world_id in la:
            return "ancestor"
        if set(la) & set(lb):
            return "related"
    return "unrelated"


def _key(shock: ColumnShock) -> str:
    return repr(sorted(shock.to_dict().items()))


def cumulative_interventions(world: MarketWorld, tree: WorldTree | None = None) -> list[ColumnShock]:
    """Every shock on the path from the root to ``world`` (only its own without a tree)."""
    if tree is None or world.world_id not in tree.worlds:
        return list(world.interventions)
    return [s for wid in reversed(tree.lineage(world.world_id)) for s in tree.worlds[wid].interventions]


def diff_worlds(a: MarketWorld, b: MarketWorld, tree: WorldTree | None = None) -> dict[str, Any]:
    """What differs between two worlds' visible information, column by column.

    With a tree, interventions are compared cumulatively along each lineage, so a fork-of-fork
    shows every assumption that separates it from the other world, not just its last edge.
    """
    ia = {_key(i): i.to_dict() for i in cumulative_interventions(a, tree)}
    ib = {_key(i): i.to_dict() for i in cumulative_interventions(b, tree)}
    datasets = []
    for name in sorted(set(a.datasets) | set(b.datasets)):
        if name not in a.datasets or name not in b.datasets:
            datasets.append({"name": name, "status": "only_in_" + ("a" if name in a.datasets else "b")})
            continue
        fa, fb = a.data(name), b.data(name)
        row = {"name": name, "visible_rows": [len(fa), len(fb)], "columns": {}}
        if len(fa) != len(fb):
            row["status"] = "row_count_differs"
            datasets.append(row)
            continue
        for col in fa.columns:
            va = pd.to_numeric(fa[col], errors="coerce")
            vb = pd.to_numeric(fb[col], errors="coerce")
            if va.isna().all() and vb.isna().all():
                if not fa[col].equals(fb[col]):
                    row["columns"][col] = {"changed_rows": int((fa[col] != fb[col]).sum())}
                continue
            d = (vb - va).to_numpy(dtype=float)
            changed = np.flatnonzero(~np.isclose(d, 0.0, atol=0.0, rtol=0.0) & ~np.isnan(d))
            if len(changed):
                row["columns"][col] = {"changed_rows": int(len(changed)),
                                       "max_abs_delta": float(np.nanmax(np.abs(d))),
                                       "first_changed_row": int(changed[0])}
        row["status"] = "changed" if row["columns"] else "identical"
        datasets.append(row)
    return {"a": a.world_id, "b": b.world_id, "relation": _relation(tree, a, b),
            "interventions_only_in_a": [ia[k] for k in sorted(set(ia) - set(ib))],
            "interventions_only_in_b": [ib[k] for k in sorted(set(ib) - set(ia))],
            "datasets": datasets}


@dataclass(frozen=True)
class ThesisResult:
    decision: str  # ACCEPT | REJECT | ABSTAIN
    metrics: Mapping[str, float]
    reason: str


Thesis = Callable[[MarketWorld], ThesisResult]


def survival(tree: WorldTree, thesis: Thesis) -> dict[str, Any]:
    """Evaluate one thesis in every world of the tree; it survives if no fork flips the root's decision."""
    if tree.root_id is None:
        raise MarketWorldError("empty tree")
    results = {wid: thesis(w) for wid, w in tree.worlds.items()}
    base = results[tree.root_id].decision
    flips = sorted(wid for wid, r in results.items() if r.decision != base)
    return {"root_decision": base, "survives": not flips, "flipped": flips,
            "worlds": {wid: {"decision": r.decision, "metrics": dict(r.metrics), "reason": r.reason}
                       for wid, r in results.items()}}
