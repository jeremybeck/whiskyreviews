#!/usr/bin/env python3
"""Migrate identities and independently build durable sensory evidence."""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from uuid import uuid4

import certifi
from openai import OpenAI
from pymongo import MongoClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.durable_identity import init_indexes, migrate_one, now, resolve, set_identity
from src.durable_models import WhiskeyIdentityFacts, ReviewIdentity
from src.durable_profiles import rebuild_profiles
from src.durable_reporting import markdown, report_run
from src.durable_sensory import attach_question_provenance, extract_sensory, make_questions, question_set
from src.shadow_pipeline import source_from_submission
from scripts.run_tasting_ontology_pilot import mongodb_uri, stratified_sample


def database():
    client = MongoClient(mongodb_uri(), tls=True, tlsCAFile=certifi.where(), serverSelectionTimeoutMS=20_000)
    client.admin.command("ping")
    return client["reddit_reviews"]


def openai_client():
    key = os.environ.get("whiskey_key")
    if not key:
        raise RuntimeError("Missing required environment variable: whiskey_key")
    return OpenAI(api_key=key, max_retries=0)


def documents(db, limit, review_id=None):
    query = {"_id": review_id} if review_id else {}
    cursor = db.submissions.find(query).sort("_id", 1)
    if limit:
        cursor = cursor.limit(limit)
    return cursor


def select_sample(db, limit):
    # Use the existing baseline manifest when available for paired comparison.
    rows = db.parsed_reviews_tasting_structured_shadow.find({"run_id": "tasting-100-pilot-1"}).sort("source.uuid", 1)
    ids = list(dict.fromkeys(row.get("source", {}).get("uuid") for row in rows if row.get("source", {}).get("uuid")))
    chosen = [identifier for identifier in ids if db.submissions.find_one({"_id": identifier}) is not None][:limit]
    if len(chosen) < limit:
        sample, _ = stratified_sample(list(db.submissions.find()), list(db.parsed_reviews.find()), limit)
        chosen = list(dict.fromkeys(chosen + [str(doc["_id"]) for doc in sample]))[:limit]
    return chosen


def write_report(db, run_id, output):
    report = report_run(db, run_id)
    output.mkdir(parents=True, exist_ok=True)
    (output / f"{run_id}.json").write_text(json.dumps(report, indent=2, default=str) + "\n")
    (output / f"{run_id}.md").write_text(markdown(report))
    return report


def pilot(db, *, run_id, limit, max_reviews, model, output):
    init_indexes(db)
    run = db.extraction_runs.find_one({"run_id": run_id})
    if not run:
        run = {"run_id": run_id, "review_ids": select_sample(db, limit), "model": model,
               "question_set": question_set(make_questions(model)), "created_at": now(), "limit": limit}
        db.extraction_runs.insert_one(run)
    if run["model"] != model or run["question_set"] != question_set(make_questions(model)):
        raise ValueError("Run model/question set changed; start a new run ID")
    client = None
    processed = 0
    for identifier in run["review_ids"]:
        doc = db.submissions.find_one({"_id": identifier})
        if not doc:
            print(f"Missing source review {identifier}", file=sys.stderr)
            continue
        source = source_from_submission(doc)
        if source is None:
            continue
        from src.durable_identity import digest
        source_hash = digest({"review_text": source.review_text, "preprocessing": "review-text-v1"})
        complete = db.review_sensory_evidence.find_one({"review_id": identifier, "source_hash": source_hash,
                                                        "model": model, "question_set": run["question_set"], "status": "complete"})
        if complete:
            attach_question_provenance(db, complete, make_questions(model))
            if db.review_identities.find_one({"review_id": identifier}):
                migrate_one(db, doc, apply=True)
            continue
        if max_reviews is not None and processed >= max_reviews:
            break
        if client is None:
            client = openai_client()
        try:
            identity = migrate_one(db, doc, apply=True, client=client, model=model)
            if identity and identity.facts.multiple_products:
                print(f"{identifier}: multiple products; skipped")
                processed += 1
                continue
            evidence = extract_sensory(db, client, identifier, source.review_text, model=model)
            processed += 1
            print(f"[{processed}] {identifier}: identity={identity.status if identity else 'missing'}, sensory={evidence['status']}", flush=True)
        except Exception as exc:
            processed += 1
            print(f"[{processed}] {identifier}: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
    profile_started = time.perf_counter()
    rebuild_profiles(db, model=model, question_set=run["question_set"])
    db.extraction_runs.update_one({"run_id": run_id}, {"$set": {"profile_rebuild_ms": (time.perf_counter() - profile_started) * 1000}})
    report = write_report(db, run_id, output)
    db.extraction_runs.update_one({"run_id": run_id}, {"$set": {"updated_at": now(), "summary": {k: report[k] for k in ("complete_count", "partial_count", "identity_status", "metrics")}}})
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init")
    boot = sub.add_parser("bootstrap-local", help="Copy MongoDB run state to local JSON without writes")
    boot.add_argument("--run-id", default="whiskey-full-multi-v2")
    preview = sub.add_parser("preview", help="Count eligible corpus source reviews without API calls")
    preview.add_argument("--all", action="store_true", required=True)
    corpus = sub.add_parser("run", help="Create and process a Structured Outputs corpus manifest")
    scope = corpus.add_mutually_exclusive_group(required=True)
    scope.add_argument("--all", action="store_true")
    scope.add_argument("--limit", type=int)
    corpus.add_argument("--run-id", required=True)
    corpus.add_argument("--model", default="gpt-6-luna")
    corpus.add_argument("--workers", type=int, default=4)
    corpus.add_argument("--max-cost-usd", type=float)
    corpus.add_argument("--reuse-from-run", help="Reuse previously classified single-product results from a previous run")
    corpus.add_argument("--force-extract", action="store_true", help="Start a fresh extraction revision for this run")
    corpus.add_argument("--ids-file", type=Path, help="JSON array of source post IDs (with --limit)")
    resume = sub.add_parser("resume", help="Resume an existing Structured Outputs corpus run")
    resume.add_argument("--run-id", required=True)
    resume.add_argument("--workers", type=int, default=4)
    resume.add_argument("--max-cost-usd", type=float)
    retry = sub.add_parser("retry-errors", help="Explicitly retry failed Structured Outputs items")
    retry.add_argument("--run-id", required=True)
    retry.add_argument("--error-contains", help="Retry only errors containing this exact text")
    enrich = sub.add_parser("enrich-families", help="Add optional 24 phase-family probabilities")
    enrich.add_argument("--run-id", required=True)
    enrich.add_argument("--model", default="gpt-6-luna")
    for name in ("migrate", "identities", "sensory"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--limit", type=int, default=100)
        cmd.add_argument("--review-id")
        cmd.add_argument("--model", default="gpt-6-luna")
        if name == "migrate":
            cmd.add_argument("--apply", action="store_true")
    queue = sub.add_parser("review-queue")
    queue.add_argument("action", choices=("export", "apply"))
    queue.add_argument("path", type=Path)
    queue.add_argument("--units", action="store_true", help="Work with multi-review identity and attribution cases")
    queue.add_argument("--run-id", help="Limit exported review-unit cases to one run")
    profiles = sub.add_parser("profiles")
    profiles.add_argument("--model", default="gpt-6-luna")
    profiles.add_argument("--question-set")
    profiles.add_argument("--threshold", type=float, default=0.5)
    profiles.add_argument("--run-id", help="Rebuild a Structured Outputs corpus run")
    rep = sub.add_parser("report")
    rep.add_argument("--run-id", required=True)
    rep.add_argument("--output", type=Path, default=ROOT / "data")
    run = sub.add_parser("pilot")
    run.add_argument("--run-id", default=None)
    run.add_argument("--limit", type=int, default=100)
    run.add_argument("--max-reviews", type=int)
    run.add_argument("--model", default="gpt-6-luna")
    run.add_argument("--output", type=Path, default=ROOT / "data")
    for name in ("bootstrap-local", "run", "resume", "retry-errors", "profiles", "report", "review-queue"):
        sub.choices[name].add_argument("--store", choices=("local", "mongo"), default="local")
        sub.choices[name].add_argument("--store-dir", type=Path, default=ROOT / "data" / "local_store")
    args = parser.parse_args()
    if getattr(args, "store", "mongo") == "local":
        from scripts.local_workflow import dispatch
        return dispatch(args, database, openai_client)
    if args.command == "bootstrap-local":
        parser.error("bootstrap-local requires --store local")
    db = database()
    if args.command == "init":
        init_indexes(db)
        from src.corpus_pipeline import init_corpus_indexes
        init_corpus_indexes(db)
        from src.multi_review_pipeline import init_indexes as init_multi_indexes
        init_multi_indexes(db)
        print("Collections and indexes ready.")
    elif args.command == "preview":
        total = eligible = 0
        for document in db.submissions.find({}, {"_id": 1, "selftext": 1, "first_comment": 1}).batch_size(250):
            total += 1
            if source_from_submission(document):
                eligible += 1
        print(json.dumps({"source_documents": total, "eligible_reviews": eligible}, indent=2))
    elif args.command == "retry-errors":
        query = {"run_id": args.run_id, "status": "error"}
        if args.error_contains:
            import re
            query["error"] = {"$regex": re.escape(args.error_contains)}
        result = db.extraction_run_items.update_many(query,
            {"$set": {"status": "pending"}, "$unset": {"lease_owner": "", "lease_until": ""}})
        print(f"Marked {result.modified_count} items pending; resume the run to retry them.")
    elif args.command in ("run", "resume"):
        from src.multi_review_pipeline import create_manifest, init_indexes as init_multi_indexes, run_manifest, VERSION
        init_multi_indexes(db)
        if args.command == "run":
            ids = json.loads(args.ids_file.read_text()) if args.ids_file else None
            if ids is not None and (not isinstance(ids, list) or not all(isinstance(i, str) for i in ids)):
                parser.error("--ids-file must contain a JSON array of review IDs")
            run = create_manifest(db, args.run_id, model=args.model, limit=args.limit, reuse_from_run=args.reuse_from_run, ids=ids, force_extract=args.force_extract)
        else:
            run = db.extraction_runs.find_one({"run_id": args.run_id})
            if not run:
                raise ValueError("Structured run not found")
            if run.get("schema_version") != VERSION:
                raise ValueError("Historical runs cannot be resumed here; create a new run with --reuse-from-run")
            if not run.get("manifest_complete"):
                run = create_manifest(db, args.run_id, model=run["model"], limit=run.get("limit"), reuse_from_run=run.get("reuse_from_run"), ids=run.get("selected_ids"), force_extract=run.get("force_extract", False))
        print(f"Run {args.run_id}: {run['sample_count']} eligible reviews", flush=True)
        print(json.dumps(run_manifest(db, openai_client(), args.run_id, max_cost_usd=args.max_cost_usd, workers=args.workers), indent=2))
    elif args.command == "enrich-families":
        run = db.extraction_runs.find_one({"run_id": args.run_id})
        if run and run.get("schema_version") == "structured-multi-v2":
            from src.multi_review_pipeline import enrich_families as enrich_family_probabilities
        else:
            from src.corpus_pipeline import enrich_family_probabilities
        print(json.dumps(enrich_family_probabilities(db, openai_client(), args.run_id, model=args.model), indent=2))
    elif args.command in ("migrate", "identities"):
        if args.command == "identities":
            client = openai_client()
        else:
            client = None
        result = []
        for doc in documents(db, args.limit, args.review_id):
            record = migrate_one(db, doc, apply=args.command == "identities" or args.apply, client=client, model=args.model)
            if record:
                result.append(record.model_dump(mode="json"))
        print(json.dumps(result, indent=2))
    elif args.command == "review-queue" and args.units:
        if args.action == "export":
            rows = []
            query = {}
            if args.run_id:
                post_ids = db.extraction_run_items.distinct("post_extraction_id", {"run_id": args.run_id})
                query = {"post_extraction_id": {"$in": post_ids}}
            for unit in db.review_units.find(query):
                identity = db.review_unit_identities.find_one({"review_unit_id": unit["_id"]}) or {}
                if unit.get("attribution_status") != "clear" or identity.get("status") != "resolved":
                    uid = unit.pop("_id")
                    identity.pop("_id", None)
                    rows.append({"review_unit_id": uid, "unit": unit, "identity": identity,
                                 "whiskey_id": None, "create_whiskey": False, "confirm_attribution": False,
                                 "source_sections": unit.get("source_sections", [])})
            args.path.write_text(json.dumps(rows, indent=2, default=str) + "\n")
            print(f"Exported {len(rows)} unit cases to {args.path}")
        else:
            from src.durable_identity import signature, normalise
            rows = json.loads(args.path.read_text())
            applied = 0
            for row in rows:
                uid = row["review_unit_id"]
                unit = db.review_units.find_one({"_id": uid})
                prior = db.review_unit_identities.find_one({"review_unit_id": uid})
                if not unit or not prior:
                    raise ValueError(f"Unknown unit {uid}")
                if row.get("confirm_attribution"):
                    from src.multi_review_models import SourceSpan
                    from src.corpus_pipeline import source_digest
                    from src.durable_identity import digest
                    doc = db.submissions.find_one({"_id": unit["source_post_id"]})
                    source = source_from_submission(doc) if doc else None
                    if not source or source_digest(source) != unit["source_hash"]:
                        raise ValueError(f"Source changed for unit {uid}; create a new extraction")
                    spans = [SourceSpan.model_validate(v) for v in row.get("source_sections", [])]
                    if not spans or any(span.end > len(source.review_text) for span in spans):
                        raise ValueError(f"Unit {uid} needs valid source section offsets")
                    for sibling in db.review_units.find({"post_extraction_id": unit["post_extraction_id"], "_id": {"$ne": uid}, "attribution_status": "clear"}):
                        if any(a.start < b["end"] and b["start"] < a.end for a in spans for b in sibling.get("source_sections", [])):
                            raise ValueError(f"Unit {uid} overlaps a clear sibling")
                    db.review_units.update_one({"_id": uid}, {"$set": {"attribution_status": "clear", "source_sections": [x.model_dump(mode="json") for x in spans]},
                        "$push": {"attribution_history": {"at": now(), "previous_status": unit.get("attribution_status"), "previous_sections": unit.get("source_sections"), "reasons": unit.get("review_reasons")}}})
                    db.whiskey_sensory_profiles.update_many({"schema_version": "structured-multi-v2", "evidence_ids": uid}, {"$set": {"stale": True}})
                    applied += 1
                identifier = row.get("whiskey_id")
                facts = WhiskeyIdentityFacts.model_validate(row.get("facts", prior["facts"]))
                if row.get("create_whiskey"):
                    sig = signature(facts)
                    db.canonical_whiskeys.update_one({"signature": sig}, {"$setOnInsert": {"whiskey_id": str(uuid4()), "signature": sig,
                        "facts": facts.model_dump(mode="json"), "aliases": [facts.whiskey_name],
                        "normalized_aliases": [normalise(facts.whiskey_name)], "provenance": [{"collection": "review_units", "document_id": uid}], "history": []}}, upsert=True)
                    identifier = db.canonical_whiskeys.find_one({"signature": sig})["whiskey_id"]
                if identifier:
                    if not db.canonical_whiskeys.find_one({"whiskey_id": identifier}):
                        raise ValueError(f"Unknown whiskey {identifier}")
                    db.review_unit_identities.update_one({"review_unit_id": uid}, {"$set": {"whiskey_id": identifier, "status": "resolved",
                        "reason": None, "method": "manual", "facts": facts.model_dump(mode="json")},
                        "$push": {"history": {"at": now(), "previous_whiskey_id": prior.get("whiskey_id"), "previous_status": prior.get("status"), "previous_facts": prior.get("facts")}}})
                    db.whiskey_sensory_profiles.update_many({"whiskey_id": {"$in": [prior.get("whiskey_id"), identifier]}}, {"$set": {"stale": True}})
                    applied += 1
            print(f"Applied {applied} unit decisions; rebuild profiles to reflect them")
    elif args.command == "review-queue":
        if args.action == "export":
            rows = list(db.review_identities.find({"status": {"$in": ["pending", "stale"]}}, {"_id": 0}))
            args.path.write_text(json.dumps(rows, indent=2, default=str) + "\n")
            print(f"Exported {len(rows)} pending records to {args.path}")
        else:
            rows = json.loads(args.path.read_text())
            applied = 0
            for row in rows:
                existing = db.review_identities.find_one({"review_id": row["review_id"]})
                if not existing:
                    raise ValueError(f"Unknown review {row['review_id']}")
                record = ReviewIdentity.model_validate(existing)
                identifier = row.get("whiskey_id")
                if record.facts.multiple_products and (identifier or row.get("create_whiskey")):
                    raise ValueError(f"Review {record.review_id} contains multiple products and requires segmentation")
                if identifier:
                    canonical = db.canonical_whiskeys.find_one({"whiskey_id": identifier})
                    if not canonical:
                        raise ValueError(f"Unknown whiskey {identifier}")
                    record.whiskey_id, record.status, record.reason, record.method = identifier, "resolved", None, "manual"
                    record.facts = WhiskeyIdentityFacts.model_validate(row.get("facts", record.facts.model_dump(mode="json")))
                    from src.durable_identity import signature, normalise
                    if row.get("correct_whiskey"):
                        corrected = record.facts.model_dump(mode="json")
                        db.canonical_whiskeys.update_one({"whiskey_id": identifier}, {
                            "$set": {"facts": corrected, "signature": signature(record.facts)},
                            "$push": {"history": {"at": now(), "previous_facts": canonical.get("facts"), "method": "manual_correction"}},
                        })
                    if record.facts.whiskey_name:
                        db.canonical_whiskeys.update_one({"whiskey_id": identifier}, {"$addToSet": {
                            "aliases": record.facts.whiskey_name, "normalized_aliases": normalise(record.facts.whiskey_name)}})
                    doc = db.submissions.find_one({"_id": record.review_id})
                    if doc and source_from_submission(doc):
                        from src.durable_identity import source_hash
                        record.source_hash = source_hash(source_from_submission(doc))
                    set_identity(db, record)
                    applied += 1
                elif row.get("create_whiskey"):
                    doc = db.submissions.find_one({"_id": record.review_id})
                    facts = WhiskeyIdentityFacts.model_validate(row.get("facts", record.facts.model_dump(mode="json")))
                    # Explicit manual creation is deliberately separate from the conservative matcher.
                    from src.durable_identity import signature, normalise
                    sig, identifier = signature(facts), str(uuid4())
                    db.canonical_whiskeys.update_one({"signature": sig}, {"$setOnInsert": {"whiskey_id": identifier, "signature": sig, "facts": facts.model_dump(mode="json"), "aliases": [facts.whiskey_name], "normalized_aliases": [normalise(facts.whiskey_name)], "provenance": record.provenance, "history": []}}, upsert=True)
                    record.whiskey_id = db.canonical_whiskeys.find_one({"signature": sig})["whiskey_id"]
                    record.facts = facts
                    record.status, record.reason, record.method = "resolved", None, "manual_create"
                    set_identity(db, record)
                    applied += 1
            print(f"Applied {applied} queue records")
    elif args.command == "sensory":
        client = openai_client()
        for doc in documents(db, args.limit, args.review_id):
            source = source_from_submission(doc)
            if source:
                identity = db.review_identities.find_one({"review_id": source.uuid})
                if identity and identity.get("facts", {}).get("multiple_products"):
                    print(f"{source.uuid}: multiple products; skipped")
                    continue
                row = extract_sensory(db, client, source.uuid, source.review_text, model=args.model)
                print(f"{source.uuid}: {row['status']}", flush=True)
    elif args.command == "profiles":
        if args.run_id:
            run = db.extraction_runs.find_one({"run_id": args.run_id})
            if run and run.get("schema_version") == "structured-multi-v2":
                from src.multi_review_pipeline import rebuild_profiles as rebuild_corpus_profiles
            else:
                from src.corpus_pipeline import rebuild_corpus_profiles
            print(f"Rebuilt {rebuild_corpus_profiles(db, args.run_id)} structured profiles")
        else:
            qset = args.question_set or question_set(make_questions(args.model))
            print(f"Rebuilt {len(rebuild_profiles(db, model=args.model, question_set=qset, threshold=args.threshold))} profiles")
    elif args.command == "report":
        run = db.extraction_runs.find_one({"run_id": args.run_id})
        if run and run.get("schema_version") == "structured-multi-v2":
            from src.multi_review_pipeline import report as multi_report, report_markdown
            report = multi_report(db, args.run_id)
            args.output.mkdir(parents=True, exist_ok=True)
            (args.output / f"{args.run_id}.json").write_text(json.dumps(report, indent=2, default=str) + "\n")
            (args.output / f"{args.run_id}.md").write_text(report_markdown(report))
            print(json.dumps(report, indent=2, default=str))
        elif run and run.get("schema_version") == "structured-corpus-v1":
            from src.corpus_pipeline import corpus_report
            report = corpus_report(db, args.run_id)
            args.output.mkdir(parents=True, exist_ok=True)
            (args.output / f"{args.run_id}.json").write_text(json.dumps(report, indent=2) + "\n")
            (args.output / f"{args.run_id}.md").write_text("# Structured corpus run\n\n```json\n" + json.dumps(report, indent=2) + "\n```\n")
            print(json.dumps(report, indent=2))
        else:
            report = write_report(db, args.run_id, args.output)
            print(json.dumps({key: report[key] for key in ("run_id", "sample_count", "complete_count", "partial_count", "identity_status", "metrics")}, indent=2))
        print(f"Reports: {args.output / (args.run_id + '.json')} and {args.output / (args.run_id + '.md')}")
    elif args.command == "pilot":
        run_id = args.run_id or f"durable-{uuid4().hex[:12]}"
        print(f"Run ID: {run_id}", flush=True)
        report = pilot(db, run_id=run_id, limit=args.limit, max_reviews=args.max_reviews, model=args.model, output=args.output)
        print(json.dumps({k: report[k] for k in ("run_id", "sample_count", "complete_count", "partial_count", "identity_status", "metrics")}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
