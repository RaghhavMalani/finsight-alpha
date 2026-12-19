"""The retained state stops growing, and nothing leaves it unless the sealed Data artifact has it."""
import copy
from datetime import datetime, timedelta
from hashlib import sha256

import pytest

from src.risk_manager.contracts import canonical, now
from src.risk_manager.evidence import EvidenceReaders, forbidden_calls
from src.risk_manager.publication import ADMISSION_LIMIT
from src.risk_manager.retention import RETAINED, check_retained, retain
from src.risk_manager.rules import evaluate
from tests.risk_manager.conftest import ROOT


def _row(n, source="a", kind="PARTIAL_SOURCE_HEALTH", evidence=1):
    at = (datetime(2026, 1, 1) + timedelta(days=n)).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    return dict(id=sha256(f"{source}{kind}{n}".encode()).hexdigest(), source=source, kind=kind, severity="MEDIUM", status="OPEN",
                reason="x", first_seen_at=at, last_seen_at=at, occurrences=evidence, evidence=[f"{n}-{i}" for i in range(evidence)])


def _issue(rows):
    return dict(origin_records=retain(rows), n=len(rows))


def _check(issues, expected):
    check_retained(issues, expected, lambda issue: issue["n"])


def test_short_histories_are_kept_byte_for_byte():
    rows = [_row(n, evidence=RETAINED) for n in (5, 1, 9)]
    assert retain(rows) == rows
    _check([_issue(rows)], rows)


def test_long_histories_keep_the_newest():
    rows = [_row(n, evidence=n + 1) for n in range(100)]
    kept = retain(rows[::-1])
    assert [r["id"] for r in kept] == [r["id"] for r in rows[:-RETAINED - 1:-1]]
    assert kept[0]["evidence"] == rows[99]["evidence"][-RETAINED:] and kept[0]["occurrences"] == 100
    assert len(rows[99]["evidence"]) == 100  # the source is not touched
    other = [_row(n, source="b") for n in range(3)]
    _check([_issue(rows), _issue(other)], other + rows)


@pytest.mark.parametrize("sabotage", ["drop_newest", "drop_from_short", "rewrite", "duplicate", "understate", "hide_issue", "swap_older"])
def test_losing_or_changing_a_record_is_refused(sabotage):
    rows, other = [_row(n) for n in range(60)], [_row(n, source="b") for n in range(3)]
    long, short = _issue(rows), _issue(other)
    issues = [long, short]
    if sabotage == "drop_newest":
        long["origin_records"].pop()
    elif sabotage == "drop_from_short":
        short["origin_records"].pop()
    elif sabotage == "rewrite":
        short["origin_records"][0]["reason"] = "y"
    elif sabotage == "duplicate":
        long["origin_records"][0] = long["origin_records"][1]
    elif sabotage == "understate":
        long["n"] = RETAINED
    elif sabotage == "hide_issue":
        issues = [long]
    else:
        long["origin_records"][-1] = rows[0]
    with pytest.raises(ValueError, match="Data origin"):
        _check(issues, rows + other)


def test_one_full_issue_cannot_cover_for_another():
    old, new = [_row(n) for n in range(40)], [_row(n) for n in range(40, 80)]  # two windows of one source
    _check([_issue(old), _issue(new)], old + new)
    _check([_issue(new), _issue(old)], old + new)  # in either order
    cheat = dict(origin_records=old[:RETAINED], n=40)  # kept its oldest and lost its newest
    with pytest.raises(ValueError, match="newer records remain"):
        _check([cheat, _issue(new)], old + new)
    cheat = dict(origin_records=new[:RETAINED], n=40)  # the same trick in the newer window
    for issues in ([_issue(old), cheat], [cheat, _issue(old)]):
        with pytest.raises(ValueError, match="newer records remain"):
            _check(issues, old + new)


def test_a_missing_record_needs_a_full_issue_of_its_own_source_and_kind():
    a, b = [_row(n) for n in range(31)], [_row(n, source="b") for n in range(31)]
    wrong = [dict(origin_records=retain(a), n=32), dict(origin_records=retain(b), n=30)]
    with pytest.raises(ValueError, match="newer records remain"):
        _check(wrong, a + b)
    short = dict(origin_records=retain(a)[:20], n=31)
    with pytest.raises(ValueError, match="lost"):
        _check([short], a)


def test_a_record_without_a_time_is_not_taken_for_an_old_one():
    rows = [dict(_row(0), last_seen_at=None)] + [_row(n) for n in range(1, 40)]
    assert rows[0] in retain(rows) and rows[1] not in retain(rows)
    _check([_issue(rows)], rows)


def test_five_more_years_of_failures_still_fit():
    with forbidden_calls():
        evidence = EvidenceReaders(ROOT).read()
        items = evidence.values["data_issues"]["payload"]["items"]
        sizes = []
        for days in (60, 1825):
            grown = []
            for row in items:
                if row["kind"] == "SOURCE_ATTEMPT_FAILED" and row["severity"] == "HIGH":  # one record, more evidence
                    row = dict(row, occurrences=days, evidence=[sha256(f"{row['id']}{d}".encode()).hexdigest() for d in range(days)])
                grown.append(row)
            health = next(r for r in items if r["kind"] == "PARTIAL_SOURCE_HEALTH" and r["evidence"][0] in evidence.health_history)
            for d in range(days):  # one more record a day, in the same window
                grown.append(dict(health, id=sha256(f"new{d}".encode()).hexdigest()))
            later = copy.copy(evidence)
            later.values = {**evidence.values, "data_issues": {**evidence.values["data_issues"], "payload": {"items": grown}}}
            observations, _ = evaluate(later, now())
            sizes.append(len(canonical([o for o in observations if o["origin_records"]])))
    assert sizes[1] - sizes[0] < 200 and sizes[1] < ADMISSION_LIMIT / 4, sizes
