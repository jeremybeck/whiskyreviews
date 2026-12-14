#!/usr/bin/env python3
"""Copy MongoDB raw response bodies to disk; optionally remove verified Mongo copies."""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pymongo import UpdateOne
from scripts.run_whiskey_pipeline import database
from src.raw_response_archive import archive_root, load_response, write_response


def archive_existing(db, *, apply=False):
    planned = []
    counts = {}
    for name, field, id_field in (("post_extractions", "provider_response", "_id"),
                                   ("request_receipts", "raw_response", "post_extraction_id")):
        count = 0
        cursor = db[name].find({field: {"$type": "object"}}, {field: 1, id_field: 1}).batch_size(100)
        for row in cursor:
            post_id = row[id_field]
            body = row[field]
            reference = write_response(post_id, body)
            if load_response(reference)["body"] != body:
                raise RuntimeError(f"Archive verification failed for {name} {row['_id']}")
            planned.append((name, row["_id"], field, body, reference))
            count += 1
            if count % 250 == 0:
                print(f"Archived and verified {count} {name} responses", flush=True)
        counts[name] = count
    print(f"Verified {sum(counts.values())} MongoDB response fields under {archive_root()}", flush=True)
    if not apply:
        return counts
    # Only remove a response if it still equals the exact verified local copy.
    for name in ("post_extractions", "request_receipts"):
        rows = [item for item in planned if item[0] == name]
        removed = 0
        for start in range(0, len(rows), 50):
            batch = rows[start:start+50]
            operations = [UpdateOne({"_id": identifier, field: body},
                                   {"$set": {"raw_archive": ref}, "$unset": {field: ""}})
                          for _, identifier, field, body, ref in batch]
            result = db[name].bulk_write(operations, ordered=True)
            removed += result.modified_count
            if result.matched_count != len(batch):
                raise RuntimeError(f"A {name} response changed during migration; stopped. Rerun to continue safely.")
            if removed % 250 == 0 or removed == len(rows):
                print(f"Replaced {removed} {name} MongoDB response fields with archive references", flush=True)
        counts[name + "_removed"] = removed
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Remove Mongo copies only after every local response is verified")
    parser.add_argument("--archive-dir", type=Path, help="Archive directory; set WHISKEY_RAW_ARCHIVE_DIR to use this location during extraction")
    args = parser.parse_args()
    if args.archive_dir:
        os.environ["WHISKEY_RAW_ARCHIVE_DIR"] = str(args.archive_dir.resolve())
    print(f"Archive directory: {archive_root()}", flush=True)
    print(archive_existing(database(), apply=args.apply), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
