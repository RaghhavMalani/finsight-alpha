"""U8 world forks: read the frozen SYNTHETIC demo tree and fork its worlds by declared scenarios.

Read and simulate only. Nothing is stored: each fork request rebuilds from the cached synthetic
tree, so server state does not grow. Only declared scenario keys are accepted (no free-form
shocks) and a fork's size is bounded. Demo and fork responses carry label SYNTHETIC; the scenario
list carries DECLARED_ASSUMPTIONS.
"""
from __future__ import annotations

import json
import logging
from functools import lru_cache
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.world_forks import SCENARIOS, WorldTree, diff_worlds
from src.world_forks.demo import THESES, base_world

router = APIRouter(prefix="/world-forks", tags=["world-forks"])
logger = logging.getLogger("finsight.world_forks")

DEMO = Path(__file__).resolve().parents[2] / "eval/world_forks/demo-tree.json"
ScenarioKey = Literal["fed_cut_50bp", "oil_up_30", "nvda_down_20", "semis_down_10"]  # == SCENARIOS (tested)


@lru_cache(maxsize=1)
def _demo() -> dict:
    body = json.loads(DEMO.read_text(encoding="utf-8"))
    if not isinstance(body, dict) or body.get("schema") != "world-fork-demo/1" or body.get("label") != "SYNTHETIC":
        raise ValueError("not a labelled world-fork demo tree")
    return body


@lru_cache(maxsize=1)
def _tree() -> WorldTree:
    """Rebuild the demo tree's worlds so any demo world can be a fork parent."""
    tree = WorldTree()
    root = tree.add_root(base_world())
    pending = [n for n in _demo()["nodes"] if n["parent_world_id"]]
    while pending:  # parents first, whatever order the artifact lists them in
        progressed = False
        for node in list(pending):
            if node["parent_world_id"] in tree.worlds:
                keys = [k for k, s in SCENARIOS.items()
                        if [x.to_dict() for x in s.shocks] == node["interventions"]]
                if len(keys) != 1:
                    raise RuntimeError(f"demo node {node['name']!r} is not one declared scenario")
                wid = tree.fork(node["parent_world_id"], node["name"], scenarios=keys)
                if wid != node["world_id"]:
                    raise RuntimeError(f"demo node {node['name']!r} does not rebuild to its world id")
                pending.remove(node)
                progressed = True
        if not progressed:
            raise RuntimeError("demo tree has an orphan node")
    if root != _demo()["root"]:
        raise RuntimeError("the synthetic base does not rebuild to the demo root")
    return tree


class ForkIn(BaseModel):
    model_config = ConfigDict(extra="forbid")  # free-form shocks are refused, not ignored

    parent_world_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    scenarios: list[ScenarioKey] = Field(min_length=1, max_length=4)
    name: str | None = Field(default=None, max_length=80)

    @field_validator("name")
    @classmethod
    def _printable(cls, value: str | None) -> str | None:
        if value is not None and not value.isprintable():  # control characters and lone surrogates
            raise ValueError("name must be printable text")
        return value


def _available(load):
    """A stale, absent or malformed artifact is unavailable (503), not a crash."""
    try:
        return load()
    except (RuntimeError, OSError, ValueError, KeyError, TypeError, AttributeError):
        logger.exception("world-fork demo tree unavailable")
        raise HTTPException(503, "the demo tree is unavailable: its artifact is absent or does not rebuild") from None


@router.get("/demo")
def demo() -> dict:
    return _available(_demo)


@router.get("/scenarios")
def scenarios() -> dict:
    return {"label": "DECLARED_ASSUMPTIONS",
            "scenarios": {k: {"label": s.label, "note": s.note, "shocks": [x.to_dict() for x in s.shocks]}
                          for k, s in SCENARIOS.items()}}


@router.post("/demo/fork")
def fork(body: ForkIn) -> dict:
    base = _available(_tree)
    if body.parent_world_id not in base.worlds:
        raise HTTPException(404, "parent world is not in the demo tree")
    tree = WorldTree(worlds=dict(base.worlds), root_id=base.root_id)  # request-local copy, never stored
    name = body.name or " + ".join(SCENARIOS[k].label for k in body.scenarios)
    try:
        child = tree.fork(body.parent_world_id, name, scenarios=body.scenarios)
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    parent = tree.worlds[body.parent_world_id]
    world = tree.worlds[child]
    theses = {}
    for key, thesis in THESES.items():
        before, after = thesis(parent), thesis(world)
        theses[key] = {"parent": {"decision": before.decision, "metrics": dict(before.metrics)},
                       "child": {"decision": after.decision, "metrics": dict(after.metrics)},
                       "flipped": before.decision != after.decision}
    return {"label": "SYNTHETIC", "node": tree.node(child), "diff": diff_worlds(parent, world, tree), "theses": theses}
