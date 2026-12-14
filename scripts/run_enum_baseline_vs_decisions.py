#!/usr/bin/env python3
"""Run enum-constrained Structured Outputs baseline and Decisions hybrid side by side.

Writes only these shadow collections in ``reddit_reviews``:
  - parsed_reviews_legacy_enum_shadow
  - parsed_reviews_decision_shadow

Neither legacy ``parsed_reviews`` nor ``whiskies`` is modified.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote_plus

import certifi
from pymongo import MongoClient
from pymongo.errors import PyMongoError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.decision_extraction import HybridWhiskeyExtractor
from src.legacy_structured_extraction import LegacyEnumStructuredExtractor
from src.shadow_evaluation import audit_strata, compare_records, summarize_method_metrics
from src.shadow_pipeline import source_from_submission


def required(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


def mongodb_uri() -> str:
    return (f"mongodb+srv://{quote_plus(required('whiskeydb_admin'))}:"
            f"{quote_plus(required('whiskeydb_pwd'))}@{required('whiskeydb_url')}/"
            "?retryWrites=true&w=majority&appName=WhiskeyRecommender")


def parse_thresholds(values: list[str]) -> dict[str, float]:
    parsed: dict[str, float] = {}
    for value in values:
        try:
            field, threshold = value.split("=", 1)
            parsed[field] = float(threshold)
        except ValueError as error:
            raise argparse.ArgumentTypeError("Thresholds must use FIELD=NUMBER") from error
    return parsed


def persist_pair(source_collection, baseline_collection, decision_collection, *, baseline, hybrid,
                 limit: int | None, run_id: str) -> dict[str, int]:
    stats: Counter[str] = Counter()
    for document in source_collection.find():
        if limit is not None and stats["seen"] >= limit:
            break
        stats["seen"] += 1
        source = source_from_submission(document)
        if source is None:
            stats["skipped"] += 1
            continue
        # Both calls receive the identical source record, providing a fair
        # review-level comparison without altering legacy records.
        baseline_record = baseline.extract(source)
        decision_record = hybrid.extract(source)
        for collection, record in ((baseline_collection, baseline_record), (decision_collection, decision_record)):
            payload = record.model_dump(mode="json")
            payload["run_id"] = run_id
            collection.replace_one({"_id": source.uuid}, {"_id": source.uuid, **payload}, upsert=True)
        stats["written"] += 1
    return dict(stats)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=10, help="Reviews to process (default: 10).")
    parser.add_argument("--full", action="store_true", help="Process every source review.")
    parser.add_argument("--report-only", action="store_true", help="Report an existing --run-id without API calls.")
    parser.add_argument("--run-id", help="Identifier stored on both shadow outputs. Defaults to a UTC timestamp.")
    parser.add_argument("--threshold", action="append", default=[], metavar="FIELD=VALUE")
    parser.add_argument("--report", type=Path, default=ROOT / "data" / "enum_baseline_vs_decisions_report.json")
    args = parser.parse_args()
    if args.full:
        args.limit = None
    elif args.limit < 1:
        parser.error("--limit must be at least 1")
    if args.report_only and not args.run_id:
        parser.error("--report-only requires --run-id")
    run_id = args.run_id or datetime.now(timezone.utc).strftime("enum-ab-%Y%m%dT%H%M%SZ")
    thresholds = {field: 0.0 for field in (
        "whiskey_type", "whiskey_country_of_origin", "is_blend", "distillery_region"
    )}
    thresholds.update(parse_thresholds(args.threshold))

    try:
        client = MongoClient(mongodb_uri(), tls=True, tlsCAFile=certifi.where(), serverSelectionTimeoutMS=20_000)
        client.admin.command("ping")
        database = client["reddit_reviews"]
        baseline_collection = database["parsed_reviews_legacy_enum_shadow"]
        decision_collection = database["parsed_reviews_decision_shadow"]
        if args.report_only:
            stats = {"seen": 0, "written": 0, "skipped": 0}
        else:
            stats = persist_pair(
                database["submissions"], baseline_collection, decision_collection,
                baseline=LegacyEnumStructuredExtractor(),
                hybrid=HybridWhiskeyExtractor(thresholds=thresholds),
                limit=args.limit, run_id=run_id,
            )
        baseline_rows = list(baseline_collection.find({"run_id": run_id}))
        decision_rows = list(decision_collection.find({"run_id": run_id}))
        report = {
            "run": {"run_id": run_id, "limit": args.limit, "thresholds": thresholds, "stats": stats},
            "records": {"enum_structured_baseline": len(baseline_rows), "decisions_hybrid": len(decision_rows)},
            "enum_baseline_vs_decisions": compare_records(baseline_rows, decision_rows),
            "method_metrics": {
                "enum_structured_baseline": summarize_method_metrics(baseline_rows)["structured_outputs"],
                "decisions_hybrid": summarize_method_metrics(decision_rows),
            },
            "decision_audit_candidate_ids": {
                name: [str(row["_id"]) for row in rows] for name, rows in audit_strata(decision_rows).items()
            },
        }
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, indent=2, default=str) + "\n")
        print(json.dumps(report["run"], indent=2))
        print(json.dumps(report["records"], indent=2))
        print(f"Wrote comparison report: {args.report}")
        print("Shadow collections: reddit_reviews.parsed_reviews_legacy_enum_shadow and reddit_reviews.parsed_reviews_decision_shadow")
        return 0
    except (PyMongoError, RuntimeError) as error:
        print(f"Comparison failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
