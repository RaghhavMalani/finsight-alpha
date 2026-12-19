"""The ten Forge tools as plain functions on one in-memory session.

Nothing here writes a file, calls a model, places an order or opens a network connection. No tool
runs code from the caller: an experiment is a declared rule over declared columns. The session's
worlds and trial ledger live in memory and end with the process.
"""

from __future__ import annotations

import json
import math
import re
from hashlib import sha256
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd
from scipy.stats import chi2

from src.eval.canonical import canonical_sha256
from src.verifier_network import Claim, LedgerRegistry, VerifierNetwork
from src.world.market_world import MarketWorld
from src.world_forks.demo import THESES, base_world
from src.world_forks.forks import SCENARIOS, ScopedShock, Thesis, ThesisResult, WorldTree, survival

from .linter import lint

ROOT = Path(__file__).resolve().parents[2]
VIEW_DIR = ROOT / "frontend-v2" / "src" / "dynamics05" / "data"
D051_REPORT = ROOT / "eval" / "dynamics_d051" / "report.json"
RUNS = ROOT / "data" / "exports" / "forge_v0_2_5_real_baseline" / "episodes.jsonl"

MAX_WORLDS, MAX_DATASETS, MAX_ROWS = 64, 12, 20_000
MAX_COLUMNS, MAX_CELLS = 32, 400_000
MAX_OBS, MAX_EVENTS, MAX_TRIALS = 20_000, 1_000, 500
MAX_EFFECT = 0.5  # standard deviations per period; above this "too small to matter" would cover any real effect
EVENTS_PER_PARAMETER = 10
FAMILY = "mcp-session"
_OPS = {"<": np.less, "<=": np.less_equal, ">": np.greater, ">=": np.greater_equal}


class ForgeError(ValueError):
    """A request the server refuses, with the reason."""


def clean(value: Any) -> Any:
    """JSON-safe copy. A number that is not finite becomes null, never zero."""
    if isinstance(value, Mapping):
        return {str(k): clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, np.ndarray)):
        return [clean(v) for v in value]
    if isinstance(value, (bool, np.bool_)):
        return bool(value)
    if isinstance(value, (int, np.integer)):
        return int(value)
    if isinstance(value, (float, np.floating)):
        return float(value) if math.isfinite(value) else None
    return value if value is None or isinstance(value, str) else str(value)


def _numbers(name: str, values: Any, minimum: int) -> np.ndarray:
    try:
        a = np.asarray(values, dtype=np.float64)
    except (TypeError, ValueError):
        raise ForgeError(f"{name} must be a list of numbers") from None
    if a.ndim != 1 or not minimum <= len(a) <= MAX_OBS:
        raise ForgeError(f"{name} needs {minimum} to {MAX_OBS} numbers")
    if not np.isfinite(a).all():
        raise ForgeError(f"{name} has a missing or infinite value; drop or fill it yourself and say so")
    return a


def _whole(name: str, value: Any, low: int, high: int) -> int:
    if type(value) is not int or not low <= value <= high:
        raise ForgeError(f"{name} must be an integer from {low} to {high}")
    return value


_TIME = re.compile(r"\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}.*)?")  # a whole date, then perhaps a clock time


def _frame(name: str, rows: Any) -> pd.DataFrame:
    """The caller's rows with both time columns in one ISO form, oldest first."""
    if not re.fullmatch(r"[A-Za-z][\w.-]{0,63}", name):
        raise ForgeError(f"dataset name {name!r} must be letters, digits, dot, dash or underscore, starting with a letter")
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_ROWS or not all(isinstance(r, Mapping) for r in rows):
        raise ForgeError(f"dataset {name!r} needs 1 to {MAX_ROWS} rows, each an object")
    columns: set[Any] = set()
    for r in rows:  # counted before a table is built, since each new name widens every row
        columns.update(r)
        if len(columns) > MAX_COLUMNS:
            raise ForgeError(f"dataset {name!r} has more than {MAX_COLUMNS} columns")
    frame = pd.DataFrame(rows)
    times = ["observed_at", "available_from"]
    lacking = set(times) - set(frame.columns)
    if lacking:
        raise ForgeError(f"dataset {name!r} lacks {sorted(lacking)}: without them, later knowledge could leak in")
    for c in times:
        # A bare number has no unit, and a value that cannot be read is an error, not a hidden row.
        if not all(isinstance(v, str) and _TIME.fullmatch(v) for v in frame[c]):
            raise ForgeError(f"dataset {name!r}: every {c} must be ISO 8601 text with a full date, such as 2025-01-31T16:00:00Z")
        if not frame[c].str[:4].astype(int).between(1700, 2200).all():  # pandas versions differ on how far dates may go
            raise ForgeError(f"dataset {name!r}: {c} holds a year outside 1700 to 2200")
        bare = frame[c].str.len() == 10
        try:
            t = pd.to_datetime(frame[c], utc=True, format="ISO8601")
            if c == "available_from":  # published some time that day: known for sure only once it ends
                t = t.where(~bare, t + pd.Timedelta(days=1) - pd.Timedelta(microseconds=1))
            text = t.dt.ceil("us").dt.strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        except (ValueError, OverflowError):
            raise ForgeError(f"dataset {name!r}: {c} holds a value that is not an ISO 8601 time") from None
        if t.isna().any():
            raise ForgeError(f"dataset {name!r}: {c} holds an empty time")
        frame[c] = text
    if frame.duplicated(times).any():
        raise ForgeError(f"dataset {name!r} has two rows with the same observed_at and available_from; give each series its own column")
    return frame.sort_values(times, kind="stable", ignore_index=True)


def load_d05_view() -> dict[str, Any]:
    """The pinned D0.5 view. Its file name carries the first 16 characters of its own SHA-256."""
    found = sorted(VIEW_DIR.glob("d05-view.*.json"))
    if len(found) != 1:
        raise ForgeError("the frozen D0.5 view is missing or ambiguous in this checkout")
    raw = found[0].read_bytes()
    if sha256(raw).hexdigest()[:16] != found[0].name.split(".")[1]:
        raise ForgeError("the D0.5 view does not match its pinned hash")
    return json.loads(raw)


def rule_thesis(rules: Sequence[Mapping[str, Any]]) -> Thesis:
    """ACCEPT when every rule holds, REJECT when one fails, ABSTAIN when an input is missing."""
    if not 1 <= len(rules) <= 8:
        raise ForgeError("an experiment needs 1 to 8 rules")
    parsed = []
    for r in rules:
        unknown = set(r) - {"dataset", "column", "stat", "window", "op", "value"}
        if unknown or {"dataset", "column", "op", "value"} - set(r):
            raise ForgeError("a rule needs dataset, column, op and value, and may add stat and window")
        stat, value = r.get("stat", "last"), r["value"]
        if stat not in {"last", "mean", "return", "vs_mean"}:
            raise ForgeError("stat must be last, mean, return or vs_mean")
        if r["op"] not in _OPS:
            raise ForgeError(f"op must be one of {sorted(_OPS)}")
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ForgeError("value must be a finite number")
        if stat != "last" and "window" not in r:
            raise ForgeError(f"stat {stat} needs a window")
        window = _whole("window", r.get("window", 1), 1, 2000)
        parsed.append((r["dataset"], r["column"], stat, window, r["op"], float(value)))

    def thesis(world: MarketWorld) -> ThesisResult:
        metrics: dict[str, float] = {}
        failed = []
        for i, (dataset, column, stat, window, op, value) in enumerate(parsed, start=1):
            frame = world.data(dataset)
            if column not in frame.columns:
                raise ForgeError(f"dataset {dataset!r} has no column {column!r}")
            # One value per time: a revision replaces what it revises, as far as it was known.
            frame = frame.drop_duplicates(world._bindings[dataset].observed_at, keep="last")  # noqa: SLF001
            need = {"last": 1, "return": window + 1}.get(stat, window)
            x = pd.to_numeric(frame[column], errors="coerce").to_numpy(dtype=float)[-need:]
            if len(x) < need or not np.isfinite(x).all():
                return ThesisResult("ABSTAIN", metrics, f"rule {i}: {dataset}.{column} lacks {need} visible finite value(s)")
            base = float(x[0] if stat == "return" else x.mean())
            if stat in {"return", "vs_mean"} and base == 0:
                return ThesisResult("ABSTAIN", metrics, f"rule {i}: the base of the ratio is zero")
            m = float(x[-1]) if stat == "last" else base if stat == "mean" else float(x[-1]) / base - 1
            metrics[f"{i}: {stat} of {dataset}.{column}" + ("" if stat == "last" else f" over {window}")] = m
            if not _OPS[op](m, value):
                failed.append(i)
        return ThesisResult("REJECT" if failed else "ACCEPT", metrics,
                            f"rule(s) {failed} fail" if failed else "every rule holds")

    return thesis


# The log-parameter search range inside src/dynamics/hawkes_identifiability.py, which is sealed.
_MU, _ALPHA, _BETA = (-7.0, 4.0), (-8.0, 1.4), (-2.3, 2.3)


def at_bound(fit: Mapping[str, Any]) -> bool:
    """Whether a fitted parameter stopped at the edge of the optimiser's search."""
    values = [(v, _MU) for v in fit["baseline"]] + [(v, _ALPHA) for row in fit["alpha"] for v in row] + [(fit["beta"], _BETA)]
    return any(min(abs(math.log(v) - edge) for edge in limits) < 0.01 for v, limits in values)


class ForgeSession:
    def __init__(self) -> None:
        self.trees: dict[str, WorldTree] = {}  # root id -> tree
        self.synthetic: set[str] = set()
        self.registry = LedgerRegistry()
        self.findings: dict[str, float | None] = {}  # each with the smallest effect it was first sent with

    # -- worlds ---------------------------------------------------------------------------------
    def _tree(self, world_id: str) -> WorldTree:
        for tree in self.trees.values():
            if world_id in tree.worlds:
                return tree
        raise ForgeError(f"unknown world {str(world_id)[:16]!r}; freeze one first")

    def _room(self) -> None:
        if sum(len(t.worlds) for t in self.trees.values()) >= MAX_WORLDS:
            raise ForgeError(f"this session already holds {MAX_WORLDS} worlds")

    def _label(self, tree: WorldTree) -> str:
        return "SYNTHETIC" if tree.root_id in self.synthetic else "CALLER_SUPPLIED"

    def freeze_world(self, as_of: str | None = None, datasets: Mapping[str, Any] | None = None, *,
                     name: str = "frozen", seed: int = 0) -> dict[str, Any]:
        self._room()
        if datasets is None:
            if as_of is not None:
                raise ForgeError("the demo world has its own as_of; give datasets to choose one")
            world = base_world()
        else:
            if as_of is None:
                raise ForgeError("as_of is required with datasets")
            if not 1 <= len(datasets) <= MAX_DATASETS:
                raise ForgeError(f"give 1 to {MAX_DATASETS} datasets")
            if not isinstance(as_of, str) or not _TIME.fullmatch(as_of):
                raise ForgeError("as_of must be ISO 8601 text with a full date")
            world = MarketWorld(as_of=as_of, seed=seed, name=name)
            frames = {key: _frame(key, rows) for key, rows in datasets.items()}
            if sum(f.size for f in frames.values()) > MAX_CELLS:
                raise ForgeError(f"at most {MAX_CELLS:,} values in one world")
            for key, frame in frames.items():
                world = world.with_dataset(key, frame)
        wid = world.world_id
        if not any(wid in t.worlds for t in self.trees.values()):
            tree = WorldTree()
            tree.add_root(world)
            self.trees[wid] = tree
        if datasets is None:
            self.synthetic.add(wid)
        hidden = {d: len(world._bindings[d].frame) - len(world.data(d)) for d in world.datasets}  # noqa: SLF001
        return clean({"world_id": wid, "label": self._label(self._tree(wid)), **world.manifest(), "hidden_rows": hidden})

    def fork_world(self, world_id: str, name: str, *, scenarios: Sequence[str] = (),
                   shocks: Sequence[Mapping[str, Any]] = ()) -> dict[str, Any]:
        tree = self._tree(world_id)
        self._room()
        unknown = [s for s in scenarios if s not in SCENARIOS]
        if unknown:
            raise ForgeError(f"unknown scenario(s) {unknown}; known: {sorted(SCENARIOS)}")
        needed = {"dataset", "column", "operation", "value"}
        if any(needed - set(s) or set(s) - needed - {"scope"} for s in shocks):
            raise ForgeError("a shock needs dataset, column, operation and value, and may add scope")
        child = tree.fork(world_id, name, scenarios=scenarios, shocks=[ScopedShock(**s) for s in shocks])
        return clean({**tree.node(child), "label": self._label(tree), "lineage": tree.lineage(child)})

    def run_experiment(self, world_id: str, *, thesis: str | None = None,
                       rules: Sequence[Mapping[str, Any]] | None = None) -> dict[str, Any]:
        """Evaluate one declared decision rule in every world of the tree that holds ``world_id``."""
        tree = self._tree(world_id)
        if (thesis is None) == (rules is None):
            raise ForgeError("give either a named thesis or rules")
        if thesis is not None and thesis not in THESES:
            raise ForgeError(f"unknown thesis {thesis!r}; known: {sorted(THESES)}")
        out = survival(tree, THESES[thesis] if thesis is not None else rule_thesis(rules or ()))
        return clean({"label": self._label(tree), "root_id": tree.root_id, "this_world": out["worlds"][world_id], **out,
                      "survives": out["survives"] if len(tree.worlds) > 1 else None,  # nothing was tried against it
                      "n_worlds": len(tree.worlds),
                      "note": "Survival covers the forks in this tree only. It is not evidence about a market."})

    # -- findings -------------------------------------------------------------------------------
    def verify_finding(self, hypothesis: str, *, returns: Sequence[float] | None = None,
                       model_losses: Sequence[float] | None = None,
                       baseline_losses: Mapping[str, Sequence[float]] | None = None, horizon: int = 1,
                       smallest_effect: float | None = None) -> dict[str, Any]:
        """Grade a finding from its data. The server computes every statistic and counts every finding."""
        if not isinstance(hypothesis, str) or not 1 <= len(hypothesis.strip()) <= 400:
            raise ForgeError("hypothesis must be 1 to 400 characters")
        _whole("horizon", horizon, 1, 250)
        if (returns is None) == (model_losses is None) or (returns is not None and baseline_losses):
            raise ForgeError("give either returns, or model_losses with baseline_losses")
        if len(self.findings) >= MAX_TRIALS:
            raise ForgeError(f"this session already graded {MAX_TRIALS} findings")
        base: dict[str, np.ndarray] = {}
        if returns is not None:
            x = _numbers("returns", returns, 30)
        else:
            x = _numbers("model_losses", model_losses, 30)
            if not baseline_losses or len(baseline_losses) > 8:
                raise ForgeError("model_losses need 1 to 8 named baseline_losses")
            base = {k: _numbers(f"baseline {k!r}", v, 30) for k, v in baseline_losses.items()}
            if any(len(b) != len(x) for b in base.values()):
                raise ForgeError("every baseline needs the same origins as the model")
        if not x.std() > 0 or any(not (x - b).std() > 0 for b in base.values()):
            raise ForgeError("the data have no variation to test")
        if smallest_effect is not None and (isinstance(smallest_effect, bool) or not isinstance(smallest_effect, (int, float))
                                            or not 0 < smallest_effect <= MAX_EFFECT):
            raise ForgeError(f"smallest_effect is in standard deviations per period, above 0 and at most {MAX_EFFECT}")
        kind = "returns" if returns is not None else "losses"
        key = canonical_sha256([" ".join(hypothesis.split()).lower(), kind, horizon, sha256(x.tobytes()).hexdigest(),
                                {k: sha256(b.tobytes()).hexdigest() for k, b in base.items()}])[:16]
        if self.findings.setdefault(key, smallest_effect) != smallest_effect:
            raise ForgeError(f"this finding was first graded with smallest_effect {self.findings[key]}; it cannot be changed afterwards")
        if self.registry.get(key) is None:  # one closed ledger per finding, all in one family
            ledger = self.registry.open(key, FAMILY, loss_horizon=horizon, smallest_effect=smallest_effect)
            for name, b in base.items():
                ledger.record_baseline(name, b)
            ledger.record(key, **{kind: x})
            ledger.close()
        report = VerifierNetwork(self.registry).run(Claim(key, "mcp-client", key, statement=hypothesis)).to_dict()
        return clean({"label": "CALLER_SUPPLIED", **report, "hypothesis": hypothesis, "n_obs": len(x), "findings_counted": len(self.findings),
                      "note": "Graded on the numbers sent here. The words of the hypothesis are not checked against them. "
                              "The count covers findings sent in this session. Trials run elsewhere are unknown here and "
                              "would make the correction stricter."})

    # -- frozen records -------------------------------------------------------------------------
    def replay_run(self, trajectory_hash: str | None = None) -> dict[str, Any]:
        """Recheck a recorded v0.2.5 agent run against its hashes and return its steps."""
        rows = [json.loads(line) for line in RUNS.read_text(encoding="utf-8").splitlines() if line.strip()]
        if trajectory_hash is None:
            return clean({"label": "CONSTRUCTED", "runs": [{"trajectory_hash": r["run"]["trajectory_hash"], "task_id": r["task_id"],
                                    "seed": r["seed"], "completed": r["run"]["completed"],
                                    "verdict": (r["run"]["decision"] or {}).get("verdict")} for r in rows]})
        row = next((r for r in rows if r["run"]["trajectory_hash"] == trajectory_hash), None)
        if row is None:
            raise ForgeError("no recorded run has that trajectory_hash; call without one to list them")
        run = row["run"]
        checks = {
            "record_hash": canonical_sha256({k: v for k, v in row.items() if k != "record_hash"}) == row["record_hash"],
            "trajectory_hash": canonical_sha256({k: v for k, v in run.items() if k != "trajectory_hash"}) == trajectory_hash,
            "action_results": all(canonical_sha256(a["result"]) == a["result_hash"] for a in run["actions"]),
        }
        return clean({"label": "CONSTRUCTED", "trajectory_hash": trajectory_hash, "task_id": row["task_id"], "seed": row["seed"],
                      "model": run["model_identity"]["model"], "checks": checks, "intact": all(checks.values()),
                      "steps": [{k: a[k] for k in ("sequence", "tool", "arguments", "status", "result", "result_hash")}
                                for a in run["actions"]],
                      "decision": run["decision"], "failure_reason": run["failure_reason"],
                      "verification": row["verification"],
                      "note": "The experiment results in these tasks were written by hand to test the agent. They are not "
                              "backtests and say nothing about a market. The run was rechecked against its own hashes. The model was not run again."})

    def tournament(self) -> dict[str, Any]:
        """The frozen D0.5 scoreboard, with its labels first."""
        v = load_d05_view()
        d051 = json.loads(D051_REPORT.read_text(encoding="utf-8"))
        rows = ("config", "family", "qlike", "n", "in_mcs", "mcs_p", "calibration", "coverage",
                "beats_benchmark_folds", "folds")
        head = ("label", "benchmark", "spa_p", "spa_p_holm", "benchmark_mcs_p_holm")
        return clean({
            **{k: v[k] for k in ("version", "status", "near_threshold", "local_only_replication", "claim_flags")},
            **{k: v["scoreboard"][k] for k in ("general", "general_rule")},
            "series": {sid: {**{k: s[k] for k in head}, "rows": [{k: r.get(k) for k in rows} for r in s["rows"]]}
                       for sid, s in v["scoreboard"]["series"].items()},
            "d051": {k: d051[k] for k in ("version", "status", "verdicts", "general", "decisive_family", "forking_paths")},
            "export_sha256": v["export_sha256"]})

    def lint_claim(self, text: str) -> dict[str, Any]:
        v = load_d05_view()
        return clean({**lint(text, v), "record": {"version": v["version"], "export_sha256": v["export_sha256"]}})

    def provenance(self, ref: str = "dynamics-d0.5") -> dict[str, Any]:
        """D0.5's evidence files rechecked on disk, or a world's manifest and lineage."""
        if ref == "dynamics-d0.5":
            v = load_d05_view()
            ev, files = v["evidence"], []
            for path, recorded in ev["files"].items():
                f = ROOT / path
                found = sha256(f.read_bytes().replace(b"\r\n", b"\n")).hexdigest() if f.is_file() else None
                files.append({"path": path, "recorded": recorded, "found": found, "matches": found == recorded})
            return clean({"ref": ref, "files": files, "all_match": all(f["matches"] for f in files),
                          **{k: ev[k] for k in ("hash_rule", "freeze_sha256", "verifier")}, "generator": v["generator"]})
        tree = self._tree(ref)
        world = tree.worlds[ref]
        return clean({"ref": ref, "label": self._label(tree), "matches": world.world_id == ref,
                      "manifest": world.manifest(), "lineage": tree.lineage(ref)})

    # -- engines --------------------------------------------------------------------------------
    def fit_hawkes(self, events: Sequence[Sequence[float]], horizon: float) -> dict[str, Any]:
        from src.dynamics.hawkes_identifiability import fit_exponential_hawkes

        if not 1 <= len(events) <= 3:
            raise ForgeError("give one to three event streams")
        if isinstance(horizon, bool) or not isinstance(horizon, (int, float)) or not math.isfinite(horizon) or horizon <= 0:
            raise ForgeError("horizon must be a positive number")
        streams = [_numbers(f"stream {i}", s, 2) for i, s in enumerate(events, start=1)]
        if sum(map(len, streams)) > MAX_EVENTS:
            raise ForgeError(f"at most {MAX_EVENTS} events in total")
        for i, s in enumerate(streams, start=1):
            if (np.diff(s) <= 0).any() or s[0] < 0 or s[-1] > horizon:
                raise ForgeError(f"stream {i} must hold strictly increasing times from 0 to the horizon")
        fit = fit_exponential_hawkes([s.tolist() for s in streams], horizon=float(horizon))
        fit.pop("log_parameter_covariance", None)
        size = fit["identifiability"]
        plain = sum(len(s) * (math.log(len(s) / horizon) - 1) for s in streams)  # constant-rate log-likelihood
        excited = 2 * (fit["log_likelihood"] - plain) > chi2.ppf(0.95, len(streams) ** 2 + 1)
        why = [text for bad, text in (
            (not fit["optimizer"]["success"], "the optimiser did not converge"),
            (not size["locally_identifiable"], "the parameters are not locally identifiable"),
            (size["event_count"] < EVENTS_PER_PARAMETER * size["parameter_count"],
             f"{size['event_count']} events are too few for {size['parameter_count']} parameters"),
            (not excited, "a process with no self-excitation explains the events about as well"),
            (at_bound(fit), "a parameter sits on the edge of the range searched"),
        ) if bad]
        return clean({**fit, "usable": not why, "not_usable_because": why,
                      "note": "Branching is self-excitation inside this model, not cause." if not why else
                              "Do not read these parameters as estimates."})

    def propagate_event(self, event: Mapping[str, Any], as_of: str, max_paths: int = 20) -> dict[str, Any]:
        from src.geo.graph.graph import load_graph, propagate

        _whole("max_paths", max_paths, 1, 200)
        if not isinstance(event, Mapping) or "time" not in event:
            raise ForgeError("an event needs kind, lat, lon and time")
        return clean(propagate(load_graph(), dict(event), as_of=as_of, max_paths=max_paths))
