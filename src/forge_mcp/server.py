"""Serve the Forge tools over MCP (stdio): ``python -m src.forge_mcp.server``."""

from __future__ import annotations

import logging
import sys
from typing import Any

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from .tools import ForgeSession

INSTRUCTIONS = (
    "Forge: point-in-time market worlds, counterfactual forks, independent verifiers and frozen research records. "
    "Tools only read and simulate; none trades, writes a file or calls a model. "
    "Keep every label you are given (EXPLORATORY, SYNTHETIC, near threshold) when you repeat a result. "
    "null means missing, never zero. Run lint_claim on any sentence you write about D0.5."
)
READ = ToolAnnotations(readOnlyHint=True, idempotentHint=True, openWorldHint=False)
SESSION = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False)  # changes session memory only


def build_server(session: ForgeSession | None = None) -> FastMCP:
    forge = session or ForgeSession()
    server = FastMCP("forge", instructions=INSTRUCTIONS)

    @server.tool(annotations=SESSION)
    def freeze_world(as_of: str | None = None, datasets: dict[str, list[dict[str, Any]]] | None = None,
                     name: str = "frozen", seed: int = 0) -> dict[str, Any]:
        """Freeze point-in-time data into a content-addressed world. Each row needs observed_at and
        available_from as ISO 8601 text (UTC unless it says otherwise); rows not yet available at as_of stay hidden. With no arguments it freezes a
        seeded SYNTHETIC demo world (prices NVDA/AMD/TSM, rates fed_funds, commodities wti)."""
        return forge.freeze_world(as_of, datasets, name=name, seed=seed)

    @server.tool(annotations=SESSION)
    def fork_world(world_id: str, name: str, scenarios: list[str] | None = None,
                   shocks: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        """Fork a world with declared shocks; nothing else changes. A shock is {dataset, column,
        operation: add|multiply|replace, value, scope: last|all}; scope last is the latest visible time.
        Scenarios for the demo world: fed_cut_50bp, oil_up_30, nvda_down_20, semis_down_10."""
        return forge.fork_world(world_id, name, scenarios=scenarios or [], shocks=shocks or [])

    @server.tool(annotations=READ)
    def run_experiment(world_id: str, thesis: str | None = None,
                       rules: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        """Evaluate a decision rule in a world and all its relatives, and report which forks change the
        decision. Give a named thesis (semis_momentum, easing_regime) or rules, all of which must hold:
        {dataset, column, stat: last|mean|return|vs_mean (last is the latest observed_at), window, op: < <= > >=, value}."""
        return forge.run_experiment(world_id, thesis=thesis, rules=rules)

    @server.tool(annotations=SESSION)
    def verify_finding(hypothesis: str, returns: list[float] | None = None, model_losses: list[float] | None = None,
                       baseline_losses: dict[str, list[float]] | None = None, horizon: int = 1,
                       smallest_effect: float | None = None) -> dict[str, Any]:
        """Grade a finding from its raw per-period returns, or from per-origin losses against named
        baselines. The server computes the statistics. Every distinct finding sent in this session counts
        as a trial, so trying many makes each one harder to pass. smallest_effect is in standard deviations per period."""
        return forge.verify_finding(hypothesis, returns=returns, model_losses=model_losses,
                                    baseline_losses=baseline_losses, horizon=horizon, smallest_effect=smallest_effect)

    @server.tool(annotations=READ)
    def replay_run(trajectory_hash: str | None = None) -> dict[str, Any]:
        """Recheck a recorded agent run against its hashes and return its steps. The experiment
        results in it are CONSTRUCTED test evidence, not market results. Without a hash, list the runs."""
        return forge.replay_run(trajectory_hash)

    @server.tool(annotations=READ)
    def fit_hawkes(events: list[list[float]], horizon: float) -> dict[str, Any]:
        """Fit an exponential Hawkes process to one to three streams of event times in [0, horizon]."""
        return forge.fit_hawkes(events, horizon)

    @server.tool(annotations=READ)
    def tournament() -> dict[str, Any]:
        """The frozen, EXPLORATORY D0.5 volatility tournament: labels, near-threshold note, replication
        disagreement, then each model's scores."""
        return forge.tournament()

    @server.tool(annotations=READ)
    def propagate_event(event: dict[str, Any], as_of: str, max_paths: int = 20) -> dict[str, Any]:
        """Trace a physical event {kind, lat, lon, time, magnitude?} through sites, companies, customers
        and listings, using only relationships known at as_of."""
        return forge.propagate_event(event, as_of, max_paths)

    @server.tool(annotations=READ)
    def provenance(ref: str = "dynamics-d0.5") -> dict[str, Any]:
        """Recheck on disk the evidence behind dynamics-d0.5, or show a world's manifest and lineage."""
        return forge.provenance(ref)

    @server.tool(annotations=READ)
    def lint_claim(text: str) -> dict[str, Any]:
        """Check a sentence about D0.5 against the frozen record before you publish it."""
        return forge.lint_claim(text)

    # A misspelt argument is refused, not ignored: {"dataset": ...} must not quietly return the demo world.
    for tool in server._tool_manager.list_tools():  # noqa: SLF001
        model = tool.fn_metadata.arg_model
        model.model_config["extra"] = "forbid"
        model.model_rebuild(force=True)
        tool.parameters["additionalProperties"] = False
    return server


def main() -> None:
    # Stdout carries the protocol and nothing else. The project's loggers write there by default.
    logging.basicConfig(stream=sys.stderr, level=logging.WARNING, force=True)
    build_server().run()


if __name__ == "__main__":
    main()
