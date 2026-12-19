import json
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from fastapi.exceptions import RequestValidationError

from backend.validation import validation_error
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


def test_all_scope_changes_the_same_values_as_the_sealed_fork():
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


def test_a_repeated_or_reordered_shock_stays_in_the_diff():
    """The separation is read from the lineage, so equal shocks on both sides never cancel out."""
    tree = WorldTree()
    root = tree.add_root(world())
    one = tree.fork(root, "once", scenarios=["nvda_down_20"])
    two = tree.fork(one, "twice", scenarios=["nvda_down_20"])
    d = diff_worlds(tree.worlds[one], tree.worlds[two], tree)
    assert [i["value"] for i in d["interventions_only_in_b"]] == [0.8] and d["relation"] == "child"
    d = diff_worlds(tree.worlds[root], tree.worlds[two], tree)
    assert [i["value"] for i in d["interventions_only_in_b"]] == [0.8, 0.8]
    both = tree.fork(root, "double", scenarios=["nvda_down_20", "nvda_down_20"])
    assert len(diff_worlds(tree.worlds[root], tree.worlds[both], tree)["interventions_only_in_b"]) == 2
    add, half = ScopedShock("prices", "NVDA", "add", 10.0), ScopedShock("prices", "NVDA", "multiply", 0.5)
    x, y = tree.fork(root, "x", shocks=[add, half]), tree.fork(root, "y", shocks=[half, add])
    d = diff_worlds(tree.worlds[x], tree.worlds[y], tree)
    assert d["relation"] == "related"
    assert [i["operation"] for i in d["interventions_only_in_a"]] == ["add", "multiply"]
    assert [i["operation"] for i in d["interventions_only_in_b"]] == ["multiply", "add"]
    # Two branches from one fork: the shared edge is not listed, each side's own edge is.
    b1, b2 = tree.fork(one, "b1", scenarios=["fed_cut_50bp"]), tree.fork(one, "b2", shocks=[add])
    d = diff_worlds(tree.worlds[b1], tree.worlds[b2], tree)
    assert [i["dataset"] for i in d["interventions_only_in_a"]] == ["rates"]
    assert [i["operation"] for i in d["interventions_only_in_b"]] == ["add"]


def with_prices(**columns) -> MarketWorld:
    base = world().data("prices")
    return MarketWorld(as_of=AS_OF, name="other").with_dataset("prices", base.assign(**columns))


def test_missing_values_and_one_sided_columns_are_differences():
    base = with_prices()
    gone = with_prices(NVDA=[100.0, 101, 102, 103, np.nan])
    for a, b in ((base, gone), (gone, base)):
        col = diff_worlds(a, b)["datasets"][0]["columns"]["NVDA"]
        assert (col["changed_rows"], col["missing_flips"], col["first_changed_row"]) == (1, 1, 4)
        assert col["max_abs_delta"] is None  # no value on one side: no delta, never 0
    moved = with_prices(NVDA=[100.0, 101, 105, 103, np.nan])
    col = diff_worlds(base, moved)["datasets"][0]["columns"]["NVDA"]
    assert (col["changed_rows"], col["missing_flips"], col["max_abs_delta"]) == (2, 1, 3.0)
    assert diff_worlds(gone, with_prices(NVDA=[100.0, 101, 102, 103, np.nan]))["datasets"][0]["status"] == "identical"
    extra = with_prices(TSM=1.0, venue="x")
    for a, b, side in ((extra, base, "only_in_a"), (base, extra, "only_in_b")):
        ds = diff_worlds(a, b)["datasets"][0]
        assert ds["status"] == "changed"
        assert ds["columns"] == {"TSM": {"status": side}, "venue": {"status": side}}
    text = diff_worlds(with_prices(venue=["x"] * 5), with_prices(venue=["x", "y", "x", "x", "x"]))
    assert text["datasets"][0]["columns"]["venue"]["changed_rows"] == 1


def test_values_are_compared_as_stored():
    """Text that parses to the same number is still different text; large integers keep every digit."""
    def changed(a, b):
        c = diff_worlds(with_prices(v=a), with_prices(v=b))["datasets"][0]["columns"].get("v")
        return (c["changed_rows"], c["max_abs_delta"]) if c else None

    assert changed(["0000320193"] * 5, ["320193"] * 5) == (5, None)
    assert changed(["1E5"] + ["x"] * 4, ["100000"] + ["x"] * 4) == (1, None)
    assert changed([2**53] * 5, [2**53 + 1] + [2**53] * 4) == (1, 1.0)
    assert changed([1, 2, 3, 4, 5], [1.0, 2.0, 3.0, 4.0, 5.0]) is None
    day = pd.date_range("2025-01-01", periods=5, tz="UTC")
    assert changed(day.as_unit("ns"), day.as_unit("us")) is None
    assert changed(day, day + pd.Timedelta(days=1)) == (5, None)  # an instant has no numeric delta
    # A sealed world refuses to hash infinity, so it is checked on the column itself.
    from src.world_forks.forks import _column_diff

    assert _column_diff(pd.Series([1.0, 2.0]), pd.Series([np.inf, 2.0]))["max_abs_delta"] is None
    assert _column_diff(pd.Series([1.0, 2.0]), pd.Series([np.inf, 5.0]))["max_abs_delta"] == 3.0
    for numbers in (lambda v: pd.Series(v, dtype=object), lambda v: pd.Series([Decimal(str(x)) for x in v])):
        assert _column_diff(numbers([100.0, 101.0]), numbers([100.0, 80.0]))["max_abs_delta"] == 21.0
    small = [pd.Series([np.uint8(n)], dtype=object) for n in (5, 3)]
    assert _column_diff(*small)["max_abs_delta"] == 2.0
    assert _column_diff(pd.Series([True, False]), pd.Series([True, True]))["max_abs_delta"] is None
    cells = _column_diff(pd.Series([np.array([1, 2]), 5]), pd.Series([np.array([1, 3]), 5]))
    assert (cells["changed_rows"], cells["max_abs_delta"]) == (1, None)


def test_nodes_are_listed_depth_first():
    tree = WorldTree()
    root = tree.add_root(world())
    one = tree.fork(root, "a", scenarios=["nvda_down_20"])
    tree.fork(root, "z", scenarios=["fed_cut_50bp"])
    tree.fork(one, "child of a", scenarios=["fed_cut_50bp"])
    assert [n["name"] for n in tree.nodes()] == ["base", "a", "child of a", "z"]


def test_a_shock_that_changes_nothing_is_refused():
    w = with_prices(NVDA=[100.0, 101, 102, 103, np.nan])
    with pytest.raises(MarketWorldError, match="missing"):
        fork_world(w, "n", [ScopedShock("prices", "NVDA", "multiply", 0.8)])
    filled = fork_world(w, "r", [ScopedShock("prices", "NVDA", "replace", 90.0)])
    assert filled.data("prices")["NVDA"].iloc[-1] == 90.0


def test_an_abstaining_root_neither_survives_nor_fails():
    tree = WorldTree()
    tree.fork(tree.add_root(world()), "n", scenarios=["nvda_down_20"])
    assert survival(tree, lambda w: ThesisResult("ABSTAIN", {}, "no data"))["survives"] is None


def test_lineages_that_leave_the_tree():
    shock = [ScopedShock("prices", "NVDA", "multiply", 0.8)]
    root = world()
    a, b = fork_world(root, "a", shock), fork_world(root, "b", shock)
    grandchild = fork_world(a, "g", shock)
    loose = WorldTree(worlds={w.world_id: w for w in (a, b, grandchild)})  # their parent is not in the tree
    assert diff_worlds(a, b, loose)["relation"] == "related"
    assert diff_worlds(grandchild, b, loose)["relation"] == "unknown"
    tree = WorldTree()
    rid = tree.add_root(world())
    one = tree.fork(rid, "one", shocks=shock)
    two = tree.fork(one, "two", shocks=shock)
    outside = fork_world(tree.worlds[one], "outside", shock)  # forked from the tree, never added to it
    d = diff_worlds(tree.worlds[two], outside, tree)
    assert (len(d["interventions_only_in_a"]), len(d["interventions_only_in_b"])) == (1, 1)


def test_relations_do_not_guess():
    tree = WorldTree()
    root = tree.add_root(world())
    two = tree.fork(tree.fork(root, "one", scenarios=["nvda_down_20"]), "two", scenarios=["fed_cut_50bp"])
    a, b = tree.worlds[root], tree.worlds[two]
    assert diff_worlds(a, a, tree)["relation"] == "self"
    assert diff_worlds(b, a, tree)["relation"] == "ancestor"
    assert diff_worlds(a, b)["relation"] == "unknown"  # no tree, so the ancestry is not known


def test_a_fork_shares_no_frame_with_its_parent():
    parent = world()
    child = fork_world(parent, "n", [ScopedShock("prices", "NVDA", "multiply", 0.8)])
    before = parent.world_id
    child._bindings["rates"].frame.loc[0, "fed_funds"] = 99.0  # noqa: SLF001
    assert parent.data("rates")["fed_funds"].tolist() == [4.33] and parent.world_id == before


def test_last_scope_shocks_every_row_at_the_latest_timestamp():
    stamp = ["2025-01-06T21:00:00Z"] * 2 + ["2025-01-07T21:00:00Z"] * 2
    long = pd.DataFrame({"observed_at": stamp, "available_from": stamp, "ticker": list("ABAB"), "px": [10, 20, 11, 21]})
    w = MarketWorld(as_of=AS_OF, name="long").with_dataset("px", long)
    child = fork_world(w, "half", [ScopedShock("px", "px", "multiply", 0.5)])
    assert child.data("px")["px"].tolist() == [10, 20, 5.5, 10.5]
    with pytest.raises(MarketWorldError, match="numeric"):
        fork_world(w, "bad", [ScopedShock("px", "ticker", "multiply", 0.5)])


def test_theses_abstain_on_missing_inputs():
    from src.world_forks.demo import base_world, easing_regime, semis_momentum

    base = base_world()
    prices, rates, oil = (base.data(k) for k in ("prices", "rates", "commodities"))
    prices.loc[len(prices) - 1, "NVDA"] = np.nan

    def build(p, r, o):
        return (MarketWorld(as_of=base.as_of.isoformat, name="x").with_dataset("prices", p)
                .with_dataset("rates", r).with_dataset("commodities", o))

    assert semis_momentum(build(prices, rates, oil)).decision == "ABSTAIN"
    assert easing_regime(build(prices, rates.assign(fed_funds=np.nan), oil)).decision == "ABSTAIN"
    late = rates.assign(observed_at="2026-01-01T00:00:00Z", available_from="2026-01-01T00:00:00Z")
    assert easing_regime(build(prices, late, oil)).decision == "ABSTAIN"
    assert easing_regime(build(prices, rates, oil.assign(wti=np.nan))).metrics == {}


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
    assert s["flipped"] == [crash] and s["n_flipped"] == 1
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

    app = FastAPI(exception_handlers={RequestValidationError: validation_error})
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


def test_api_lists_a_repeated_shock_and_declares_every_scenario():
    from typing import get_args

    from backend.routes.world_forks import ScenarioKey

    assert set(get_args(ScenarioKey)) == set(SCENARIOS)
    c = client()
    demo = c.get("/world-forks/demo").json()
    r = c.post("/world-forks/demo/fork", json={"parent_world_id": demo["nested_example"],
                                               "scenarios": ["nvda_down_20"]}).json()
    assert len(r["diff"]["interventions_only_in_b"]) == 1 and r["node"]["depth"] == 3
    r = c.post("/world-forks/demo/fork", json={"parent_world_id": demo["root"],
                                               "scenarios": ["nvda_down_20", "nvda_down_20"]}).json()
    assert r["diff"]["interventions_only_in_b"] == r["node"]["interventions"] and len(r["node"]["interventions"]) == 2


@pytest.mark.parametrize("content", [None, "{not json", "{}", "[]", "null"])
def test_a_bad_demo_artifact_is_503_not_a_crash(monkeypatch, tmp_path, content):
    from backend.routes import world_forks

    root = world_forks._demo()["root"]
    path = tmp_path / "demo.json"
    if content is not None:
        path.write_text(content, encoding="utf-8")
    monkeypatch.setattr(world_forks, "DEMO", path)
    world_forks._demo.cache_clear()
    world_forks._tree.cache_clear()
    try:
        r = client().post("/world-forks/demo/fork", json={"parent_world_id": root, "scenarios": ["nvda_down_20"]})
        assert r.status_code == 503 and str(tmp_path) not in r.text
        assert client().get("/world-forks/demo").status_code == 503
    finally:
        world_forks._demo.cache_clear()
        world_forks._tree.cache_clear()


@pytest.mark.parametrize("payload, status", [
    ({"parent_world_id": "0" * 64, "scenarios": ["nvda_down_20"]}, 404),
    ({"parent_world_id": "0" * 64, "scenarios": ["make_it_up"]}, 422),
    ({"parent_world_id": "xyz", "scenarios": ["nvda_down_20"]}, 422),
    ({"parent_world_id": "0" * 64, "scenarios": []}, 422),
    ({"parent_world_id": "0" * 64, "scenarios": ["nvda_down_20"], "name": "a\u0000"}, 422),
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


@pytest.mark.parametrize("body", [r'{"name":"a\ud800"}', r'{"\ud800":1}', '{"name":NaN}', r'{"scenarios":["\ud800"]}'])
def test_unencodable_input_is_refused_and_never_echoed(body):
    from backend.main import app

    assert app.exception_handlers[RequestValidationError] is validation_error
    r = client().post("/world-forks/demo/fork", content=body, headers={"content-type": "application/json"})
    assert r.status_code == 422 and all(set(e) == {"type", "loc", "msg"} for e in r.json()["detail"])
