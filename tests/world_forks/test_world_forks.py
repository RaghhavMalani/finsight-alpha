import json
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

from src.world.market_world import ColumnShock, MarketWorld, MarketWorldError
from src.world_forks import SCENARIOS, ScopedShock, ThesisResult, WorldTree, diff_worlds, fork_world, survival

ROOT = Path(__file__).resolve().parents[2]
AS_OF = "2025-01-10T23:59:59Z"


def world() -> MarketWorld:
    stamp = [f"2025-01-{d:02d}T21:00:00Z" for d in range(6, 14)]  # 06..13; 11-13 are after AS_OF
    prices = pd.DataFrame({"observed_at": stamp, "available_from": stamp,
                           "NVDA": [100.0, 101, 102, 103, 104, 105, 106, 107],
                           "AMD": [50.0, 50, 51, 51, 52, 52, 53, 53]})
    rates = pd.DataFrame({"observed_at": ["2024-12-31T20:00:00Z"], "available_from": ["2024-12-31T20:00:00Z"],
                          "fed_funds": [4.33]})
    return MarketWorld(as_of=AS_OF, name="base").with_dataset("prices", prices).with_dataset("rates", rates)


def test_last_scope_is_a_jump_and_parent_is_untouched():
    parent = world()
    before = parent.manifest()
    child = fork_world(parent, "nvda -20", [ScopedShock("prices", "NVDA", "multiply", 0.8)])
    assert parent.manifest() == before
    assert parent.data("prices")["NVDA"].tolist() == [100, 101, 102, 103, 104]
    assert child.data("prices")["NVDA"].tolist() == [100, 101, 102, 103, pytest.approx(83.2)]
    assert child.parent_world_id == parent.world_id
    assert child.world_id != parent.world_id


def test_rows_after_as_of_are_never_shocked():
    child = fork_world(world(), "all", [ScopedShock("prices", "NVDA", "multiply", 0.5, scope="all")])
    raw = child._bindings["prices"].frame  # noqa: SLF001 - checking the invisible future rows
    assert raw["NVDA"].tolist()[:5] == [50, 50.5, 51, 51.5, 52]
    assert raw["NVDA"].tolist()[5:] == [105, 106, 107]


def test_all_scope_matches_the_sealed_fork_world_id():
    base = world()
    ours = fork_world(base, "x2", [ScopedShock("prices", "NVDA", "multiply", 2.0, scope="all")])
    sealed = base.fork("x2", [ColumnShock("prices", "NVDA", "multiply", 2.0)])
    assert ours.data("prices").equals(sealed.data("prices"))


def test_forks_are_content_addressed_and_deterministic():
    tree_a, tree_b = WorldTree(), WorldTree()
    ra, rb = tree_a.add_root(world()), tree_b.add_root(world())
    assert ra == rb
    assert tree_a.fork(ra, "n", scenarios=["fed_cut_50bp"]) == tree_b.fork(rb, "n", scenarios=["fed_cut_50bp"])
    assert tree_a.fork(ra, "n", scenarios=["fed_cut_50bp"]) != tree_a.fork(ra, "m", scenarios=["fed_cut_50bp"])


def test_lineage_and_cumulative_diff_for_fork_of_fork():
    tree = WorldTree()
    root = tree.add_root(world())
    one = tree.fork(root, "nvda", shocks=[ScopedShock("prices", "NVDA", "multiply", 0.8)])
    two = tree.fork(one, "nvda+cut", scenarios=["fed_cut_50bp"])
    assert tree.lineage(two) == [two, one, root]
    d = diff_worlds(tree.worlds[root], tree.worlds[two], tree)
    assert d["relation"] == "descendant"
    assert len(d["interventions_only_in_b"]) == 2 and not d["interventions_only_in_a"]
    changed = {x["name"]: x for x in d["datasets"]}
    assert changed["prices"]["columns"]["NVDA"]["changed_rows"] == 1
    assert changed["rates"]["columns"]["fed_funds"]["max_abs_delta"] == pytest.approx(0.5)
    assert "AMD" not in changed["prices"]["columns"]
    assert {n["depth"] for n in tree.nodes()} == {0, 1, 2}


def test_survival_flags_the_flipping_fork():
    def momentum(w: MarketWorld) -> ThesisResult:
        p = w.data("prices")["NVDA"]
        r = float(p.iloc[-1] / p.iloc[0] - 1)
        return ThesisResult("ACCEPT" if r > 0 else "REJECT", {"r": r}, "")

    tree = WorldTree()
    root = tree.add_root(world())
    cut = tree.fork(root, "cut", scenarios=["fed_cut_50bp"])
    crash = tree.fork(root, "crash", scenarios=["nvda_down_20"])
    s = survival(tree, momentum)
    assert s["root_decision"] == "ACCEPT"
    assert s["survives"] is False
    assert s["flipped"] == [crash]
    assert s["worlds"][cut]["decision"] == "ACCEPT"


@pytest.mark.parametrize("shock, match", [
    (ScopedShock("volumes", "NVDA", "multiply", 0.9), "unknown dataset"),
    (ScopedShock("prices", "TSLA", "multiply", 0.9), "unknown column"),
])
def test_unknown_targets_are_rejected(shock, match):
    with pytest.raises(MarketWorldError, match=match):
        fork_world(world(), "bad", [shock])


def test_bad_scope_and_empty_fork_are_rejected():
    with pytest.raises(MarketWorldError, match="scope"):
        ScopedShock("prices", "NVDA", "multiply", 0.9, scope="future")
    with pytest.raises(MarketWorldError, match="at least one"):
        fork_world(world(), "none", [])


def test_scenarios_are_declared_assumptions():
    for s in SCENARIOS.values():
        assert "not a forecast" in s.note
        assert all(isinstance(x, ScopedShock) for x in s.shocks)


def test_demo_artifact_is_synthetic_and_rebuilds():
    demo = json.loads((ROOT / "eval/world_forks/demo-tree.json").read_text(encoding="utf-8"))
    assert demo["label"] == "SYNTHETIC"
    ids = {n["world_id"] for n in demo["nodes"]}
    assert all(n["parent_world_id"] in ids for n in demo["nodes"] if n["parent_world_id"])
    assert demo["theses"]["semis_momentum"]["survives"] is False
    out = subprocess.run([sys.executable, "scripts/build_world_fork_demo.py", "--check"], cwd=ROOT,
                         capture_output=True, text=True)
    assert out.returncode == 0, out.stdout + out.stderr


def client():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from backend.routes import world_forks

    app = FastAPI()
    app.include_router(world_forks.router)
    return TestClient(app)


def test_api_serves_the_demo_and_forks_by_declared_scenario_only():
    c = client()
    demo = c.get("/world-forks/demo").json()
    assert demo["label"] == "SYNTHETIC"
    assert set(c.get("/world-forks/scenarios").json()["scenarios"]) == set(SCENARIOS)
    r = c.post("/world-forks/demo/fork", json={"parent_world_id": demo["root"], "scenarios": ["nvda_down_20"]})
    assert r.status_code == 200
    body = r.json()
    assert body["label"] == "SYNTHETIC"
    assert body["node"]["parent_world_id"] == demo["root"]
    # The same declared fork from the root rebuilds the frozen demo node exactly.
    frozen = {n["name"]: n["world_id"] for n in demo["nodes"]}
    named = c.post("/world-forks/demo/fork", json={"parent_world_id": demo["root"], "scenarios": ["nvda_down_20"],
                                                   "name": "NVDA -20%"}).json()
    assert named["node"]["world_id"] == frozen["NVDA -20%"]
    assert named["theses"]["semis_momentum"]["flipped"] is True


@pytest.mark.parametrize("payload, status", [
    ({"parent_world_id": "0" * 64, "scenarios": ["nvda_down_20"]}, 404),
    ({"parent_world_id": "0" * 64, "scenarios": ["make_it_up"]}, 422),
    ({"parent_world_id": "xyz", "scenarios": ["nvda_down_20"]}, 422),
    ({"parent_world_id": "0" * 64, "scenarios": []}, 422),
    ({"parent_world_id": "0" * 64, "scenarios": ["nvda_down_20"], "shocks": [{"dataset": "prices"}]}, 422),
])
def test_api_answers_bad_input_with_4xx(payload, status):
    assert client().post("/world-forks/demo/fork", json=payload).status_code == status


def test_api_keeps_no_state_between_forks():
    from backend.routes import world_forks

    c = client()
    root = c.get("/world-forks/demo").json()["root"]
    size = len(world_forks._tree().worlds)
    for _ in range(3):
        c.post("/world-forks/demo/fork", json={"parent_world_id": root, "scenarios": ["oil_up_30", "fed_cut_50bp"]})
    assert len(world_forks._tree().worlds) == size


def test_frontend_copy_matches_the_frozen_tree_and_its_pin():
    out = subprocess.run([sys.executable, "scripts/export_world_fork_view.py", "--check"], cwd=ROOT,
                         capture_output=True, text=True)
    assert out.returncode == 0, out.stdout + out.stderr
