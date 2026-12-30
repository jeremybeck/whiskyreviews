#!/usr/bin/env python3
"""Run a paired structured/hybrid tasting-ontology shadow pilot.

The script never modifies parsed_reviews. It writes versioned review results to
two dedicated shadow collections and emits JSON plus Markdown reports.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote_plus
from uuid import uuid4

import certifi
from pymongo import MongoClient
from pymongo.errors import PyMongoError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.decision_extraction import HybridWhiskeyExtractor
from src.legacy_structured_extraction import LegacyEnumStructuredExtractor
from src.shadow_pipeline import aggregate_shadow_whiskies, source_from_submission
from src.tasting_evaluation import build_report, markdown_examples_report, markdown_report
from src.whiskey_structures import ShadowReviewRecord
from src.whiskey_tasting_ontology import CONCEPTS, ONTOLOGY_VERSION, FlavorFamily

STRUCTURED_COLLECTION = "parsed_reviews_tasting_structured_shadow"
HYBRID_COLLECTION = "parsed_reviews_tasting_hybrid_shadow"
HYBRID_WHISKEY_COLLECTION = "whiskies_tasting_hybrid_shadow"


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


def parse_thresholds(values: list[str]) -> dict[str, float]:
    result: dict[str, float] = {}
    for value in values:
        try:
            field, number = value.split("=", 1)
            result[field] = float(number)
        except ValueError as error:
            raise argparse.ArgumentTypeError("Use FIELD=NUMBER, for example whiskey_type=0.8") from error
        if not 0 <= result[field] <= 1:
            raise argparse.ArgumentTypeError(f"Threshold for {field} must be between 0 and 1")
    return result


def _family_terms() -> dict[FlavorFamily, set[str]]:
    terms: dict[FlavorFamily, set[str]] = defaultdict(set)
    for concept in CONCEPTS.values():
        if concept.family is None:
            continue
        terms[concept.family].add(concept.label.lower())
        terms[concept.family].update(alias.lower() for alias in concept.aliases)
        for source_terms in concept.source_terms.values():
            terms[concept.family].update(term.split(">")[-1].strip().lower() for term in source_terms)
    return terms


def stratified_sample(submissions: list[dict], legacy: list[dict], limit: int) -> tuple[list[dict], dict[str, int]]:
    """Greedily cover ontology families and legacy whiskey types, then fill deterministically."""
    legacy_by_id = {str(row.get("uuid") or row.get("source", {}).get("uuid") or row.get("_id")): row for row in legacy}
    family_terms = _family_terms()
    candidates = []
    for document in sorted(submissions, key=lambda row: str(row.get("_id"))):
        source = source_from_submission(document)
        if source is None:
            continue
        prior = legacy_by_id.get(source.uuid, {})
        metadata = prior.get("metadata", prior)
        legacy_tags = metadata.get("nose_tags", []) + metadata.get("palette_tags", []) + metadata.get("finish_tags", [])
        haystack = " ".join([source.title or "", source.review_text, *map(str, legacy_tags)]).lower()
        families = {family for family, terms in family_terms.items() if any(term and term in haystack for term in terms)}
        whiskey_type = str(metadata.get("whiskey_type") or "unknown")
        candidates.append((document, families, whiskey_type))

    selected: list[dict] = []
    selected_ids: set[str] = set()
    family_counts: Counter[str] = Counter()
    type_counts: Counter[str] = Counter()
    # Repeated rounds distribute scarce slots across families instead of exhausting one bucket.
    for _ in range(max(1, limit)):
        advanced = False
        for family in FlavorFamily:
            for document, families, whiskey_type in candidates:
                identifier = str(document["_id"])
                if family in families and identifier not in selected_ids:
                    selected.append(document)
                    selected_ids.add(identifier)
                    family_counts[family.value] += 1
                    type_counts[whiskey_type] += 1
                    advanced = True
                    break
            if len(selected) >= limit:
                break
        if len(selected) >= limit or not advanced:
            break
    # Prefer underrepresented whiskey types while filling remaining capacity.
    if len(selected) < limit:
        for document, families, whiskey_type in sorted(candidates, key=lambda item: (type_counts[item[2]], str(item[0]["_id"]))):
            identifier = str(document["_id"])
            if identifier in selected_ids:
                continue
            selected.append(document)
            selected_ids.add(identifier)
            type_counts[whiskey_type] += 1
            for family in families:
                family_counts[family.value] += 1
            if len(selected) >= limit:
                break
    return selected, {family.value: family_counts[family.value] for family in FlavorFamily}


def _persist(collection: object, run_id: str, record: object) -> None:
    payload = record.model_dump(mode="json")
    source_id = payload["source"]["uuid"]
    document_id = f"{run_id}:{source_id}"
    collection.replace_one({"_id": document_id}, {"_id": document_id, "run_id": run_id, **payload}, upsert=True)


def _persist_whiskey_profiles(database: object, run_id: str, hybrid_rows: list[dict]) -> int:
    records = [
        ShadowReviewRecord.model_validate({key: value for key, value in row.items() if key not in ("_id", "run_id")})
        for row in hybrid_rows
    ]
    count = 0
    for aggregate in aggregate_shadow_whiskies(records):
        aggregate_id = f"{run_id}:{aggregate['_id']}"
        database[HYBRID_WHISKEY_COLLECTION].replace_one(
            {"_id": aggregate_id}, {**aggregate, "_id": aggregate_id, "run_id": run_id}, upsert=True,
        )
        count += 1
    return count


def run_pilot(database: object, *, run_id: str, limit: int, thresholds: dict[str, float],
              family_threshold: float) -> dict[str, object]:
    submissions = list(database["submissions"].find())
    legacy = list(database["parsed_reviews"].find())
    sample, strata = stratified_sample(submissions, legacy, limit)
    structured_extractor = LegacyEnumStructuredExtractor(model="gpt-6-luna")
    hybrid_extractor = HybridWhiskeyExtractor(
        decision_model="gpt-6-luna", structured_model="gpt-6-luna",
        thresholds=thresholds, family_threshold=family_threshold,
    )
    stats: Counter[str] = Counter(sampled=len(sample))
    errors = []
    for index, document in enumerate(sample, start=1):
        source = source_from_submission(document)
        if source is None:  # guarded during sampling
            continue
        try:
            structured = structured_extractor.extract(source)
            _persist(database[STRUCTURED_COLLECTION], run_id, structured)
            stats["structured_written"] += 1
            hybrid = hybrid_extractor.extract(source)
            _persist(database[HYBRID_COLLECTION], run_id, hybrid)
            stats["hybrid_written"] += 1
            print(f"[{index}/{len(sample)}] {source.uuid}")
        except Exception as error:  # preserve completed results and identify the failed review/stage
            stats["errors"] += 1
            errors.append({"review_id": source.uuid, "error": f"{type(error).__name__}: {error}"})
            print(f"[{index}/{len(sample)}] ERROR {source.uuid}: {error}", file=sys.stderr)
    return {"stats": dict(stats), "stratification_family_candidates": strata, "errors": errors}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=100, help="Number of paired reviews (default: 100)")
    parser.add_argument("--run-id", help="Run identifier; generated for a new run and required to target an old run")
    parser.add_argument("--report-only", action="store_true", help="Read one existing run and make reports without API calls")
    parser.add_argument("--family-threshold", type=float, default=0.50)
    parser.add_argument("--threshold", action="append", default=[], metavar="FIELD=VALUE")
    parser.add_argument("--json-report", type=Path, default=ROOT / "data" / "tasting_ontology_pilot_report.json")
    parser.add_argument("--markdown-report", type=Path, default=ROOT / "data" / "tasting_ontology_pilot_report.md")
    parser.add_argument("--examples-report", type=Path, default=ROOT / "data" / "tasting_ontology_examples.md")
    parser.add_argument("--example-count", type=int, default=12, help="Examples in the qualitative Markdown report (default: 12)")
    args = parser.parse_args()
    if args.limit < 1:
        parser.error("--limit must be at least 1")
    if args.example_count < 1:
        parser.error("--example-count must be at least 1")
    if not 0 <= args.family_threshold <= 1:
        parser.error("--family-threshold must be between 0 and 1")
    if args.report_only and not args.run_id:
        parser.error("--report-only requires --run-id")
    try:
        configured = {field: 0.0 for field in ("whiskey_type", "whiskey_country_of_origin", "is_blend", "distillery_region")}
        configured.update(parse_thresholds(args.threshold))
        run_id = args.run_id or f"tasting-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{uuid4().hex[:8]}"
        client = MongoClient(mongodb_uri(), tls=True, tlsCAFile=certifi.where(), serverSelectionTimeoutMS=20_000)
        client.admin.command("ping")
        database = client["reddit_reviews"]
        run_details: dict[str, object] = {}
        if not args.report_only:
            run_details = run_pilot(database, run_id=run_id, limit=args.limit, thresholds=configured,
                                    family_threshold=args.family_threshold)
        structured = list(database[STRUCTURED_COLLECTION].find({"run_id": run_id}))
        hybrid = list(database[HYBRID_COLLECTION].find({"run_id": run_id}))
        whiskey_count = _persist_whiskey_profiles(database, run_id, hybrid)
        if run_details:
            run_details.setdefault("stats", {})["hybrid_whiskies_written"] = whiskey_count
        run = {
            "run_id": run_id, "ontology_version": ONTOLOGY_VERSION, "limit": args.limit,
            "family_threshold": args.family_threshold, "ontology_thresholds": configured,
            "structured_model": "gpt-6-luna", "decision_model": "gpt-6-luna", **run_details,
        }
        report = build_report(structured, hybrid, run)
        whiskey_profiles = list(database[HYBRID_WHISKEY_COLLECTION].find({"run_id": run_id}))
        report["whiskey_family_evidence_profiles"] = [
            {
                "whiskey_id": str(row["_id"]), "whiskey_name": row.get("whiskey_name"),
                "age": row.get("age"), "review_count": row.get("provenance", {}).get("review_count", 0),
                "tasting_family_evidence_profile": row.get("tasting_family_evidence_profile", {}),
            }
            for row in whiskey_profiles
        ]
        args.json_report.parent.mkdir(parents=True, exist_ok=True)
        args.markdown_report.parent.mkdir(parents=True, exist_ok=True)
        args.examples_report.parent.mkdir(parents=True, exist_ok=True)
        args.json_report.write_text(json.dumps(report, indent=2, default=str) + "\n")
        args.markdown_report.write_text(markdown_report(report))
        args.examples_report.write_text(markdown_examples_report(
            structured, hybrid, run_id=run_id, maximum=args.example_count,
        ))
        print(json.dumps(run, indent=2, default=str))
        print(f"JSON report: {args.json_report}")
        print(f"Markdown report: {args.markdown_report}")
        print(f"Examples report: {args.examples_report}")
        print(f"Collections: reddit_reviews.{STRUCTURED_COLLECTION}, reddit_reviews.{HYBRID_COLLECTION}, "
              f"reddit_reviews.{HYBRID_WHISKEY_COLLECTION}")
        return 0
    except (PyMongoError, RuntimeError, ValueError) as error:
        print(f"Tasting pilot failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
