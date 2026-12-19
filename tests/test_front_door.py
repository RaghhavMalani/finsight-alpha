"""The two commands a stranger runs first: ``finsight verify`` and ``finsight grade``."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tomllib
from hashlib import sha256
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from finsight import __main__ as cli
from finsight import evidence, verify
from finsight.grade import InputError, grade, read_trials, render
from src.dynamics_d05.spec import LIBRARIES

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "synthetic_trials.csv"


def _csv(path, table, **kw):
    table.to_csv(path, index=False, **kw)
    return path


def _noise(n=504, k=40, seed=5):
    return pd.DataFrame(np.random.default_rng(seed).normal(0, 0.01, (n, k)), columns=[f"c{i}" for i in range(k)])


def test_the_luckiest_of_many_skill_less_strategies_is_refused():
    g = grade(read_trials(EXAMPLE))
    assert (g["tried"], g["verdict"]) == (40, "REJECTED")
    assert g["p_if_it_were_the_only_try"] < 0.01  # alone it would have looked convincing


def test_a_real_edge_among_the_same_tries_is_accepted():
    table = _noise()
    table["edge"] = np.random.default_rng(3).normal(0.003, 0.01, len(table))
    g = grade(table)
    assert (g["configuration"], g["verdict"]) == ("edge", "VERIFIED_PARTIAL")


def test_tries_without_returns_still_count():
    table = _noise(k=1)
    table["c0"] += 0.0014 - table["c0"].mean()
    alone, honest = grade(table), grade(table, also_tried=400)
    assert (alone["verdict"], honest["verdict"], honest["tried"]) == ("VERIFIED_PARTIAL", "REJECTED", 401)


def test_picking_a_column_does_not_lower_the_count():
    g = grade(_noise(), pick="c7")
    assert (g["configuration"], g["tried"]) == ("c7", 40) and g["rank"] > 1


def test_drawdown_and_sharpe_are_the_textbook_ones():
    x = np.tile([0.02, -0.01, 0.005], 40)
    x[:2] = [-0.10, -0.10]  # a loss from the very first day
    g = grade(pd.DataFrame({"a": x}), per_year=12)
    assert g["sharpe_per_year"] == pytest.approx(x.mean() / x.std(ddof=1) * 12 ** 0.5, rel=0.01)
    assert g["max_drawdown"] == pytest.approx(0.19)


@pytest.mark.parametrize("change, reason", [
    (lambda t: t.assign(c0=t.c0.where(t.index != 9)), "1 missing value"),
    (lambda t: t.assign(c0="x"), "neither numbers nor ISO dates"),
    (lambda t: t.assign(c0=[1, 0] * 252), "whole numbers"),
    (lambda t: t.assign(c0=t.c0 * 30), "more than 20%"),
    (lambda t: t.rename(columns={"c1": "c0"}), "name of its own"),
    (lambda t: t.assign(c1="x"), "something other than numbers"),
    (lambda t: t.assign(c0=t.c0 * 100 - 5), "loses 100%"),
    (lambda t: t.head(59), "at least 60"),
    (lambda t: t * 0, "no configuration moves"),
    (lambda t: t.assign(c0=0.0, c1=0.0, c2=np.r_[0.02, np.zeros(503)]), "no configuration moves"),
])
def test_a_file_that_cannot_be_graded_is_refused_with_the_reason(tmp_path, change, reason):
    path = _csv(tmp_path / "t.csv", change(_noise(k=3)))
    with pytest.raises(InputError, match=reason):
        grade(read_trials(path))


def test_dates_must_increase(tmp_path):
    table = _noise(n=80, k=2)
    table.insert(0, "date", pd.bdate_range("2024-01-01", periods=80).strftime("%Y-%m-%d"))
    assert list(read_trials(_csv(tmp_path / "ok.csv", table)).columns) == ["c0", "c1"]
    with pytest.raises(InputError, match="must increase"):
        read_trials(_csv(tmp_path / "back.csv", table.iloc[::-1]))


def test_no_layout_can_hide_a_try_or_grade_the_row_numbers(tmp_path):
    table = _noise(k=60)
    hashes = table.set_axis([f"sma #{i}" for i in range(60)], axis=1)
    assert list(read_trials(_csv(tmp_path / "a.csv", hashes)).columns) == list(hashes.columns)
    table.to_csv(tmp_path / "b.csv")  # pandas writes its row numbers first
    compact = table.set_axis(pd.bdate_range("2024-01-01", periods=504).strftime("%Y%m%d"))
    compact.to_csv(tmp_path / "c.csv", index_label="day")
    for name in ("b.csv", "c.csv"):
        assert list(read_trials(tmp_path / name).columns) == list(table.columns)
    lines = (tmp_path / "b.csv").read_text().splitlines()
    for row, width in ((lines[0].rsplit(",", 1)[0], "values under"), (lines[0] + ",more", "values under")):
        (tmp_path / "d.csv").write_text("\n".join([row, *lines[1:]]))
        with pytest.raises(InputError, match=width):
            read_trials(tmp_path / "d.csv")
    (tmp_path / "e.csv").write_text("\n".join([*lines[:50], "#" + lines[50], *lines[51:]]))  # a row commented out
    with pytest.raises(InputError):
        read_trials(tmp_path / "e.csv")


def test_comments_names_and_gaps_are_told_apart(tmp_path):
    body = [f"{v:.5f},{-v:.5f}" for v in _noise(k=1).c0]
    path = tmp_path / "t.csv"
    for first, names in ((["#1,#2"], ["#1", "#2"]), (["# made, by, hand", "a,b"], ["a", "b"]), (["# 1,# 2"], ["# 1", "# 2"])):
        path.write_text("\n".join([*first, *body, "", ""]))
        table = read_trials(path)
        assert (list(table.columns), len(table)) == (names, 504)
    path.write_text("\n\n".join(["# spaced", "a,b", *body]))
    assert len(read_trials(path)) == 504
    path.write_text("\n".join(body))
    with pytest.raises(InputError, match="first row holds numbers"):
        read_trials(path)
    path.write_text("\n".join(["a", *["0.01", "-0.01"] * 40, "", "0.01"]))
    with pytest.raises(InputError, match="row 81 is blank"):
        read_trials(path)


def test_a_strategy_that_never_traded_still_counts():
    table = _noise(k=3)
    table["flat"], table["nearly"] = 0.0, 0.001 + np.random.default_rng(0).normal(0, 1e-18, len(table))
    assert grade(table)["tried"] == 5
    with pytest.raises(InputError, match="move"):
        grade(table, pick="flat")


def test_the_options_do_something():
    table = _noise()
    power = {c["verifier"]: c["status"] for c in grade(table, smallest_effect=0.2)["checks"]}["statistical_power"]
    assert power == "pass"
    ranks = [grade(table, pick=c)["rank"] for c in table]
    assert sorted(ranks) == list(range(1, 41))
    for wrong in (dict(also_tried=-1), dict(smallest_effect=0), dict(per_year=0), dict(pick="nobody")):
        with pytest.raises(InputError):
            grade(table, **wrong)


def test_exit_codes_and_json(tmp_path, capsys):
    out = tmp_path / "g.json"
    assert cli.main(["grade", str(EXAMPLE), "--json", str(out)]) == 1
    assert json.loads(out.read_text())["verdict"] == "REJECTED"
    assert cli.main(["grade", str(tmp_path / "absent.csv")]) == 2
    assert "cannot grade" in capsys.readouterr().out
    assert cli.main([]) == 0 and cli.main(["nonsense"]) == 2


def test_the_readme_shows_what_the_command_prints():
    shown = (ROOT / "README.md").read_text(encoding="utf-8").split("```\nrule_05")[1].split("```")[0]
    printed = render(grade(read_trials(EXAMPLE)))
    for line in filter(None, map(str.strip, ("rule_05" + shown).splitlines())):
        assert line in printed


def test_every_check_exists_and_a_failing_one_fails_the_command(monkeypatch, capsys):
    assert all((ROOT / "scripts" / line.split()[0]).is_file() for line, _ in verify.CHECKS)
    bad = verify._script("export_dynamics_d1_view.py --no-such-option")
    assert not bad["passed"] and "no-such-option" in bad["said"]
    monkeypatch.setattr(verify, "CHECKS", (("export_dynamics_d1_view.py --no-such-option", "nothing"),))
    assert verify.main([]) == 1
    assert "2 of 3 checks passed" in capsys.readouterr().out


def test_verify_covers_every_published_result():
    run = {line.split()[0] for line, _ in verify.CHECKS}
    other = {"verify_dynamics_d0_5.py", "verify_dynamics_d0_5_1.py", "build_outcome_ledger_seed.py", "build_world_fork_demo.py",
             "verify_forge_baseline_bytes.py", "build_world_fork_breaking.py"}
    assert run == other | {p.name for p in (ROOT / "scripts").glob("export_*_view.py")}


def test_the_evidence_covers_everything_the_freezes_name():
    record = json.loads(evidence.RECORD.read_text(encoding="utf-8"))
    for name in ("eval/dynamics_d1/freeze.json", "eval/router/freeze.json"):
        listed = json.loads((ROOT / name).read_text(encoding="utf-8"))["files"]
        assert set(listed) - set(record) <= {"docs/u13-router.md"}  # the results were added to this one later


def test_a_changed_missing_or_unrecorded_evidence_file_is_reported(monkeypatch, tmp_path):
    assert verify._evidence()["passed"]
    record = json.loads(evidence.RECORD.read_text(encoding="utf-8"))
    pages = {p for p in record if p.startswith("frontend-v2/")}
    assert sum("pin.generated" in p for p in pages) >= 5 and any("d05-view" in p for p in pages)
    for name in ("eval/dynamics_d1/report.json", "eval/dynamics_d1/freeze.json", "eval/router/report.json", "src/router/env.py",
                 "eval/dynamics_d05/freeze.json", "eval/outcome_ledger/seed.jsonl",
                 "data/exports/forge_v0_2_5_1_behavioral_hardening/episodes.jsonl"):
        assert evidence.differences(record, {**record, name: "0"}) == [f"{name}: changed"]
        assert evidence.differences(record, {k: v for k, v in record.items() if k != name}) == [f"{name}: missing"]
        assert evidence.differences({k: v for k, v in record.items() if k != name}, record) == [f"{name}: not recorded"]
    (tmp_path / "eval/router").mkdir(parents=True)
    (tmp_path / "eval/router/report.json").write_bytes(b"{}\r\n")
    assert evidence.current(tmp_path) == {"eval/router/report.json": sha256(b"{}\n").hexdigest()}
    monkeypatch.setattr(evidence, "RECORD", tmp_path / "empty.json")
    evidence.RECORD.write_text("{}")
    assert not verify._evidence()["passed"]


def test_the_grader_control_notices_a_grader_that_says_yes_to_everything(monkeypatch):
    assert verify._grader()["passed"]
    for always in ("VERIFIED", "REJECTED"):
        monkeypatch.setattr("finsight.grade.grade", lambda *a, **k: {"verdict": always})
        assert not verify._grader()["passed"]


def test_the_example_is_what_its_script_writes(tmp_path):
    (tmp_path / "make_trials.py").write_bytes((ROOT / "examples" / "make_trials.py").read_bytes())
    subprocess.run([sys.executable, str(tmp_path / "make_trials.py")], check=True)
    assert (tmp_path / "synthetic_trials.csv").read_bytes() == EXAMPLE.read_bytes()


def test_local_links_in_the_front_documents_resolve():
    for name in ("README.md", "docs/project-history.md", "docs/u17-front-door.md", "docs/u18-watch.md"):
        path = ROOT / name
        for link in re.findall(r"\]\(([^)#]+)(?:#[^)]*)?\)", path.read_text(encoding="utf-8")):
            if not link.startswith("http"):
                assert (path.parent / link).exists(), f"{name}: {link}"


def test_every_dependency_is_pinned():
    pinned = {re.sub(r"[-_.]+", "-", line.split("==")[0]).lower() for line in (ROOT / "constraints.txt").read_text().splitlines()
              if "==" in line}
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    extras = project["optional-dependencies"]
    wanted = {re.split(r"[<>=\[]", n)[0].lower() for n in [*project["dependencies"], *extras["mcp"], *extras["research"]]}
    assert wanted <= pinned, wanted - pinned
    assert set(LIBRARIES) <= wanted  # the tournament's checks read the versions of these


def test_verify_needs_nothing_from_this_computer(monkeypatch, tmp_path):
    """On a stranger's computer there are no licensed prices in the home folder."""
    for name in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(tmp_path))
    for name in [n for n in os.environ if n.startswith("FINSIGHT_")]:
        monkeypatch.delenv(name)
    assert [r["check"] + ": " + r["said"] for r in verify.verify() if not r["passed"]] == []
    assert not list(tmp_path.iterdir())


def test_a_missing_package_is_explained(monkeypatch, capsys):
    monkeypatch.setattr(verify, "verify", lambda: [{"shows": "x", "check": "y", "seconds": 0, "passed": False, "said": "PackageNotFoundError: z"}])
    assert verify.main([]) == 1 and "[research]" in capsys.readouterr().out
