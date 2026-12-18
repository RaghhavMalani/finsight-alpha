"""Build the U8 fork-tree demo artifact from a seeded SYNTHETIC base world.

    python scripts/build_world_fork_demo.py           # write eval/world_forks/demo-tree.json
    python scripts/build_world_fork_demo.py --check   # rebuild and compare bytes

The base world is synthetic (seeded GBM prices, a stepped policy rate, an oil series) and is
labelled so everywhere. Only derived facts are written: world ids, interventions, diffs and
thesis decisions with their metrics. It exists to show the fork mechanism, not a market claim.
"""

from __future__ import annotations

import argparse
import json
import sys
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.world_forks import SCENARIOS, WorldTree, diff_worlds, survival  # noqa: E402
from src.world_forks.demo import AS_OF, SEED, THESES, base_world  # noqa: E402

OUT = ROOT / "eval/world_forks/demo-tree.json"


def build() -> bytes:
    tree = WorldTree()
    root = tree.add_root(base_world())
    forks = {key: tree.fork(root, SCENARIOS[key].label, scenarios=[key]) for key in SCENARIOS}
    nested = tree.fork(forks["nvda_down_20"], "NVDA -20%, then Fed funds -50 bp", scenarios=["fed_cut_50bp"])
    diffs = []
    for wid, w in tree.worlds.items():
        if w.parent_world_id is not None:
            diffs.append(diff_worlds(tree.worlds[w.parent_world_id], w, tree))
    body = {
        "schema": "world-fork-demo/1",
        "label": "SYNTHETIC",
        "note": ("A seeded synthetic base world that demonstrates forking, diffing and thesis survival. "
                 "No market data and no market claim."),
        "generator": {"script": "scripts/build_world_fork_demo.py", "seed": SEED, "as_of": AS_OF},
        "scenarios": {k: {"label": s.label, "note": s.note, "shocks": [x.to_dict() for x in s.shocks]}
                      for k, s in SCENARIOS.items()},
        "root": root,
        "n_forks": len(tree.worlds) - 1,
        "nested_example": nested,
        "nodes": tree.nodes(),
        "diffs": diffs,
        "theses": {name: {"rule": fn.__doc__.strip(), **survival(tree, fn)} for name, fn in THESES.items()},
    }
    raw = json.dumps(body, indent=1, sort_keys=True).encode()
    body["body_sha256"] = sha256(raw).hexdigest()
    return (json.dumps(body, indent=1, sort_keys=True) + "\n").encode()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    data = build()
    if args.check:
        same = OUT.read_bytes().replace(b"\r\n", b"\n") == data
        print("world-fork demo " + ("rebuilds byte-identically" if same else "DIFFERS"))
        return 0 if same else 1
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_bytes(data)
    print(f"wrote {OUT.relative_to(ROOT)} ({len(data)} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
