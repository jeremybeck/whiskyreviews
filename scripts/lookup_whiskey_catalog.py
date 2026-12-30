#!/usr/bin/env python3
"""Show approved expression reviews and evidence from the local collection."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.catalog.database import connect
from src.catalog.lookup import lookup_expression, lookup_provisional


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("expression")
    parser.add_argument("--database", type=Path, default=Path("data/whisky_collection.sqlite"))
    parser.add_argument("--run-id", default="whiskey-full-multi-v2")
    parser.add_argument("--provisional", action="store_true", help="Match an exact unassigned extracted label")
    args = parser.parse_args()
    try:
        with closing(connect(args.database, read_only=True)) as conn:
            lookup = lookup_provisional if args.provisional else lookup_expression
            print(json.dumps(lookup(conn, args.run_id, args.expression), indent=2, sort_keys=True))
    except (ValueError, sqlite3.Error, OSError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
