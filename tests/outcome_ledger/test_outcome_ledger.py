import asyncio
import json
import math
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

from src.outcome_ledger import (SEED_HEAD, LedgerError, LedgerWriteError, Outcome, Pending, Prediction, PredictionStore,
                                default_sources, parse_instant, reliability, resolve_due, score)
from src.outcome_ledger.resolver import D05_REPORT, D05_REPORT_SCHEMA

ROOT = Path(__file__).resolve().parents[2]
SEED = ROOT / "eval/outcome_ledger/seed.jsonl"
T0, T1 = "2025-01-01T00:00:00Z", "2025-02-01T00:00:00Z"
DUE = parse_instant("2028-06-01T00:00:00Z")


def pred(i=0, forecast=None, **kw):
    return Prediction(**{"claim": f"event {i}", "issued_at": T0, "valid_at": T1, "target": {"source": "test"},
                         "forecast": forecast or {"kind": "probability", "p": 0.7}, **kw})


def store(tmp_path, name="l.jsonl"):
    return PredictionStore(tmp_path / name)


# ------------------------------------------------------------------ the record
def test_roundtrip_and_idempotent_add(tmp_path):
    s = store(tmp_path)
    pid = s.add(pred(), recorded_at=T0)
    assert s.add(pred(), recorded_at=T0) == pid and len(s.predictions()) == 1
    s.resolve(pid, resolved_at=T1, outcome={"occurred": True}, source={"source": "test"})
    again = store(tmp_path)
    assert again.head == s.head and again.records() == s.records()
    assert again.records()[0]["resolution"]["scores"]["brier"] == pytest.approx(0.09)


@pytest.mark.parametrize("edit", [
    lambda ls: ls[0]["prediction"].update(claim="something else"),
    lambda ls: ls[0]["prediction"]["forecast"].update(p=0.99),
    lambda ls: ls[1]["scores"].update(brier=0.0),
    lambda ls: ls[1]["outcome"].update(occurred=False),
    lambda ls: ls.pop(0),
    lambda ls: ls.reverse(),
])
def test_editing_the_file_breaks_the_chain(tmp_path, edit):
    s = store(tmp_path)
    pid = s.add(pred(), recorded_at=T0)
    s.resolve(pid, resolved_at=T1, outcome={"occurred": True}, source={"source": "test"})
    lines = [json.loads(x) for x in s.path.read_text(encoding="utf-8").splitlines()]
    edit(lines)
    s.path.write_text("\n".join(json.dumps(x, sort_keys=True, ensure_ascii=False) for x in lines) + "\n", encoding="utf-8")
    with pytest.raises(LedgerError, match="chain is broken"):
        store(tmp_path)


def test_a_rehashed_score_edit_is_still_caught(tmp_path):
    """Re-hashing the chain after editing a score does not help: scores are recomputed."""
    from hashlib import sha256

    from src.outcome_ledger.store import _canon

    s = store(tmp_path)
    pid = s.add(pred(), recorded_at=T0)
    s.resolve(pid, resolved_at=T1, outcome={"occurred": False}, source={"source": "test"})
    lines = [json.loads(x) for x in s.path.read_text(encoding="utf-8").splitlines()]
    lines[1]["scores"]["brier"] = 0.0
    lines[1]["hash"] = sha256(_canon({k: v for k, v in lines[1].items() if k != "hash"})).hexdigest()
    s.path.write_text("\n".join(json.dumps(x, sort_keys=True, ensure_ascii=False) for x in lines) + "\n", encoding="utf-8")
    with pytest.raises(LedgerError, match="scores do not follow"):
        store(tmp_path)


def test_a_torn_line_is_refused_not_dropped(tmp_path):
    s = store(tmp_path)
    s.add(pred(), recorded_at=T0)
    with s.path.open("a", encoding="utf-8") as fh:
        fh.write('{"seq": 1, "pre')
    with pytest.raises(LedgerError, match="unreadable"):
        store(tmp_path)


def test_time_order_is_enforced(tmp_path):
    s = store(tmp_path)
    with pytest.raises(LedgerError, match="before it was issued"):
        s.add(pred(), recorded_at="2024-12-31T00:00:00Z")
    with pytest.raises(LedgerError, match="before its target time"):
        s.add(pred(), recorded_at=T1)  # a hindsight "prediction"
    with pytest.raises(LedgerError, match="precedes"):
        pred(valid_at="2024-01-01T00:00:00Z")
    with pytest.raises(LedgerError, match="timezone"):
        pred(issued_at="2025-01-01T00:00:00")
    pid = s.add(pred(), recorded_at=T0)
    with pytest.raises(LedgerError, match="before valid_at"):
        s.resolve(pid, resolved_at="2025-01-31T23:59:59Z", outcome={"occurred": True}, source={"source": "t"})
    s.resolve(pid, resolved_at=T1, outcome={"occurred": True}, source={"source": "t"})
    with pytest.raises(LedgerError, match="already resolved"):
        s.resolve(pid, resolved_at=T1, outcome={"occurred": False}, source={"source": "t"})


def test_a_hindsight_prediction_cannot_be_slipped_in_behind_an_outcome(tmp_path):
    from src.outcome_ledger.store import _canon
    from hashlib import sha256

    s = store(tmp_path)
    pid = s.add(pred(), recorded_at=T0)
    s.resolve(pid, resolved_at="2025-03-01T00:00:00Z", outcome={"occurred": True}, source={"source": "t"})
    late = pred(forecast={"kind": "probability", "p": 0.999})
    with pytest.raises(LedgerError, match="behind a later one"):
        s.add(late, recorded_at=T0)
    # Writing the line by hand, correctly hashed, does not help either.
    line = {"seq": 2, "prev": s.head, "type": "prediction", "prediction_id": late.prediction_id, "recorded_at": T0,
            "prediction": late.body()}
    line["hash"] = sha256(_canon(line)).hexdigest()
    with s.path.open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(line, sort_keys=True, ensure_ascii=False) + "\n")
    with pytest.raises(LedgerError, match="behind a later event"):
        store(tmp_path)


def test_an_import_says_when_it_arrived_and_when_it_was_first_recorded(tmp_path):
    first = store(tmp_path, "a.jsonl")
    first.add(pred(), recorded_at=T0)
    s = store(tmp_path, "b.jsonl")
    with pytest.raises(LedgerError, match="before it was"):
        s.import_from(first, now="2024-12-31T00:00:00Z")
    with pytest.raises(LedgerError, match="only from the pinned seed"):  # a throwaway ledger written in hindsight
        s.import_from(first, now=T1)
    s.import_from(first, now="2025-01-20T00:00:00Z")
    row = store(tmp_path, "b.jsonl").records()[0]
    assert row["recorded_at"] == "2025-01-20T00:00:00Z"
    assert row["imported"] == {"recorded_at": T0, "hash": first.head, "head": first.head}


def test_only_the_committed_seed_may_arrive_after_its_target_time(tmp_path):
    seed = PredictionStore(SEED)
    assert seed.head == SEED_HEAD
    assert store(tmp_path).import_from(seed, now="2028-03-01T00:00:00Z") == 16
    assert all(r["imported"]["head"] == SEED_HEAD for r in store(tmp_path).records())


def test_a_prediction_reads_back_as_it_was_written(tmp_path):
    s = store(tmp_path)
    pid = s.add(pred(target={"source": "t", "weights": {10: "a", 2: "b"}}), recorded_at=T0)  # keys JSON turns to text
    s.resolve(pid, resolved_at=T1, outcome={"occurred": True}, source={"source": "t", "weights": {10: 1, 2: 1}})
    assert store(tmp_path).records()[0]["prediction_id"] == pid


def test_a_ledger_that_lost_its_last_newline_is_refused(tmp_path):
    s = store(tmp_path)
    s.add(pred(), recorded_at=T0)
    s.path.write_bytes(s.path.read_bytes()[:-1])
    with pytest.raises(LedgerError, match="not finished"):
        store(tmp_path)


def test_bytes_that_hide_behind_the_parser_are_refused(tmp_path):
    s = store(tmp_path)
    s.add(pred(), recorded_at=T0)
    s.path.write_bytes(s.path.read_bytes().replace(b'{"hash"', b'{"seq": 7, "hash"', 1))  # a duplicate key
    with pytest.raises(LedgerError, match="did not write"):
        store(tmp_path)


def test_a_second_writer_cannot_fork_the_chain(tmp_path):
    a, b = store(tmp_path), store(tmp_path)
    a.add(pred(1), recorded_at=T0)
    with pytest.raises(LedgerError, match="someone else"):
        b.add(pred(2), recorded_at=T0)
    assert len(store(tmp_path).predictions()) == 1


def test_a_failed_write_stops_the_store_until_it_is_reopened(tmp_path, monkeypatch):
    from src.outcome_ledger import store as module

    s = store(tmp_path)
    s.add(pred(1, target={"source": "good"}), recorded_at=T0)
    s.add(pred(2, target={"source": "good"}), recorded_at=T0)
    real = module.os.fsync
    good = {"good": lambda *_: Outcome({"occurred": True}, {"source": "good"})}
    with monkeypatch.context() as m:
        m.setattr(module.os, "fsync", lambda fd: (_ for _ in ()).throw(OSError("disk")))
        with pytest.raises(LedgerWriteError):
            resolve_due(s, good, now=DUE)
    assert module.os.fsync is real
    with pytest.raises(LedgerWriteError, match="open the ledger again"):
        resolve_due(s, good, now=DUE)
    again = store(tmp_path)  # the line did reach the disk; nothing is written twice
    assert len(resolve_due(again, good, now=DUE)["resolved"]) == 1
    assert store(tmp_path).verify() == [] and len(store(tmp_path).resolutions()) == 2


def test_reads_are_copies(tmp_path):
    s = store(tmp_path)
    pid = s.add(pred(), recorded_at=T0)
    s.predictions()[pid]["forecast"]["p"] = 0.1
    next(s.events())["prediction"]["claim"] = "x"
    assert s.predictions()[pid]["forecast"]["p"] == 0.7 and s.verify() == []


@pytest.mark.parametrize("forecast", [
    {"kind": "guess"}, {"kind": "probability", "p": 1.2}, {"kind": "probability", "p": math.nan},
    {"kind": "probability", "p": True}, {"kind": "probability"},
    {"kind": "quantiles", "levels": [0.5, 0.1], "values": [1, 2]},
    {"kind": "quantiles", "levels": [0.1, 0.5], "values": [1, math.inf]},
    {"kind": "quantiles", "levels": [0.1, 0.5], "values": [2, 1]},
    {"kind": "interval", "lower": 2, "upper": 1, "nominal": 0.8}, {"kind": "interval", "lower": 0, "upper": 1},
    {"kind": "label", "expected": ""}, {"kind": "label", "expected": "A", "probability": -0.1},
])
def test_malformed_forecasts_are_refused(forecast):
    with pytest.raises(LedgerError):
        pred(forecast=forecast)


@pytest.mark.parametrize("forecast, outcome", [
    ({"kind": "probability", "p": 0.5}, {}), ({"kind": "probability", "p": 0.5}, {"occurred": None}),
    ({"kind": "probability", "p": 0.5}, {"occurred": "no"}),
    ({"kind": "interval", "lower": 0, "upper": 1, "nominal": 0.8}, {"value": math.nan}),
    ({"kind": "label", "expected": "A"}, {"label": None}),
])
def test_a_missing_outcome_is_never_scored_as_a_miss(tmp_path, forecast, outcome):
    s = store(tmp_path)
    pid = s.add(pred(forecast=forecast), recorded_at=T0)
    with pytest.raises(LedgerError, match="resolves with"):
        s.resolve(pid, resolved_at=T1, outcome=outcome, source={"source": "t"})
    assert s.records()[0]["resolved"] is False


# ------------------------------------------------------------------ scores
def test_scores_by_hand():
    r = score({"kind": "probability", "p": 0.8}, {"occurred": False})
    assert r["brier"] == pytest.approx(0.64) and r["log"] == pytest.approx(-math.log(0.2))
    assert score({"kind": "probability", "p": 1.0}, {"occurred": False})["log_clipped"] is True
    q = score({"kind": "quantiles", "levels": [0.1, 0.9], "values": [0.0, 10.0]}, {"value": 12.0})
    assert q["pinball"] == pytest.approx((0.1 * 12 + 0.9 * 2) / 2) and q["above_highest"] is True
    assert score({"kind": "interval", "lower": 0, "upper": 1, "nominal": 0.8}, {"value": 1})["covered"] is True
    assert score({"kind": "label", "expected": "A", "probability": None}, {"label": "B"}) == {"hit": False}


def test_brier_and_log_are_proper():
    """Under a true rate of 0.3, the expected score is best at p = 0.3."""
    def expected(p, key):
        return sum(w * score({"kind": "probability", "p": p}, {"occurred": y})[key] for w, y in ((0.3, True), (0.7, False)))
    for key in ("brier", "log"):
        assert min((expected(p / 100, key), p) for p in range(1, 100))[1] == 30


def test_reliability_keeps_pending_and_unscored_apart_from_zero(tmp_path):
    s = store(tmp_path)
    pids = [s.add(pred(i, {"kind": "probability", "p": 0.75}, model="m"), recorded_at=T0) for i in range(20)]
    s.add(pred(99, {"kind": "label", "expected": "A"}, model="pending-only"), recorded_at=T0)
    for i, pid in enumerate(pids[:16]):
        s.resolve(pid, resolved_at=T1, outcome={"occurred": i < 12}, source={"source": "t"})
    r = reliability(s.records())
    assert (r["m"]["n"], r["m"]["resolved"], r["m"]["pending"]) == (20, 16, 4)
    filled = [b for b in r["m"]["curve"] if b["n"]]
    assert len(filled) == 1 and filled[0]["observed"] == 0.75 and filled[0]["mean_p"] == 0.75
    lo, hi = filled[0]["observed_ci95"]
    assert lo < 0.75 < hi
    assert all(b["observed"] is None for b in r["m"]["curve"] if not b["n"])
    p = r["pending-only"]
    assert p["resolved"] == 0 and p["mean_brier"] is None and p["label"] == {"n": 0, "hits": None, "hit_ci95": None} and p["interval"]["covered"] is None


def test_synthetic_and_real_predictions_are_never_scored_together(tmp_path):
    s = store(tmp_path)
    s.add(pred(1, labels=("SYNTHETIC",)), recorded_at=T0)
    s.add(pred(2), recorded_at=T0)
    with pytest.raises(ValueError, match="never scored together"):
        reliability(s.records())


# ------------------------------------------------------------------ resolver and seed
def report(tmp_path, **change):
    reg = json.loads((ROOT / "eval/dynamics_d05/prospective-registration.json").read_text(encoding="utf-8"))
    s = reg["series"]["us_market"]
    losses = {c: 0.3 for c in s["finalists"].values()} | {s["benchmark"]: 0.4, s["finalists"]["har"]: 0.5}
    body = {"schema": D05_REPORT_SCHEMA, "registration_sha256": reg["registration_sha256"],
            "series": {"us_market": {"vintage_last_session": "2028-01-31", "label": "NO_EVIDENCE_BEYOND_PERSISTENCE",
                                     "qlike": losses}}, **change}
    path = tmp_path / D05_REPORT
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(body), encoding="utf-8")


def live_copy(tmp_path):
    s = store(tmp_path)
    now = "2026-12-19T00:00:00Z"
    assert s.import_from(PredictionStore(SEED), now=now) == 16 and s.import_from(PredictionStore(SEED), now=now) == 0
    return s


def test_seed_carries_the_published_verdicts_and_declares_no_probability():
    seed = PredictionStore(SEED)
    recs = seed.records()
    verdicts = json.loads((ROOT / "eval/dynamics_d05/holdout-report.json").read_text(encoding="utf-8"))["final"]["verdicts"]
    got = {r["target"]["series"]: r["forecast"]["expected"] for r in recs if r["target"]["quantity"] == "verdict"}
    assert got == {k: v["label"] for k, v in verdicts.items()}
    assert len(recs) == 16 and all(r["forecast"]["probability"] is None for r in recs)
    assert all(r["labels"] == ["EXPLORATORY"] and not r["resolved"] and r["world_hash"] is None for r in recs)
    registered = json.loads((ROOT / "eval/dynamics_d05/prospective-registration.json").read_text(encoding="utf-8"))["registered_at"]
    assert all(r["issued_at"] > registered for r in recs)  # written down later than the registration, and says so


def test_seed_references_resolve_to_the_frozen_bytes():
    from hashlib import sha256

    for r in PredictionStore(SEED).records():
        for ref in r["evidence_refs"]:
            raw = (ROOT / ref["path"]).read_bytes().replace(b"\r\n", b"\n")
            assert sha256(raw).hexdigest() == ref["sha256"]
            node = json.loads(raw)
            for part in ref["pointer"].strip("/").split("/"):
                node = node[part]


def test_nothing_resolves_before_its_time_or_without_its_source(tmp_path):
    s = live_copy(tmp_path)
    r = resolve_due(s, default_sources(tmp_path), now=parse_instant("2027-12-31T23:59:59Z"))
    assert not r["resolved"] and {p["state"] for p in r["pending"]} == {"NOT_DUE"}
    r = resolve_due(s, default_sources(tmp_path), now=DUE)
    assert not r["resolved"] and {p["state"] for p in r["pending"]} == {"AWAITING_SOURCE"}
    assert {p["state"] for p in resolve_due(s, {}, now=DUE)["pending"]} == {"NO_RESOLVER"}
    assert not s.resolutions()


def test_a_published_report_resolves_only_the_series_it_scores(tmp_path):
    report(tmp_path)
    s = live_copy(tmp_path)
    r = resolve_due(s, default_sources(tmp_path), now=DUE)
    assert len(r["resolved"]) == 8 and all("in_market" in p["reason"] for p in r["pending"])
    hits = {x["model"]: x["resolution"]["scores"]["hit"] for x in s.records() if x["resolved"]}
    assert hits["finalist panel"] is False and hits["har"] is False and hits["garch"] is True
    assert store(tmp_path).verify() == []
    assert resolve_due(s, default_sources(tmp_path), now=DUE)["resolved"] == []


@pytest.mark.parametrize("change, reason", [
    ({"registration_sha256": "0" * 64}, "does not score this registration"),
    ({"schema": "x"}, "schema"),
    ({"series": {"us_market": {"vintage_last_session": "2027-11-30", "label": "BEATS_PERSISTENCE"}}}, "ends before"),
    ({"series": {"us_market": {"vintage_last_session": "2028-01-31"}}}, "holds no"),
    ({"series": {"us_market": {"vintage_last_session": "unknown", "label": "BEATS_PERSISTENCE"}}}, "no readable"),
    ({"series": {"us_market": {"vintage_last_session": "2028-06-02", "label": "BEATS_PERSISTENCE"}}}, "in the future"),
    ({"series": {"us_market": {"vintage_last_session": "2028-01-31", "label": "NOT_SCORED"}}}, "not a registered label"),
])
def test_a_report_that_does_not_qualify_leaves_everything_pending(tmp_path, change, reason):
    report(tmp_path, **change)
    r = resolve_due(live_copy(tmp_path), default_sources(tmp_path), now=DUE)
    assert not r["resolved"] and any(reason in p["reason"] for p in r["pending"])


@pytest.mark.parametrize("bad", [math.nan, None, "0.3", True, 10**400])
def test_a_loss_that_is_not_a_number_is_never_a_miss(tmp_path, bad):
    reg = json.loads((ROOT / "eval/dynamics_d05/prospective-registration.json").read_text(encoding="utf-8"))
    s = reg["series"]["us_market"]
    for broken in (s["benchmark"], s["finalists"]["har"]):
        losses = {c: 0.3 for c in s["finalists"].values()} | {s["benchmark"]: 0.4, broken: bad}
        (tmp_path / broken).mkdir()
        report(tmp_path / broken, series={"us_market": {"vintage_last_session": "2028-01-31", "qlike": losses}})
        ledger = live_copy(tmp_path / broken)
        resolve_due(ledger, default_sources(tmp_path / broken), now=DUE)
        got = {r["target"]["config_id"] for r in ledger.records() if r["resolved"]}
        assert got == (set() if broken == s["benchmark"] else set(s["finalists"].values()) - {broken, s["benchmark"]})


def test_every_registered_verdict_resolves(tmp_path):
    """The labels are those the frozen D0.5 runner can give; none may leave a prediction waiting."""
    import re

    from src.outcome_ledger.resolver import D05_VERDICTS

    source = (ROOT / "src/dynamics_d05/runner.py").read_text(encoding="utf-8")
    given = set(re.findall(r'"([A-Z_]*_PERSISTENCE[A-Z_]*)"', source))
    assert D05_VERDICTS == given - {"GENERAL_BEATS_PERSISTENCE"}  # that one is for all series together
    for verdict in D05_VERDICTS:
        (tmp_path / verdict).mkdir()
        report(tmp_path / verdict, series={"us_market": {"vintage_last_session": "2028-01-31", "label": verdict}})
        ledger = live_copy(tmp_path / verdict)
        resolve_due(ledger, default_sources(tmp_path / verdict), now=DUE)
        done = [r for r in ledger.records() if r["resolved"]]
        assert [r["resolution"]["scores"]["hit"] for r in done] == [verdict == "BEATS_PERSISTENCE"]


def test_one_broken_source_does_not_stop_the_others(tmp_path):
    s = store(tmp_path)
    s.add(pred(1, target={"source": "bad"}), recorded_at=T0)
    s.add(pred(2, target={"source": "good"}), recorded_at=T0)
    s.add(pred(3, target={"source": "empty"}), recorded_at=T0)

    def bad(*_):
        raise ValueError("boom")

    r = resolve_due(s, {"bad": bad, "good": lambda *_: Outcome({"occurred": True}, {"source": "good"}),
                        "empty": lambda *_: Pending("not yet")}, now=DUE)
    assert len(r["resolved"]) == 1 and [p["state"] for p in r["pending"]] == ["SOURCE_ERROR", "AWAITING_SOURCE"]


def test_the_committed_seed_and_view_rebuild():
    for script in ("build_outcome_ledger_seed.py", "export_outcome_ledger_view.py"):
        out = subprocess.run([sys.executable, f"scripts/{script}", "--check"], cwd=ROOT, capture_output=True, text=True)
        assert out.returncode == 0, out.stdout + out.stderr


def test_the_view_labels_its_synthetic_part_and_shows_no_score_for_the_seed():
    v = json.loads((ROOT / "eval/outcome_ledger/learn-view.json").read_text(encoding="utf-8"))
    assert v["synthetic_demo"]["label"] == "SYNTHETIC" and v["seed"]["label"] == "EXPLORATORY"
    assert v["seed"]["head"] == PredictionStore(SEED).head and v["seed"]["resolved"] == 0
    assert all(c["mean_brier"] is None for rows in v["seed"]["by"].values() for c in rows)
    m = {c["component"]: c for c in v["synthetic_demo"]["by"]["model"]}
    assert m["synthetic-overconfident"]["mean_log"] > m["synthetic-calibrated"]["mean_log"]


# ------------------------------------------------------------------ live wiring and API
def client():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from backend.routes import outcomes

    app = FastAPI()
    app.include_router(outcomes.router)
    return TestClient(app)


def test_the_live_service_seeds_and_resolves_without_touching_the_repository(tmp_path, monkeypatch):
    from src.live import runtime
    from src.live.runtime import LiveService
    from src.live.store import LiveStore

    before = SEED.read_bytes()

    async def run():
        service = LiveService(LiveStore(tmp_path / "live"), feeds=[], clock=lambda: datetime(2026, 12, 19, tzinfo=timezone.utc))
        await service.start()
        try:
            assert service.health()["outcomes"]["state"] == "OK"
            assert service.health()["outcomes"]["pending"] == {"NOT_DUE": 16}
            assert len(service.outcomes.records()) == 16
        finally:
            await service.stop()

    asyncio.run(run())
    assert (tmp_path / "live/outcomes/ledger.jsonl").is_file() and SEED.read_bytes() == before
    # A corrupt ledger is reported and left as it is; the spine still starts.
    ledger = tmp_path / "live/outcomes/ledger.jsonl"
    ledger.write_text(ledger.read_text(encoding="utf-8").replace("BEATS", "LOSES"), encoding="utf-8")
    kept = ledger.read_bytes()

    async def again():
        service = LiveService(LiveStore(tmp_path / "live"), feeds=[], clock=lambda: datetime(2026, 12, 20, tzinfo=timezone.utc))
        await service.start()
        try:
            assert service.health()["outcomes"]["state"] == "ERROR"
            monkeypatch.setattr(runtime, "_service", service)
            assert client().get("/outcomes/ledger").status_code == 503  # not quietly the seed
            assert client().get("/outcomes/reliability").status_code == 503
        finally:
            await service.stop()

    asyncio.run(again())
    assert ledger.read_bytes() == kept


def test_api_is_read_only_and_reports_its_origin():
    c = client()
    body = c.get("/outcomes/ledger", params={"limit": 5}).json()
    assert body["origin"] == "seed" and body["total"] == 16 and len(body["items"]) == 5
    assert c.get("/outcomes/ledger", params={"resolved": True}).json()["total"] == 0
    rel = c.get("/outcomes/reliability", params={"by": "tool"}).json()
    assert rel["components"]["dynamics-d0.5"]["mean_brier"] is None
    assert c.get("/outcomes/reliability", params={"by": "colour"}).status_code == 422
    assert c.post("/outcomes/ledger", json={}).status_code == 405
