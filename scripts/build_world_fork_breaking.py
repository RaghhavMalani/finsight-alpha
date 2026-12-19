"""Build the breaking-point artifact: how far each declared shock must go before a demo thesis flips.

    python scripts/build_world_fork_breaking.py           # write eval/world_forks/breaking-points.json
    python scripts/build_world_fork_breaking.py --check   # rebuild and compare bytes (about a minute)

Same seeded SYNTHETIC base world as the U8 demo tree. Only decisions and shock sizes are written.
"""

from __future__ import annotations

import argparse
import json
import sys
from hashlib import sha256
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.world_forks.breaking import Axis, breaking_map, breaking_point  # noqa: E402
from src.world_forks.demo import AS_OF, SEED, THESES, base_world  # noqa: E402

OUT = ROOT / "eval/world_forks/breaking-points.json"
STEPS, TOL, GRID = 40, 1e-4, 21
AXES = (
    Axis("nvda", "NVDA", "prices", "NVDA", "multiply", -0.3, 0.3),
    Axis("amd", "AMD", "prices", "AMD", "multiply", -0.3, 0.3),
    Axis("fed_funds", "Fed funds", "rates", "fed_funds", "add", -1.0, 1.0),
    Axis("wti", "WTI oil", "commodities", "wti", "multiply", -0.3, 0.3),
)
MAPS = {"semis_momentum": ("nvda", "amd"), "easing_regime": ("fed_funds", "wti")}


def rounded(value: Any) -> Any:
    """Twelve decimals: enough for every shock size, and stable across platforms."""
    if isinstance(value, dict):
        return {k: rounded(v) for k, v in value.items()}
    if isinstance(value, list):
        return [rounded(v) for v in value]
    return round(value, 12) + 0.0 if isinstance(value, float) else value


def build() -> bytes:
    world = base_world()
    axes = {a.key: a for a in AXES}
    theses = {}
    for name, thesis in THESES.items():
        x, y = MAPS[name]
        theses[name] = {"rule": thesis.__doc__.strip(), "base_decision": thesis(world).decision,
                        "points": [breaking_point(world, thesis, a, steps=STEPS, tol=TOL) for a in AXES],
                        "map": breaking_map(world, thesis, axes[x], axes[y], n=GRID)}
    body = rounded({
        "schema": "world-fork-breaking/1",
        "label": "SYNTHETIC",
        "note": ("How far one declared shock, or two together, must go before a thesis changes its decision. "
                 "A seeded synthetic world: no market data, no market claim, and no statement about how likely a shock is."),
        "generator": {"script": "scripts/build_world_fork_breaking.py", "seed": SEED, "as_of": AS_OF,
                      "steps_per_direction": STEPS, "tolerance": TOL, "grid": GRID},
        "root": world.world_id,
        "axes": {a.key: a.to_dict() for a in AXES},
        "theses": theses,
    })
    body["body_sha256"] = sha256(json.dumps(body, indent=1, sort_keys=True).encode()).hexdigest()
    return (json.dumps(body, indent=1, sort_keys=True) + "\n").encode()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    data = build()
    if args.check:
        same = OUT.read_bytes().replace(b"\r\n", b"\n") == data
        print("breaking points " + ("rebuild byte-identically" if same else "DIFFER"))
        return 0 if same else 1
    OUT.write_bytes(data)
    print(f"wrote {OUT.relative_to(ROOT)} ({len(data)} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
