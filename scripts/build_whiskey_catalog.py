#!/usr/bin/env python3
"""Rebuild, validate and publish the local whiskey collection."""
import argparse
import json
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.catalog.build import build_catalog
from src.local_store import DEFAULT_STORE, LocalStore


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--store-dir", type=Path, default=DEFAULT_STORE)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--run-id", default="whiskey-full-multi-v2")
    parser.add_argument("--journal", type=Path)
    parser.add_argument("--labels", type=Path, help="JSON map from sampled review IDs to boolean audit labels")
    parser.add_argument("--compare-report", type=Path, help="Require the same logical hash as this preceding build")
    parser.add_argument("--output", type=Path, default=Path("data/whisky_collection.sqlite"))
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--dry-run", action="store_true", help="Validate and report without publishing the database")
    args = parser.parse_args()
    inputs = [args.archive, args.journal, args.labels, args.compare_report, args.output]
    if (args.report.resolve() in {path.resolve() for path in inputs if path}
            or args.report.resolve().is_relative_to(args.store_dir.resolve())):
        parser.error("Quality report must be separate from the database and source files")
    if args.journal and not args.journal.is_file():
        parser.error("Journal file does not exist")
    if args.report.exists() or not args.report.parent.is_dir():
        parser.error("Use a fresh quality report path in an existing directory")
    try:
        labels = json.loads(args.labels.read_text()) if args.labels else None
        baseline = json.loads(args.compare_report.read_text()) if args.compare_report else None
        result = build_catalog(LocalStore(args.store_dir), args.archive, args.run_id, args.output,
                               journal=args.journal, labels=labels, baseline=baseline, publish=not args.dry_run)
        with args.report.open("x", encoding="utf-8") as handle:
            json.dump(result, handle, indent=2, sort_keys=True)
            handle.write("\n")
        print(json.dumps({key: result[key] for key in (
            "published", "structural_checks_passed", "logical_hash", "tastings", "profiles", "coverage", "precision",
        )}, indent=2, sort_keys=True))
    except (ValueError, OSError, sqlite3.Error) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
