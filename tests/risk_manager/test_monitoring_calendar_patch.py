"""A patch release of the calendar package keeps a retained source's definition; nothing else does."""
from copy import deepcopy
from pathlib import Path

import pytest

from src.risk_manager.contracts import canonical
from src.risk_manager.monitoring import _baseline, _profiles, _source, monitoring_operation

ROOT = Path(__file__).resolve().parents[2]
CHANGED = "^Retained Data source definition changed$"


@pytest.fixture(scope="module")
def frozen():
    """The reviewed definitions, one frozen Ken French source and its cutoff."""
    with monitoring_operation():
        _, receipt, _ = _baseline(ROOT)
        profiles = _profiles(ROOT, receipt)
    source = next(row for row in receipt["source_versions"] if row["source"] == "ken-french:daily-factors")
    assert source["calendar"]["version"] == "4.13.2"
    return source, receipt["as_of"], profiles


def with_calendar(source, **changes):
    changed = deepcopy(source)
    changed["calendar"].update(changes)
    return changed


@pytest.mark.parametrize("version", ["4.13.2", "4.13.4"])
def test_a_patch_release_is_the_same_definition(frozen, version):
    source, cutoff, profiles = frozen
    value = with_calendar(source, version=version)
    before = canonical(value)
    _source(value, cutoff, profiles=profiles)
    assert canonical(value) == before  # the retained version is never rewritten


@pytest.mark.parametrize("changes", [
    {"version": "4.14.0"},
    {"version": "5.0.0"},
    {"version": "4.13.4-beta"},
    {"version": "4.13.4\n"},
    {"version": "4.13"},
    {"version": "4.13.x"},  # the marker used for comparison must not pass as a version
    {"mic": "XNAS"},
    {"status": "EVIDENCED"},
    {"source_url": "https://github.com/example/exchange_calendars"},
], ids=lambda changes: "-".join(map(repr, *changes.items())))
def test_every_other_calendar_change_is_refused(frozen, changes):
    source, cutoff, profiles = frozen
    with pytest.raises(ValueError, match=CHANGED):
        _source(with_calendar(source, **{"version": "4.13.4", **changes}), cutoff, profiles=profiles)


def test_a_patch_release_does_not_excuse_another_change(frozen):
    source, cutoff, profiles = frozen
    value = with_calendar(source, version="4.13.4")
    value["field_definition"] = "different raw market meaning"
    with pytest.raises(ValueError, match=CHANGED):
        _source(value, cutoff, profiles=profiles)
