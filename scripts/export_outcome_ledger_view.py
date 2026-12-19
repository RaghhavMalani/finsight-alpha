"""Copy the Learn view into the frontend as a SHA-pinned static file. Add --check to compare only."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import pinned_view  # noqa: E402

SOURCE = "eval/outcome_ledger/learn-view.json"


def build() -> dict[Path, bytes]:
    raw = (pinned_view.ROOT / SOURCE).read_bytes()
    body = json.loads(raw)
    if body["synthetic_demo"]["label"] != "SYNTHETIC" or body["seed"]["label"] != "EXPLORATORY":
        raise SystemExit("refusing to publish a Learn view without its SYNTHETIC and EXPLORATORY labels")
    return pinned_view.files(raw, script="scripts/export_outcome_ledger_view.py", source=SOURCE, folder="forge2/learn",
                             stem="learn", const="LEARN_PIN", max_bytes=200_000)


if __name__ == "__main__":
    raise SystemExit(pinned_view.main(build(), "Learn view"))
