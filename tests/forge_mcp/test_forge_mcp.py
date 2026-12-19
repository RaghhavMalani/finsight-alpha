import asyncio
import json
import sys
from pathlib import Path

import numpy as np
import pytest

from src.forge_mcp.tools import ForgeError, ForgeSession

ROOT = Path(__file__).resolve().parents[2]
TOOLS = {"freeze_world", "fork_world", "run_experiment", "verify_finding", "replay_run", "fit_hawkes",
         "tournament", "propagate_event", "provenance", "lint_claim"}


@pytest.fixture
def forge():
    return ForgeSession()


def ok(value):
    json.dumps(value, allow_nan=False)
    return value


def test_freeze_fork_and_experiment(forge):
    w = ok(forge.freeze_world())
    assert w["label"] == "SYNTHETIC" and w["hidden_rows"]["prices"] > 0
    child = ok(forge.fork_world(w["world_id"], "NVDA falls", scenarios=["nvda_down_20"]))
    grand = ok(forge.fork_world(child["world_id"], "and a cut", shocks=[
        {"dataset": "rates", "column": "fed_funds", "operation": "add", "value": -0.5}]))
    assert grand["lineage"] == [grand["world_id"], child["world_id"], w["world_id"]]
    e = ok(forge.run_experiment(grand["world_id"], thesis="semis_momentum"))
    assert e["n_worlds"] == 3 and e["survives"] is False and child["world_id"] in e["flipped"]
    rate = [{"dataset": "rates", "column": "fed_funds", "op": "<", "value": 3.5}]
    assert forge.run_experiment(w["world_id"], rules=rate)["flipped"] == [grand["world_id"]]
    p = ok(forge.provenance(grand["world_id"]))
    assert p["matches"] and p["label"] == "SYNTHETIC"


def test_a_callers_world_hides_what_was_not_available(forge):
    rows = [{"observed_at": f"2025-01-0{d}T00:00:00Z", "available_from": f"2025-01-0{a}T00:00:00Z", "x": float(d)}
            for d, a in ((1, 1), (2, 2), (3, 8))]  # the third value was published after as_of
    w = ok(forge.freeze_world("2025-01-05T00:00:00Z", {"d": rows}))
    assert w["label"] == "CALLER_SUPPLIED" and w["hidden_rows"] == {"d": 1}
    last = forge.run_experiment(w["world_id"], rules=[{"dataset": "d", "column": "x", "op": ">", "value": 0}])
    assert last["this_world"]["metrics"] == {"1: last of d.x": 2.0}
    short = forge.run_experiment(w["world_id"], rules=[
        {"dataset": "d", "column": "x", "stat": "mean", "window": 3, "op": ">", "value": 0}])
    assert short["this_world"]["decision"] == "ABSTAIN" and short["survives"] is None
    with pytest.raises(ForgeError, match="available_from"):
        forge.freeze_world("2025-01-05T00:00:00Z", {"d": [{"observed_at": "2025-01-01T00:00:00Z", "x": 1}]})


def test_rule_statistics(forge):
    rows = [{"observed_at": f"2025-01-0{d}T00:00:00Z", "available_from": f"2025-01-0{d}T00:00:00Z", "x": x}
            for d, x in ((1, 2.0), (2, 4.0), (3, 9.0))]
    wid = forge.freeze_world("2025-01-05T00:00:00Z", {"d": rows})["world_id"]
    for stat, window, expected in (("mean", 3, 5.0), ("return", 2, 3.5), ("vs_mean", 3, 0.8)):
        m = forge.run_experiment(wid, rules=[
            {"dataset": "d", "column": "x", "stat": stat, "window": window, "op": ">", "value": 0}])["this_world"]["metrics"]
        assert list(m.values()) == [pytest.approx(expected)]


def failed(report):
    return {r["verifier"] for r in report["results"] if r["status"] == "fail"}


def test_every_finding_counts_as_a_trial(forge):
    """The same data passes alone and fails once enough other ideas were tried in the session."""
    x = np.random.default_rng(3).normal(0, 1, 400)
    x = (x - x.mean()) / x.std() + 0.14  # a p-value near 0.003
    alone = ok(ForgeSession().verify_finding("momentum pays", returns=x.tolist()))
    assert "multiple_testing" not in failed(alone) and alone["findings_counted"] == 1
    rng = np.random.default_rng(4)
    for i in range(20):
        forge.verify_finding(f"idea {i}", returns=rng.normal(0, 1, 400).tolist())
    late = ok(forge.verify_finding("momentum pays", returns=x.tolist()))  # first sent here as the 21st
    assert late["findings_counted"] == 21 and "multiple_testing" in failed(late)
    # Sending one finding twice does not count twice, and a new horizon does not reset the count.
    assert forge.verify_finding("Momentum  pays", returns=x.tolist())["findings_counted"] == 21
    assert forge.verify_finding("momentum pays", returns=x.tolist(), horizon=5)["findings_counted"] == 22


def test_an_earlier_verdict_stands_however_many_findings_follow(forge):
    rng = np.random.default_rng(6)
    x = rng.normal(0.3, 1, 400).tolist()
    first = forge.verify_finding("strong", returns=x)
    for i in range(15):
        forge.verify_finding(f"idea {i}", returns=rng.normal(0, 1, 60).tolist())
    again = forge.verify_finding("strong", returns=x)
    assert again["verdict"] == first["verdict"] and again["results"] == first["results"] and again["findings_counted"] == 16


def test_the_smallest_effect_is_fixed_before_the_first_grade(forge):
    x = np.random.default_rng(7).normal(0.1, 1, 400).tolist()
    forge.verify_finding("drift", returns=x, smallest_effect=0.2)
    with pytest.raises(ForgeError, match="cannot be changed"):
        forge.verify_finding("drift", returns=x, smallest_effect=0.5)


def test_losses_are_judged_against_the_hardest_baseline(forge):
    rng = np.random.default_rng(5)
    base = rng.gamma(2, 1, 400)
    model = base * 0.9 + rng.normal(0, 0.05, 400)
    easy = {"easy": (base * 2).tolist()}
    assert "baseline_dominance" not in failed(forge.verify_finding("beats one", model_losses=model.tolist(), baseline_losses=easy))
    both = ok(forge.verify_finding("beats both", model_losses=model.tolist(), baseline_losses=easy | {"hard": (base * 0.7).tolist()}))
    assert both["verdict"] == "REJECTED" and {"baseline_dominance", "multiple_testing"} <= failed(both)
    with pytest.raises(ForgeError, match="same origins"):
        forge.verify_finding("short", model_losses=base.tolist(), baseline_losses={"b": base[:-1].tolist()})


def test_missing_data_is_refused_not_filled(forge):
    with pytest.raises(ForgeError, match="missing or infinite"):
        forge.verify_finding("gap", returns=[0.01] * 40 + [None])
    with pytest.raises(ForgeError, match="no variation"):
        forge.verify_finding("flat", returns=[0.01] * 40)


def test_frozen_records(forge):
    t = ok(forge.tournament())
    assert list(t)[:3] == ["version", "status", "near_threshold"] and t["status"]["label"] == "EXPLORATORY"
    assert t["series"]["us_market"]["spa_p_holm"] == 0.0498 and t["near_threshold"]["series"]["us_market"]["near"]
    assert t["local_only_replication"]["series"]["us_market"] == "DISAGREE" and not any(t["claim_flags"].values())
    p = ok(forge.provenance())
    assert p["all_match"] and len(p["files"]) == 10
    runs = forge.replay_run()["runs"]
    r = ok(forge.replay_run(runs[0]["trajectory_hash"]))
    assert len(runs) == 54 and r["intact"] and r["steps"]


def test_replay_notices_an_edited_run(forge, monkeypatch, tmp_path):
    from src.forge_mcp import tools

    row = json.loads(tools.RUNS.read_text(encoding="utf-8").splitlines()[0])
    row["run"]["actions"][0]["result"]["edited"] = True
    path = tmp_path / "runs.jsonl"
    path.write_text(json.dumps(row), encoding="utf-8")
    monkeypatch.setattr(tools, "RUNS", path)
    r = forge.replay_run(row["run"]["trajectory_hash"])
    assert r["intact"] is False and not any(r["checks"].values())


def test_engines(forge):
    t = np.sort(np.random.default_rng(1).uniform(0, 300, 200)).tolist()
    h = ok(forge.fit_hawkes([t], 300.0))
    assert h["usable"] is h["identifiability"]["locally_identifiable"]
    with pytest.raises(ForgeError, match="strictly increasing"):
        forge.fit_hawkes([[3.0, 1.0]], 5.0)
    quake = {"kind": "earthquake", "lat": 24.8, "lon": 121.0, "magnitude": 7.0, "time": "2026-12-01T00:00:00Z"}
    assert ok(forge.propagate_event(quake, "2026-12-02T00:00:00Z"))["securities"]
    early = ok(forge.propagate_event({**quake, "time": "2001-01-01T00:00:00Z"}, "2001-01-02T00:00:00Z"))
    assert early["status"] != "AVAILABLE" and early["securities"] == []


@pytest.mark.parametrize("text,verdict,rule", [
    ("GARCH beats persistence in all markets.", "CONTRADICTED", "general_claim"),
    ("HAR beats the naive benchmark on India.", "CONTRADICTED", "india_beats"),
    ("D0.5 proves volatility models work.", "CONTRADICTED", "confirmatory"),
    ("Our model can predict stock prices.", "CONTRADICTED", "predicts_prices"),
    ("A profitable volatility strategy.", "CONTRADICTED", "profit"),
    ("The US result replicated.", "CONTRADICTED", "replicated"),
    ("On the US series, GARCH beat the benchmark.", "NEEDS_CONTEXT", "us_unqualified"),
    ("On the US series, GARCH beat the benchmark. This is exploratory and near-threshold (p = 0.0498).", "NO_FINDING", None),
    ("On India, no model beat persistence.", "NO_FINDING", None),
    ("D0.5 does not prove that volatility models are profitable.", "NO_FINDING", None),
    ("The US label did not replicate.", "NO_FINDING", None),
    ("QLIKE is a loss for variance forecasts.", "NO_FINDING", None),
])
def test_claim_linter(forge, text, verdict, rule):
    r = ok(forge.lint_claim(text))
    assert r["verdict"] == verdict, r["findings"]
    assert rule is None or rule in {f["rule"] for f in r["findings"]}


def test_every_linter_pointer_resolves(forge):
    from src.forge_mcp.linter import _rules
    from src.forge_mcp.tools import load_d05_view

    view = load_d05_view()
    for rule in _rules(view):
        node = view
        for part in rule["pointer"].strip("/").split("/"):
            node = node[part]
        assert node == rule["record"], rule["id"]


def test_the_session_is_bounded(forge, monkeypatch):
    from src.forge_mcp import tools

    monkeypatch.setattr(tools, "MAX_WORLDS", 2)
    wid = forge.freeze_world()["world_id"]
    forge.fork_world(wid, "a", scenarios=["oil_up_30"])
    with pytest.raises(ForgeError, match="already holds"):
        forge.fork_world(wid, "b", scenarios=["oil_up_30"])


def test_over_stdio():
    """A real client starts the server, lists its tools, and sees a refusal as an error."""
    pytest.importorskip("mcp")
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    async def go():
        params = StdioServerParameters(command=sys.executable, args=["-m", "src.forge_mcp.server"], cwd=str(ROOT))
        async with stdio_client(params) as (read, write), ClientSession(read, write) as client:
            await client.initialize()
            names = {t.name for t in (await client.list_tools()).tools}
            world = await client.call_tool("freeze_world", {})
            bad = await client.call_tool("fork_world", {"world_id": "0" * 64, "name": "x"})
            return names, json.loads(world.content[0].text), bad.isError

    names, world, refused = asyncio.run(asyncio.wait_for(go(), 90))
    assert names == TOOLS and world["label"] == "SYNTHETIC" and refused


def test_no_tool_writes_calls_out_or_runs_code():
    """The package imports no network client, no subprocess and no model client, and opens nothing for writing."""
    source = "\n".join(p.read_text(encoding="utf-8") for p in (ROOT / "src" / "forge_mcp").glob("*.py"))
    for banned in ("subprocess", "requests", "httpx", "socket", "openai", "anthropic", "write_text", "write_bytes",
                   "open(", "exec(", "eval(", "SandboxRunner", "broker"):
        assert banned not in source.replace("registry.open(", ""), banned
