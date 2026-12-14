#!/usr/bin/env python3
"""Export a ranked local queue of unresolved tasting groups."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.catalog.database import connect
from src.catalog.pending import pending_tastings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=Path("data/whisky_collection.sqlite"))
    parser.add_argument("--run-id", default="whiskey-full-multi-v2")
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        with closing(connect(args.database, read_only=True)) as conn:
            report = pending_tastings(conn, args.run_id, limit=args.limit)
        with args.output.open("x", encoding="utf-8") as output:
            json.dump(report, output, indent=2, sort_keys=True)
            output.write("\n")
    except (ValueError, OSError, sqlite3.Error) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
