#!/usr/bin/env python3
"""Export the published read-only catalog for the future app/ consumer."""
import argparse
import json
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.catalog.app_bundle import export_app_bundle


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=Path("data/whisky_collection.sqlite"))
    parser.add_argument("--output", type=Path, required=True, help="New output directory, e.g. data/app_bundle/v1")
    parser.add_argument("--run-id", default="whiskey-full-multi-v2")
    parser.add_argument("--generated-at", help="Fixed timestamp for byte-identical repeat exports")
    parser.add_argument("--previous", type=Path, help="Previous bundle directory; reject lost expression/release IDs")
    args = parser.parse_args()
    try:
        meta = export_app_bundle(args.database, args.output, run_id=args.run_id,
                                 generated_at=args.generated_at, previous=args.previous)
        print(json.dumps(meta, sort_keys=True, indent=2))
    except (ValueError, OSError, sqlite3.Error) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
