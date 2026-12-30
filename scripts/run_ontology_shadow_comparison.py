#!/usr/bin/env python3
"""Run the ontology-constrained metadata pipeline in shadow mode.

It reads `reddit_reviews.submissions`, writes only the dedicated shadow
collections, and writes a local comparison report. It never changes legacy
`parsed_reviews` or `whiskies` documents.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from urllib.parse import quote_plus

import certifi
from pymongo import MongoClient
from pymongo.errors import PyMongoError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.decision_extraction import HybridWhiskeyExtractor
from src.shadow_evaluation import audit_strata, compare_records, summarize_method_metrics
from src.shadow_pipeline import run_shadow_pipeline


def required(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


def mongodb_uri() -> str:
    return (
        f"mongodb+srv://{quote_plus(required('whiskeydb_admin'))}:"
        f"{quote_plus(required('whiskeydb_pwd'))}@{required('whiskeydb_url')}/"
        "?retryWrites=true&w=majority&appName=WhiskeyRecommender"
    )


def thresholds(values: list[str]) -> dict[str, float]:
    parsed: dict[str, float] = {}
    for value in values:
        try:
            field, threshold = value.split("=", 1)
            parsed[field] = float(threshold)
        except ValueError as error:
            raise argparse.ArgumentTypeError("Thresholds must use FIELD=NUMBER, e.g. whiskey_type=0.8") from error
    return parsed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=10, help="Reviews to process; default: 10. Use --full for all reviews.")
    parser.add_argument("--full", action="store_true", help="Process every source review.")
    parser.add_argument("--report-only", action="store_true", help="Regenerate the report from existing shadow records without API calls.")
    parser.add_argument("--threshold", action="append", default=[], metavar="FIELD=VALUE",
                        help="Decision confidence threshold; repeat for multiple fields.")
    parser.add_argument("--report", type=Path, default=ROOT / "data" / "ontology_shadow_report.json")
    args = parser.parse_args()
    if args.report_only and args.full:
        parser.error("--report-only cannot be combined with --full")
    if args.full:
        args.limit = None
    elif args.limit < 1:
        parser.error("--limit must be at least 1")

    # 0.0 records all initial classifications, including the conditional region
    # decision. Later audited runs should pass explicit calibrated thresholds.
    configured_thresholds = {field: 0.0 for field in (
        "whiskey_type", "whiskey_country_of_origin", "is_blend", "distillery_region"
    )}
    configured_thresholds.update(thresholds(args.threshold))

    try:
        client = MongoClient(mongodb_uri(), tls=True, tlsCAFile=certifi.where(), serverSelectionTimeoutMS=20_000)
        client.admin.command("ping")
        database = client["reddit_reviews"]
        if args.report_only:
            stats = {"seen": 0, "written": 0, "whiskies_written": 0}
        else:
            extractor = HybridWhiskeyExtractor(thresholds=configured_thresholds)
            stats = run_shadow_pipeline(
                source_collection=database["submissions"],
                review_shadow_collection=database["parsed_reviews_decision_shadow"],
                whiskey_shadow_collection=database["whiskies_decision_shadow"],
                extractor=extractor,
                limit=args.limit,
            )
        shadow_records = list(database["parsed_reviews_decision_shadow"].find())
        legacy_records = list(database["parsed_reviews"].find())
        strata = audit_strata(shadow_records)
        report = {
            "run": {"limit": args.limit, "thresholds": configured_thresholds, "stats": stats},
            "comparison": compare_records(legacy_records, shadow_records),
            "method_metrics": summarize_method_metrics(shadow_records),
            "audit_candidate_ids": {name: [str(row["_id"]) for row in rows] for name, rows in strata.items()},
        }
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, indent=2, default=str) + "\n")
        print(json.dumps(report["run"], indent=2))
        print(f"\nWrote comparison report: {args.report}")
        print("Shadow collections: reddit_reviews.parsed_reviews_decision_shadow and reddit_reviews.whiskies_decision_shadow")
        return 0
    except (PyMongoError, RuntimeError) as error:
        print(f"Shadow comparison failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
