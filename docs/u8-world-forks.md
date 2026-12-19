# U8 · World forks

A world is a frozen point-in-time view: an as-of instant, an information policy, datasets with observation and availability times, the interventions applied to it, and a content hash. `src/world_forks/` builds on the sealed `src/world/market_world.py` without changing it.

## What it adds

- **`ScopedShock`** extends the sealed `ColumnShock` with a scope:
  - `all` applies the shock to every visible row, as the sealed `fork` does. For a price, every return is then unchanged.
  - `last` (the default) applies it only to the latest visible observation (every row sharing that timestamp). A shock whose target values are all missing is refused, because recording it would let a thesis appear to survive it. That is how "NVDA −20%" is meant: a jump.
  - Rows the world cannot see as-of are never touched, and the parent is never mutated.
- **`SCENARIOS`**: four declared what-ifs: Fed funds −50 bp, WTI +30%, NVDA −20%, and NVDA, AMD and TSM −10%. Each is labelled an assumption, not a forecast.
- **`fork_world(parent, name, shocks)`**: a child world, content-addressed (world id = sha256 of its manifest), with `parent_world_id` set, exactly as the sealed fork does.
- **`WorldTree`**: worlds by id, `fork`, `lineage` (fork-of-fork), and `nodes`.
- **`diff_worlds(a, b, tree)`**: the relation (child, descendant, related…) and the interventions that separate the two worlds. With a tree, these are the ordered shocks below the worlds' last common ancestor, so a repeated or reordered shock stays listed. Per dataset column it gives the number of changed visible rows, how many of those went missing or appeared, the first changed row and the largest absolute change (null when no changed row has a finite change, never zero). Values are compared as stored, so the identifiers `0000320193` and `320193` differ. A column held by one world only is listed as such. Without a tree covering both worlds, a non-adjacent relation is `unknown`.
- **`survival(tree, thesis)`**: evaluates a thesis (a function of a world returning ACCEPT, REJECT or ABSTAIN with its metrics) in every world. It survives if no fork changes the root's decision (an ABSTAIN counts as a change); otherwise the flipping worlds are listed. If the root itself abstains, `survives` is null. The demo theses abstain when an input they need is missing.

## Demo artifact (SYNTHETIC)

`scripts/build_world_fork_demo.py` builds `eval/world_forks/demo-tree.json`; `--check` rebuilds it byte for byte.
- **Base world.** Seeded synthetic data (`src/world_forks/demo.py`): GBM prices for NVDA, AMD and TSM, a stepped policy rate, and a random-walk oil price. It holds no market data and makes no market claim, and it is labelled SYNTHETIC everywhere.
- **Tree.** The root has one fork per scenario, plus one fork-of-fork: NVDA −20%, then Fed funds −50 bp.
- **Theses.**
  - `semis_momentum` (ACCEPT when NVDA's 21-session return is positive and above AMD's): ACCEPT at the root. It flips to REJECT in the three forks that cut NVDA, so it is fragile to that assumption.
  - `easing_regime` (ACCEPT when the policy rate is below 3.5% and oil is below its 60-session mean): REJECT at the root and in every fork. The rate cut alone does not move it, because oil stays above its mean.

## API (`backend/routes/world_forks.py`)

Read and simulate only. Nothing is stored, so server state does not grow.
- `GET /world-forks/demo` returns the frozen tree.
- `GET /world-forks/scenarios` returns the declared scenarios.
- `POST /world-forks/demo/fork` takes `{parent_world_id, scenarios[1..4], name?}` and returns the child node, its diff against the parent, and each thesis's decision before and after.
  - Only declared scenario keys are accepted. A free-form `shocks` field is refused with 422.
  - A parent must be one of the frozen demo worlds, so a fork is at most 3 deep.
  - An unknown parent returns 404. A demo artifact that is absent, malformed or does not rebuild returns 503.
  - Forking the root with the same name and scenario rebuilds the frozen node's world id exactly.

## F4 Worlds panel (`frontend-v2/src/forge2/worlds/ForkTreePanel.tsx`)

- `scripts/export_world_fork_view.py` copies the frozen tree into `frontend-v2/src/forge2/worlds/data/demo-tree.<sha16>.json` and writes `worlds-pin.generated.ts`.
- The page refuses any bytes whose length or SHA-256 differ from the pin.
- It shows the fork tree with each world id and its declared shocks, a diff against the parent for any selected fork, and a thesis-survival table across every world.
- Every number is a `<Num>` whose pointer resolves in the pinned file. `verify-num` enforces this on `/worlds`, and also hashes the served file against the pin.
- Screenshots: `docs/screenshots/u8-worlds-forks-1440.png`, `-390.png`.

## Tests (`tests/world_forks`, 41)

- the parent is unchanged and rows after the as-of instant are never shocked;
- `all` scope matches the sealed fork;
- content addressing is deterministic;
- fork-of-fork lineage and diff, including repeated and reordered shocks and sibling branches;
- missing values and one-sided columns count as differences;
- a fork shares no frame with its parent;
- theses abstain on missing inputs;
- survival flags exactly the flipping fork;
- unknown datasets, columns and scopes are rejected;
- the demo rebuilds and its frontend copy matches its pin;
- the API serves the demo, forks only by declared scenarios, answers bad input with 4xx, and keeps no state.

## Not done here

- Forks of real (licensed) worlds. The API forks only the synthetic demo base; forking a real world needs a frozen real world manifest, which v0.2.5 does not export.
- Selecting two arbitrary worlds to diff in the UI. The panel diffs each fork against its parent; `diff_worlds` supports any pair.

## Breaking points (`breaking.py`)

Survival asks whether a thesis holds under the shocks someone thought of. A breaking point asks the reverse: how far must a shock go before the decision changes?

- **One shock** (`breaking_point`): tries a grid of sizes in both directions and refines each change by bisection. It reports the first change, whether the decision changes back further out, and the size in multiples of the column's own one-step volatility. A change that starts and ends between two grid sizes is missed, so the step is reported.
- **Two shocks** (`breaking_map`): evaluates every cell of a grid. It finds theses that hold against each shock alone but break under both.
- **No break** in the range and **nothing decided** (the unshocked thesis abstains) are separate answers, and neither is a number.

In the SYNTHETIC demo, `semis_momentum` breaks if NVDA falls 3.91%, about 1.8 typical daily moves. `easing_regime` says REJECT, and no single shock tried changes that. Two together do: with Fed funds down 0.4 points and oil down 6% it says ACCEPT. That is the nearest cell of a coarse grid (0.1 points by 3%), so a smaller pair between cells can also do it.

The result describes the rule on one world. It says nothing about how likely a shock is. Reverse stress testing is standard for bank losses; applying it to a research claim is the new part here. `scripts/build_world_fork_breaking.py` builds `eval/world_forks/breaking-points.json` (`--check` takes about a minute); `/worlds` shows it.
