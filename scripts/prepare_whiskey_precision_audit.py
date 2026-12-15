#!/usr/bin/env python3
"""Export blind tasting evidence for an independent product identity audit."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys

from bson.json_util import loads

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.catalog.database import connect
from src.catalog.quality import _precision, _sample


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=Path("data/whisky_collection.sqlite"))
    parser.add_argument("--run-id", default="whiskey-full-multi-v2")
    parser.add_argument("--seed", default="whiskey-catalog-v1")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        with closing(connect(args.database, read_only=True)) as conn:
            if not conn.execute("SELECT 1 FROM extraction_run WHERE run_id = ?", (args.run_id,)).fetchone():
                raise ValueError(f"Unknown staged run {args.run_id!r}")
            sample = _sample(conn, args.run_id, args.seed, 200)
            reviews = []
            for item in sample:
                source = conn.execute(
                    "SELECT title, locator, text FROM source_content WHERE content_id = ?",
                    (item["content_id"],),
                ).fetchone()
                reviews.append({
                    "review_id": item["review_id"],
                    "source_url": item["permalink"],
                    "locator": source["locator"],
                    "source_post_title": None if source["locator"] == "snapshot:first-comment" else source["title"],
                    "verified_sections": [source["text"][span["start"]:span["end"]]
                                          for span in loads(item["sections"])],
                    "observed_expression": None,
                })
            packet = {"run_id": args.run_id, "seed": args.seed, "sample_hash": _precision(sample, {})["sample_hash"],
                      "reviews": reviews}
        with args.output.open("x", encoding="utf-8") as handle:
            json.dump(packet, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
    except (ValueError, OSError, sqlite3.Error) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
