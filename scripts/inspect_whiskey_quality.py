#!/usr/bin/env python3
"""Compare archived profiles with the local catalog and sample deduplication cases."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys

from bson.json_util import loads

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.catalog.database import connect
from src.catalog.matching import expression_key
from src.catalog.quality import validate_catalog
from src.durable_identity import digest

_BENCHMARK = (
    ("lagavulin-16", "lagavulin", 16),
    ("ardbeg-10", "ardbeg", 10),
    ("glenfiddich-12", "glenfiddich", 12),
)


def _compare(conn, run_id, previous):
    if previous["run_id"] != run_id:
        raise ValueError("Historical profile report belongs to another run")
    comparisons = {}
    from collections import Counter
    for expression_id, distillery, age in _BENCHMARK:
        previous_units = {
            unit_id
            for profile in previous["profiles"]
            if profile["key"]["distillery"] == distillery and profile["key"]["age"] == age
            and expression_key(profile["key"]["whiskey_name"] + " " + profile["key"]["expression"])
            == expression_key(f"{distillery} {age}")
            for unit_id in profile["review_unit_ids"]
        }
        outcomes = Counter()
        linked_reviews = set()
        for unit_id in previous_units:
            row = conn.execute("""
                SELECT d.reason, d.review_id, a.expression_id
                FROM tasting_unit_disposition d LEFT JOIN review_assignment a USING (review_id)
                WHERE d.run_id = ? AND d.unit_id = ?
            """, (run_id, unit_id)).fetchone()
            if row is None:
                outcomes["not_staged"] += 1
            elif not row["review_id"]:
                outcomes[row["reason"]] += 1
            else:
                linked_reviews.add(row["review_id"])
                outcomes["assigned_to_target" if row["expression_id"] == expression_id else "linked_other"] += 1
        current_count = conn.execute("""
            SELECT count(*) FROM review_assignment a JOIN active_tasting r USING (review_id)
            WHERE r.run_id = ? AND a.expression_id = ?
        """, (run_id, expression_id)).fetchone()[0]
        comparisons[expression_id] = {
            "historical_units": len(previous_units), "linked_distinct_tastings": len(linked_reviews),
            "current_assignments": current_count, "historical_unit_outcomes": dict(outcomes),
        }
    return comparisons


def _dedup_samples(conn, run_id, seed):
    collapsed = [dict(row) for row in conn.execute("""
        SELECT d.review_id, count(*) AS unit_count, u.product_label, p.permalink
        FROM tasting_unit_disposition d JOIN active_tasting r USING (review_id)
        JOIN extraction_unit u ON u.unit_id = r.selected_unit_id
        JOIN source_content c ON c.content_id = r.content_id JOIN source_post p USING (post_id)
        WHERE d.run_id = ? GROUP BY d.review_id HAVING count(*) > 1
    """, (run_id,))]
    retained = [dict(row) for row in conn.execute("""
        SELECT c.content_id, count(*) AS tasting_count, p.permalink
        FROM active_tasting r JOIN source_content c USING (content_id) JOIN source_post p USING (post_id)
        WHERE r.run_id = ? GROUP BY c.content_id HAVING count(*) > 1
    """, (run_id,))]
    return {
        "collapsed_groups": len(collapsed),
        "collapsed_sample": sorted(collapsed, key=lambda row: digest([seed, row["review_id"]]))[:10],
        "retained_comparison_posts": len(retained),
        "retained_sample": sorted(retained, key=lambda row: digest([seed, row["content_id"]]))[:10],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=Path("data/whisky_collection.sqlite"))
    parser.add_argument("--run-id", default="whiskey-full-multi-v2")
    parser.add_argument("--historical-profile", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--labels", type=Path)
    args = parser.parse_args()
    try:
        labels = json.loads(args.labels.read_text()) if args.labels else None
        previous = json.loads(args.historical_profile.read_text(encoding="utf-8"))
        with closing(connect(args.database, read_only=True)) as conn:
            report = validate_catalog(conn, args.run_id, labels=labels)
            for sample in report["precision_sample"]:
                source = conn.execute(
                    "SELECT title, text FROM source_content WHERE content_id = ?", (sample["content_id"],)
                ).fetchone()
                sample["title"] = source["title"]
                sample["verified_sections"] = [
                    source["text"][span["start"]:span["end"]] for span in loads(sample["sections"])
                ]
            report["benchmarks"] = _compare(conn, args.run_id, previous)
            report["deduplication"] = _dedup_samples(conn, args.run_id, report["precision_sample_seed"])
        with args.output.open("x", encoding="utf-8") as output:
            json.dump(report, output, indent=2, sort_keys=True)
            output.write("\n")
    except (ValueError, OSError, sqlite3.Error) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
