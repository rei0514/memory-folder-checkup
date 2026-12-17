"""Command line entry point. Read-only: prints a report, writes nothing."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from . import __version__
from .core import check, render_markdown


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="memory-folder-checkup",
        description="Read-only health check for AI agent memory files "
                    "(MEMORY.md indexes, topic files, daily logs). "
                    "Reads locally only; sends nothing, rewrites nothing.")
    parser.add_argument("path", nargs="?", default=".",
                        help="memory directory (or single .md file); default: .")
    parser.add_argument("--format", choices=("md", "json"), default="md")
    parser.add_argument("--index-line-limit", type=int, default=200,
                        help="warn when MEMORY.md exceeds this many lines (default 200)")
    parser.add_argument("--stale-days", type=int, default=180,
                        help="report dates older than this many days (default 180)")
    parser.add_argument("--today", default=None,
                        help="reference date YYYY-MM-DD (default: today)")
    parser.add_argument("--version", action="version",
                        version=f"memory-folder-checkup {__version__}")
    args = parser.parse_args(argv)

    root = Path(args.path)
    if not root.exists():
        print(f"error: path does not exist: {root}", file=sys.stderr)
        return 2
    today = date.fromisoformat(args.today) if args.today else None
    report = check(root, index_line_limit=args.index_line_limit,
                   stale_days=args.stale_days, today=today)
    if args.format == "json":
        print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
    else:
        print(render_markdown(report))
    return 1 if any(f.severity == "error" for f in report.findings) else 0


if __name__ == "__main__":
    raise SystemExit(main())
