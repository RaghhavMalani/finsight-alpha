"""Capture and seal D0.5 inputs. Computes hashes and session counts only, no statistics.

  python scripts/seal_dynamics_d05_inputs.py --capture        # licensed sources -> user data dir
  python scripts/seal_dynamics_d05_inputs.py --write-manifest # eval/dynamics_d05/input-manifest.json
  python scripts/seal_dynamics_d05_inputs.py --local-only     # yfinance SPY/QQQ/IWM/^NSEI, LOCAL-ONLY
  python scripts/seal_dynamics_d05_inputs.py --check          # verify bytes against the manifest
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.dynamics_d05 import data  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--capture", action="store_true")
    parser.add_argument("--write-manifest", action="store_true")
    parser.add_argument("--local-only", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    root = data.data_root()
    if args.capture:
        for key, meta in data.capture_published(root).items():
            print("captured", key, meta["sha256"], meta["captured_at"])
    if args.write_manifest:
        manifest = data.build_manifest(root)
        data.verify_manifest(manifest)
        data.MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
        data.MANIFEST_PATH.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print("manifest", manifest["manifest_sha256"])
    if args.local_only:
        index = data.capture_local_only(root)
        print(index["badge"])
        for sid, entry in index["files"].items():
            print("  local-only", sid, entry["ticker"], entry["sha256"])
    if args.check:
        manifest = data.load_manifest()
        for record in manifest["published"]:
            series = data.load_published(record["series_id"], manifest, root)
            print("ok", record["series_id"], series.dates[0], series.dates[-1], len(series.dates))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
