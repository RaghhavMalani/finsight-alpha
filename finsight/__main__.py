"""``python -m finsight <command>``."""

from __future__ import annotations

import sys

USAGE = """usage: python -m finsight <command>

  verify             check the published results against the files in this repository (offline)
  grade trials.csv   grade a backtest, counting every version that was tried (offline)
  watch live.csv     test a live strategy, and look as often as you like (offline)
  live               start the API, the live feeds and the web app

python -m finsight <command> --help says more."""


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help"):
        print(USAGE)
        return 0
    command, rest = argv[0], argv[1:]
    if command == "verify":
        from finsight.verify import main as run
    elif command == "grade":
        from finsight.grade import main as run
    elif command == "watch":
        from finsight.watch import main as run
    elif command == "live":
        from finsight.live_cli import main as run
    else:
        print(f"unknown command {command!r}\n\n{USAGE}", file=sys.stderr)
        return 2
    return run(rest)


if __name__ == "__main__":
    raise SystemExit(main())
