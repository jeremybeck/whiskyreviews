#!/usr/bin/env python3
"""Compare tasting-only Structured Outputs with selective Decisions on a saved sample."""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.run_whiskey_pipeline import database, openai_client
from src.durable_identity import now
from src.shadow_pipeline import source_from_submission
from src.tasting_cost_comparison import CACHE_VERSION, VERSION, markdown, selective, structured, summarize


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sample-run", default="durable-pilot-v2-20261026")
    parser.add_argument("--run-id")
    parser.add_argument("--shared-context-cache", action="store_true", help="Use a cacheable ontology prefix and compact Decisions questions")
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument("--max-reviews", type=int, help="Process at most this many unfinished reviews; resume with the same run ID")
    parser.add_argument("--model", default="gpt-6-luna")
    parser.add_argument("--workers", type=int, default=4, help="Maximum simultaneous reviews (default: 4)")
    parser.add_argument("--report-only", action="store_true")
    parser.add_argument("--output", type=Path, default=ROOT / "data")
    args = parser.parse_args()
    args.run_id = args.run_id or ("tasting-cost-comparison-cached-v1" if args.shared_context_cache else "tasting-cost-comparison-v2")
    version = CACHE_VERSION if args.shared_context_cache else VERSION
    if args.limit < 1 or args.workers < 1 or (args.max_reviews is not None and args.max_reviews < 1):
        parser.error("limits must be positive")
    if args.model != "gpt-6-luna":
        parser.error("the comparison currently has pricing and Decisions support for gpt-6-luna only")
    db = database()
    run = db.tasting_cost_comparison_runs.find_one({"run_id": args.run_id})
    if run and args.report_only and run["version"] in (VERSION, CACHE_VERSION):
        version = run["version"]
    if not run:
        if args.report_only:
            raise ValueError("Unknown run ID")
        source = db.extraction_runs.find_one({"run_id": args.sample_run})
        if not source:
            raise ValueError(f"Unknown sample run: {args.sample_run}")
        run = {"run_id": args.run_id, "sample_run": args.sample_run, "review_ids": source["review_ids"][:args.limit],
               "model": args.model, "version": version, "created_at": now()}
        db.tasting_cost_comparison_runs.create_index("run_id", unique=True)
        db.tasting_cost_comparisons.create_index([("run_id", 1), ("review_id", 1), ("method", 1), ("version", 1)], unique=True)
        db.tasting_cost_comparison_runs.insert_one(run)
    if run["model"] != args.model or run["version"] != version:
        raise ValueError("Existing run has different model or version; use a new run ID")
    if not args.report_only:
        pending = []
        for rid in run["review_ids"]:
            prior = list(db.tasting_cost_comparisons.find({"run_id": args.run_id, "review_id": rid, "version": version}))
            if {x["method"] for x in prior if x.get("finished")} == {"structured", "selective_decisions"}:
                continue
            if args.max_reviews is not None and len(pending) >= args.max_reviews:
                break
            doc = db.submissions.find_one({"_id": rid})
            source = source_from_submission(doc) if doc else None
            if not source:
                print(f"{rid}: source unavailable", file=sys.stderr)
                continue
            pending.append((rid, source.review_text))
        client = openai_client() if pending else None
        def process(item):
            rid, text = item
            try:
                so = structured(db, client, args.run_id, rid, text, args.model, version=version)
                decision = selective(db, client, args.run_id, rid, text, args.model, shared_context_cache=args.shared_context_cache)
                return f"{rid}: structured={so['status']}; decisions={decision['status']}; families={len(decision.get('admitted_families', []))}"
            except Exception as exc:
                return f"{rid}: {type(exc).__name__}: {exc}"
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
            futures = [pool.submit(process, item) for item in pending]
            for number, future in enumerate(concurrent.futures.as_completed(futures), start=1):
                print(f"[{number}/{len(pending)}] {future.result()}", flush=True)
    rows = list(db.tasting_cost_comparisons.find({"run_id": args.run_id, "version": version}))
    report = summarize(rows, run["review_ids"])
    report["run_id"] = args.run_id
    report["sample_run"] = run["sample_run"]
    for example in report["examples"]:
        doc = db.submissions.find_one({"_id": example["review_id"]}) or {}
        example["title"] = doc.get("title")
        example["review_excerpt"] = str(doc.get("selftext") or doc.get("first_comment") or "")[:500]
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / f"{args.run_id}.json").write_text(json.dumps(report, indent=2, default=str) + "\n")
    (args.output / f"{args.run_id}.md").write_text(markdown(report))
    print(json.dumps({"run_id": args.run_id, "methods": report["methods"], "comparison": report["comparison"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
