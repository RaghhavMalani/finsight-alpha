import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src.world.market_world import MarketWorld, MarketWorldError
from src.world_forks import ThesisResult
from src.world_forks.breaking import Axis, breaking_map, breaking_point

ROOT = Path(__file__).resolve().parents[2]
ARTIFACT = ROOT / "eval/world_forks/breaking-points.json"


def world(values=None):
    values = values if values is not None else list(100 + np.sin(np.arange(40)))
    stamp = [d.strftime("%Y-%m-%dT00:00:00Z") for d in pd.date_range("2025-01-01", periods=len(values))]
    frame = pd.DataFrame({"observed_at": stamp, "available_from": stamp, "x": values, "y": [0.0] * len(values)})
    return MarketWorld(as_of="2025-12-31T00:00:00Z").with_dataset("d", frame)


def last(w, c):
    return float(w.data("d")[c].iloc[-1])


def thesis(rule):
    return lambda w: ThesisResult("ACCEPT" if rule(last(w, "x"), last(w, "y")) else "REJECT", {}, "")


X = Axis("x", "X", "d", "x", "multiply", -0.5, 0.5)
Y = Axis("y", "Y", "d", "y", "add", -1.0, 1.0)


def test_the_break_is_found_to_the_tolerance():
    w = world()
    cut = last(w, "x") * 0.8234  # the thesis fails once x loses 17.66%
    r = breaking_point(w, thesis(lambda x, y: x > cut), X, steps=20, tol=1e-5)
    assert r["status"] == "BREAKS" and r["up"]["breaks_at"] is None
    assert r["nearest"] == pytest.approx(-0.1766, abs=1e-5)
    # The reported shock is on the far side of the change and holds_to on the near side.
    change = r["down"]["changes"][0]
    assert change["x"] < -0.1766 < change["holds_to"] and (change["from"], change["to"]) == ("ACCEPT", "REJECT")


def test_the_break_is_scaled_by_the_columns_own_moves():
    w = world()
    x = w.data("d")["x"].to_numpy()
    r = breaking_point(w, thesis(lambda v, y: v > last(w, "x") * 0.9), X)
    sd = np.std(np.diff(x) / x[:-1], ddof=1)
    assert r["nearest_in_typical_moves"] == pytest.approx(abs(r["nearest"]) / sd)
    short = world([100.0, 101.0, 102.0])
    r = breaking_point(short, thesis(lambda v, y: v > 90), X)
    assert r["status"] == "BREAKS" and r["typical_move"] is None and r["nearest_in_typical_moves"] is None


def test_holding_and_abstaining_are_different_answers():
    w = world()
    assert breaking_point(w, thesis(lambda x, y: True), X)["status"] == "HOLDS_IN_RANGE"
    r = breaking_point(w, lambda w: ThesisResult("ABSTAIN", {}, ""), X)
    assert r["status"] == "NOTHING_DECIDED" and r["nearest"] is None and r["down"] is None


def test_a_decision_that_changes_back_is_reported():
    w = world()
    r = breaking_point(w, thesis(lambda x, y: not 0.25 < y < 0.55), Y, steps=20)
    assert r["up"]["returns"] and [c["to"] for c in r["up"]["changes"]] == ["REJECT", "ACCEPT"]
    assert r["nearest"] == pytest.approx(0.25, abs=1e-3)


def test_two_shocks_can_break_what_neither_breaks_alone():
    w = world()
    start = last(w, "x")
    both = thesis(lambda x, y: not (x < start * 0.85 and y > 0.35))
    assert all(breaking_point(w, both, a)["status"] == "HOLDS_IN_RANGE" for a in (X, Y))
    m = breaking_map(w, both, X, Y, n=11)
    assert m["grid"][5][5] == "ACCEPT" and m["xs"][5] == m["ys"][5] == 0.0
    joint = m["nearest_joint"]
    assert (joint["x"], joint["y"], joint["to"]) == (pytest.approx(-0.2), pytest.approx(0.4), "REJECT")
    broken = sum(d != "ACCEPT" for row in m["grid"] for d in row)
    assert m["share_holding"] == pytest.approx(1 - broken / 121)


def test_bad_axes_and_grids_are_refused():
    for low, high, op in ((0.1, 0.3, "add"), (-1.0, 0.3, "multiply"), (-0.1, 0.1, "replace")):
        with pytest.raises(MarketWorldError):
            Axis("a", "A", "d", "x", op, low, high)
    with pytest.raises(MarketWorldError, match="odd"):
        breaking_map(world(), thesis(lambda x, y: True), X, Y, n=10)
    with pytest.raises(MarketWorldError, match="different"):
        breaking_map(world(), thesis(lambda x, y: True), X, X)


def test_the_artifact_matches_the_code():
    """The full rebuild takes a minute, so one break and the map's corners are recomputed here."""
    from scripts.build_world_fork_breaking import AXES, rounded
    from src.world_forks.breaking import prober
    from src.world_forks.demo import THESES, base_world

    body = json.loads(ARTIFACT.read_text(encoding="utf-8"))
    w, axes = base_world(), {a.key: a for a in AXES}
    assert body["label"] == "SYNTHETIC" and body["root"] == w.world_id
    g = body["generator"]
    again = breaking_point(w, THESES["semis_momentum"], axes["nvda"], steps=g["steps_per_direction"], tol=g["tolerance"])
    assert rounded(again) == body["theses"]["semis_momentum"]["points"][0]
    for name, t in body["theses"].items():
        m, probe = t["map"], prober(w, THESES[name])
        for j in (0, 10, 20):
            for i in (0, 10, 20):
                assert probe((axes[m["x"]], m["xs"][i]), (axes[m["y"]], m["ys"][j])) == m["grid"][j][i]
    easing = body["theses"]["easing_regime"]
    assert all(p["status"] == "HOLDS_IN_RANGE" for p in easing["points"]) and easing["map"]["nearest_joint"]


def test_the_pinned_copies_match():
    r = subprocess.run([sys.executable, "scripts/export_world_fork_view.py", "--check"], cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
