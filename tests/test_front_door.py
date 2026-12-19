"""The two commands a stranger runs first: ``finsight verify`` and ``finsight grade``."""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from finsight import __main__ as cli
from finsight import verify
from finsight.grade import InputError, grade, read_trials, render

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
    (lambda t: t.assign(c1="x"), "something other than numbers"),
    (lambda t: t.assign(c0=t.c0 * 100 - 5), "loses 100%"),
    (lambda t: t.head(59), "at least 60"),
    (lambda t: t * 0, "ever moves"),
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
    assert "1 of 2 checks passed" in capsys.readouterr().out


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
    for name in ("README.md", "docs/project-history.md", "docs/u17-front-door.md"):
        path = ROOT / name
        for link in re.findall(r"\]\(([^)#]+)(?:#[^)]*)?\)", path.read_text(encoding="utf-8")):
            if not link.startswith("http"):
                assert (path.parent / link).exists(), f"{name}: {link}"


def test_every_dependency_is_pinned():
    pinned = {re.sub(r"[-_.]+", "-", line.split("==")[0]).lower() for line in (ROOT / "constraints.txt").read_text().splitlines()
              if "==" in line}
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8").split("dependencies = [")[1].split("]")[0]
    wanted = {re.split(r"[<>=\[]", n)[0].lower() for n in re.findall(r'"([^"]+)"', text)}
    assert wanted <= pinned, wanted - pinned
