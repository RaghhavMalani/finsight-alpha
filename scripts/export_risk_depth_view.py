"""Copy the U14 tail-risk report into the frontend as a SHA-pinned static file. Add --check to compare only."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import pinned_view  # noqa: E402

SOURCE = "eval/risk_depth/report.json"


def build() -> dict[Path, bytes]:
    raw = (pinned_view.ROOT / SOURCE).read_bytes().replace(b"\r\n", b"\n")
    body = json.loads(raw)
    if body["status"] != "EXAMPLE_PORTFOLIO" or any(body["claim_flags"].values()):
        raise SystemExit("refusing to publish a report that is not labelled an example, or that raises a claim flag")
    return pinned_view.files(raw, script="scripts/export_risk_depth_view.py", source=SOURCE, folder="risk-depth",
                             stem="risk-depth", const="RISK_DEPTH_PIN", max_bytes=60_000)


if __name__ == "__main__":
    raise SystemExit(pinned_view.main(build(), "risk depth view"))
