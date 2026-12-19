# U11 · The Forge as an MCP server

`src/forge_mcp/` lets any MCP client use the Forge. It reads, simulates and proposes. No tool trades, writes a file, calls a model, opens a network connection or runs code it was sent.

## Connect

```bash
pip install -e ".[mcp]"
claude mcp add forge -- python -m src.forge_mcp.server   # run from the repository root
```

## Ten lines

```python
from src.forge_mcp.tools import ForgeSession

forge = ForgeSession()
world = forge.freeze_world()                                      # seeded SYNTHETIC demo world
fork = forge.fork_world(world["world_id"], "NVDA falls 20%", scenarios=["nvda_down_20"])
result = forge.run_experiment(world["world_id"], thesis="semis_momentum")
print(result["root_decision"], "survives:", result["survives"])   # ACCEPT survives: False
print(forge.provenance(fork["world_id"])["lineage"])              # fork, then root
print(forge.tournament()["status"]["label"])                      # EXPLORATORY
print(forge.lint_claim("GARCH beats persistence in all markets.")["verdict"])  # CONTRADICTED
```

## Tools

The server is named `forge`, so a client shows these as `forge.freeze_world` or similar.

| Tool | Does |
|---|---|
| `freeze_world` | Freezes rows you send, or the demo world, at an as-of time. Every row needs `observed_at` and `available_from` as ISO 8601 text. Rows not yet available are hidden and counted; a time that cannot be read is refused. A later row for the same `observed_at` is a revision and replaces the earlier one from the moment it was available. |
| `fork_world` | Applies declared shocks and returns the new world and its lineage. |
| `run_experiment` | Evaluates a declared rule in a world and all its relatives, and lists the forks that change the decision. |
| `verify_finding` | Grades returns, or losses against baselines, through the U7 verifier network. |
| `replay_run` | Rechecks a recorded agent run against its hashes and returns its steps. The experiment results in these runs are CONSTRUCTED test evidence, not backtests. The model is not run again. |
| `fit_hawkes` | Fits a Hawkes process to one to three event streams, and says when the fit should not be used: too few events, not identifiable, no better than a constant rate, or a parameter at the edge of the search. |
| `tournament` | The frozen D0.5 scoreboard: labels, near-threshold note and replication disagreement first. |
| `propagate_event` | Traces a physical event through the cited graph, using only what was known at the as-of time. |
| `provenance` | Rehashes the evidence files behind D0.5, or shows a world's manifest and lineage. |
| `lint_claim` | Compares a sentence about D0.5 with the frozen record. |

## What keeps it honest

- **`verify_finding` takes data, not conclusions.** The server computes the statistics. Every distinct finding sent in a session counts as a trial, whatever its horizon, so data that pass alone can fail after twenty other tries. The thresholds shrink fast enough to add up to at most 5% however long the session runs, and a verdict already given never changes.
- **Its limit:** the count starts at zero in each session. Trials run elsewhere are unknown, and every answer says so.
- **The smallest effect that matters** is fixed at the first grade and cannot exceed half a standard deviation per period.
- **Labels travel with results.** Worlds are SYNTHETIC or CALLER_SUPPLIED, findings are CALLER_SUPPLIED, replayed runs are CONSTRUCTED. D0.5 stays EXPLORATORY with every claim flag false.
- **Missing is null, never zero.** Series with gaps are refused, not filled.
- **Bounded.** 64 worlds, 500 findings, 20,000 rows and 32 columns per dataset, and 1,000 events per fit. A misspelt argument is an error. Everything lives in memory and ends with the process.

`lint_claim` matches wording, not meaning. CONTRADICTED names the record value it conflicts with. NEEDS_CONTEXT asks for the exploratory label and the near-threshold note. NO_FINDING means that no known misstatement was recognised, not that the sentence is true.
