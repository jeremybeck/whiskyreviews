#!/usr/bin/env python3
"""Preview archival labels corroborated by the captured tasting text."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.catalog.archive_curation import preview_archive_assignments
from src.catalog.database import connect


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=Path("data/whisky_collection.sqlite"))
    parser.add_argument("--run-id", default="whiskey-full-multi-v2")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--include-batch-leads", action="store_true",
                        help="List source-backed batch claims separately for manual review")
    args = parser.parse_args()
    try:
        with closing(connect(args.database, read_only=True)) as conn:
            report = preview_archive_assignments(conn, args.run_id, include_batch_leads=args.include_batch_leads)
        with args.output.open("x", encoding="utf-8") as handle:
            json.dump(report, handle, indent=2, sort_keys=True)
            handle.write("\n")
    except (ValueError, OSError, sqlite3.Error) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
