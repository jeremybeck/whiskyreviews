#!/usr/bin/env python3
"""Review assignments supported by an exact product heading in the captured text."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.catalog.curation import discover_heading_expressions, propose_heading_assignments
from src.catalog.database import connect
from src.catalog.releases import propose_batch_releases


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=Path("data/whisky_collection.sqlite"))
    parser.add_argument("--run-id", default="whiskey-full-multi-v2")
    parser.add_argument("--output", type=Path, required=True)
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--discover", type=int, help="Rank up to this many potential new expressions")
    options.add_argument("--batches", action="store_true", help="Preview explicitly named batch releases")
    args = parser.parse_args()
    try:
        with closing(connect(args.database, read_only=True)) as conn:
            if args.batches:
                report = propose_batch_releases(conn, args.run_id)
            elif args.discover is not None:
                report = discover_heading_expressions(conn, args.run_id, limit=args.discover)
            else:
                report = propose_heading_assignments(conn, args.run_id)
        with args.output.open("x", encoding="utf-8") as handle:
            json.dump(report, handle, indent=2, sort_keys=True)
            handle.write("\n")
    except (OSError, sqlite3.Error, ValueError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
