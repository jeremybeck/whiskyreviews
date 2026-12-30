#!/usr/bin/env python3
"""Find expression evidence supported by both a source span and the archived catalog."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.catalog.database import connect
from src.catalog.legacy_curation import preview_legacy_expansion, select_legacy_actions
from src.local_store import DEFAULT_STORE, LocalStore


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=Path("data/whisky_collection.sqlite"))
    parser.add_argument("--run-id", default="whiskey-full-multi-v2")
    parser.add_argument("--store-dir", type=Path, default=DEFAULT_STORE)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--reviewed-labels", type=Path, help="Output actions for this explicit label list")
    args = parser.parse_args()
    try:
        store = LocalStore(args.store_dir)
        with closing(connect(args.database, read_only=True)) as conn:
            report = preview_legacy_expansion(conn, args.run_id, store.records("canonical_whiskeys"))
        if args.reviewed_labels:
            labels = json.loads(args.reviewed_labels.read_text(encoding="utf-8"))
            report = select_legacy_actions(report, labels)
        with args.output.open("x", encoding="utf-8") as handle:
            json.dump(report, handle, indent=2, sort_keys=True)
            handle.write("\n")
    except (ValueError, OSError, TypeError, sqlite3.Error) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
