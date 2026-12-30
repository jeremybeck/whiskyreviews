"""Bounded, resumable corpus processing using Structured Outputs."""
from __future__ import annotations

import concurrent.futures
import statistics
import time
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from pymongo import ReturnDocument, UpdateOne

from .corpus_aggregation import aggregate_axes, aggregate_family_probabilities, aggregate_mentions
from .corpus_extraction import EXTRACTOR_VERSION, StructuredRefusalError, extract_structured, extraction_fingerprint
from .corpus_models import CORPUS_SCHEMA_VERSION, StructuredReviewEvidence, StructuredWhiskeyProfile
from .durable_identity import digest, now, resolve, set_identity, source_hash as identity_source_hash
from .durable_models import ReviewIdentity, WhiskeyIdentityFacts
from .shadow_pipeline import source_from_submission
from .whiskey_tasting_ontology import FlavorFamily, ONTOLOGY_VERSION


def init_corpus_indexes(db: Any) -> None:
    db.extraction_runs.create_index("run_id", unique=True)
    db.extraction_run_items.create_index([("run_id", 1), ("review_id", 1)], unique=True)
    db.extraction_run_items.create_index([("run_id", 1), ("status", 1), ("lease_until", 1)])
    db.review_identities.create_index("review_id", unique=True)
    db.canonical_whiskeys.create_index("signature", unique=True)
    db.canonical_whiskeys.create_index("normalized_aliases")
    db.review_sensory_evidence.create_index(
        [("review_id", 1), ("source_hash", 1), ("model", 1), ("question_set", 1)],
        unique=True, name="structured_corpus_evidence_unique",
        partialFilterExpression={"schema_version": CORPUS_SCHEMA_VERSION})
    db.whiskey_sensory_profiles.create_index(
        [("whiskey_id", 1), ("model", 1), ("question_set", 1), ("aggregation_version", 1), ("input_hash", 1)],
        unique=True, name="structured_corpus_profile_unique",
        partialFilterExpression={"schema_version": CORPUS_SCHEMA_VERSION})


def source_digest(source: Any) -> str:
    return digest({"title": source.title, "review_text": source.review_text})


def create_manifest(db: Any, run_id: str, *, model: str, limit: int | None) -> dict[str, Any]:
    existing = db.extraction_runs.find_one({"run_id": run_id})
    config = {"model": model, "extractor_version": EXTRACTOR_VERSION, "schema_version": CORPUS_SCHEMA_VERSION,
              "limit": limit, "combined_fingerprint": extraction_fingerprint(model, True),
              "tasting_fingerprint": extraction_fingerprint(model, False)}
    if existing:
        if any(existing.get(key) != value for key, value in config.items()):
            raise ValueError("Run configuration differs; use a new run ID")
        if existing.get("manifest_complete"):
            return existing
    db.extraction_runs.update_one({"run_id": run_id}, {"$setOnInsert": {**config, "created_at": now(),
                                  "manifest_complete": False, "cost_tracking_version": "v1"}}, upsert=True)
    cursor = db.submissions.find({}, {"_id": 1, "title": 1, "selftext": 1, "first_comment": 1,
                                      "rating": 1, "reviewer_rating": 1, "user": 1, "author": 1, "redditor_name": 1}).sort("_id", 1).batch_size(250)
    count = 0
    operations = []
    for document in cursor:
        source = source_from_submission(document)
        if source is None:
            continue
        if limit is not None and count >= limit:
            break
        count += 1
        key = {"run_id": run_id, "review_id": source.uuid}
        operations.append(UpdateOne(key, {"$setOnInsert": {"source_id": document["_id"], "source_hash": source_digest(source),
                                      "status": "pending", "created_at": now()}}, upsert=True))
        if len(operations) == 250:
            db.extraction_run_items.bulk_write(operations, ordered=False)
            operations.clear()
    if operations:
        db.extraction_run_items.bulk_write(operations, ordered=False)
    db.extraction_runs.update_one({"run_id": run_id}, {"$set": {"manifest_complete": True, "sample_count": count}})
    return db.extraction_runs.find_one({"run_id": run_id})


def process_item(db: Any, client: Any, item: dict[str, Any], *, model: str, lease_owner: str) -> float:
    key = {"_id": item["_id"], "lease_owner": lease_owner}
    document = db.submissions.find_one({"_id": item["source_id"]})
    source = source_from_submission(document) if document else None
    if not source or source_digest(source) != item["source_hash"]:
        db.extraction_run_items.update_one(key, {"$set": {"status": "source_changed", "updated_at": now()}})
        return 0.0
    prior = db.review_identities.find_one({"review_id": source.uuid})
    if prior and prior.get("status") == "resolved" and prior.get("source_hash") != identity_source_hash(source):
        resolve(db, source, WhiskeyIdentityFacts.model_validate(prior.get("facts", {})), prior.get("provenance", []), apply=True)
        prior = db.review_identities.find_one({"review_id": source.uuid})
    include_identity = not prior or (prior.get("status") == "pending" and prior.get("method") == "legacy_candidate")
    fingerprint = extraction_fingerprint(model, include_identity)
    evidence_key = {"review_id": source.uuid, "source_hash": item["source_hash"], "model": model,
                    "question_set": fingerprint, "schema_version": CORPUS_SCHEMA_VERSION}
    saved = db.review_sensory_evidence.find_one({"_id": item["evidence_id"], "schema_version": CORPUS_SCHEMA_VERSION,
                                                "source_hash": item["source_hash"]}) if item.get("evidence_id") else None
    if saved is None:
        saved = db.review_sensory_evidence.find_one(evidence_key)
    cost = 0.0
    inserted_new = False
    if saved is None:
        for attempt in range(3):
            try:
                evidence, identity = extract_structured(client, source, model=model, include_identity=include_identity)
                break
            except Exception as error:
                transient = getattr(error, "status_code", None) in (408, 409, 429, 500, 502, 503, 504) or type(error).__name__ in ("APIConnectionError", "APITimeoutError")
                usage = getattr(error, "usage", None)
                db.extraction_run_items.update_one(key, {"$push": {"attempts": {"status": "error", "at": now(),
                    "error": f"{type(error).__name__}: {error}", "usage_unknown": usage is None, "usage": usage}}})
                if usage and usage.get("estimated_cost_usd") is not None:
                    db.extraction_runs.update_one({"run_id": item["run_id"]}, {"$inc": {"estimated_cost_usd": usage["estimated_cost_usd"]}})
                if not transient or attempt == 2:
                    raise
                time.sleep(0.5 * (2 ** attempt))
        payload = evidence.model_dump(mode="json")
        payload["question_set"] = fingerprint
        payload["identity_result"] = identity.model_dump(mode="json") if identity else None
        inserted = db.review_sensory_evidence.update_one(evidence_key, {"$setOnInsert": payload}, upsert=True)
        if inserted.upserted_id is not None:
            inserted_new = True
            cost = sum(a.estimated_cost_usd or 0 for a in evidence.requests)
            db.extraction_runs.update_one({"run_id": item["run_id"]}, {"$inc": {"estimated_cost_usd": cost}})
        saved = db.review_sensory_evidence.find_one(evidence_key)
    # Save the link before identity resolution so a crash cannot cause the
    # combined extraction to be repeated after the identity has changed.
    db.extraction_run_items.update_one(key, {"$set": {"evidence_id": saved["_id"]}})
    identity_data = saved.get("identity_result")
    if identity_data and (not prior or prior.get("status") == "pending"):
        facts = WhiskeyIdentityFacts.model_validate(identity_data)
        provenance = [{"collection": "review_sensory_evidence", "document_id": str(saved["_id"]), "identity_version": EXTRACTOR_VERSION}]
        if prior:
            record = ReviewIdentity.model_validate(prior)
            record.facts, record.reason, record.method = facts, "fresh identity requires review", "structured_combined"
            record.provenance.extend(provenance)
            set_identity(db, record)
        else:
            resolve(db, source, facts, provenance, apply=True)
    if inserted_new:
        current_identity = db.review_identities.find_one({"review_id": source.uuid, "status": "resolved"})
        if current_identity and current_identity.get("whiskey_id"):
            db.whiskey_sensory_profiles.update_many({"whiskey_id": current_identity["whiskey_id"],
                "schema_version": CORPUS_SCHEMA_VERSION}, {"$set": {"stale": True}})
    db.extraction_run_items.update_one(key, {"$set": {"status": saved["status"], "evidence_id": saved["_id"],
                                                        "updated_at": now()}, "$unset": {"lease_owner": "", "lease_until": "", "error": ""}})
    return cost


def run_manifest(db: Any, client: Any, run_id: str, *, model: str, workers: int = 4,
                 max_cost_usd: float | None = None) -> dict[str, int]:
    if workers < 1:
        raise ValueError("workers must be positive")
    owner = str(uuid4())
    active: dict[concurrent.futures.Future, dict[str, Any]] = {}
    spent = float((db.extraction_runs.find_one({"run_id": run_id}) or {}).get("estimated_cost_usd", 0.0))
    processed = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        while True:
            while len(active) < workers and (max_cost_usd is None or spent < max_cost_usd):
                current = datetime.now(timezone.utc)
                item = db.extraction_run_items.find_one_and_update({"run_id": run_id, "$or": [
                    {"status": "pending"}, {"status": "processing", "lease_until": {"$lt": current}}]},
                    {"$set": {"status": "processing", "lease_owner": owner,
                              "lease_until": current + timedelta(minutes=15)}}, return_document=ReturnDocument.AFTER)
                if item is None:
                    break
                active[pool.submit(process_item, db, client, item, model=model, lease_owner=owner)] = item
            if not active:
                break
            done, _ = concurrent.futures.wait(active, timeout=30, return_when=concurrent.futures.FIRST_COMPLETED)
            if not done:
                for item in active.values():
                    db.extraction_run_items.update_one({"_id": item["_id"], "lease_owner": owner},
                        {"$set": {"lease_until": datetime.now(timezone.utc) + timedelta(minutes=15)}})
                continue
            for future in done:
                item = active.pop(future)
                try:
                    spent += future.result()
                    finished = db.extraction_run_items.find_one({"_id": item["_id"]})
                    processed += 1
                    status = finished.get("status") if finished else "unknown"
                    if status != "complete":
                        print(f"{item['review_id']}: {status}", flush=True)
                    if processed % 25 == 0:
                        print(f"Processed {processed} reviews this session; estimated run cost ${spent:.4f}", flush=True)
                except Exception as error:
                    processed += 1
                    usage = getattr(error, "usage", None)
                    if usage:
                        spent += usage.get("estimated_cost_usd") or 0
                    db.extraction_run_items.update_one({"_id": item["_id"], "lease_owner": owner},
                        {"$set": {"status": "refused" if isinstance(error, StructuredRefusalError) else "error", "error": f"{type(error).__name__}: {error}", "updated_at": now()},
                         "$unset": {"lease_owner": "", "lease_until": ""}})
                    print(f"{item['review_id']}: error {type(error).__name__}: {error}", flush=True)
    return {row["_id"]: row["count"] for row in db.extraction_run_items.aggregate([
        {"$match": {"run_id": run_id}}, {"$group": {"_id": "$status", "count": {"$sum": 1}}}])}


def rebuild_corpus_profiles(db: Any, run_id: str) -> int:
    run = db.extraction_runs.find_one({"run_id": run_id, "schema_version": CORPUS_SCHEMA_VERSION})
    if not run:
        raise ValueError("Unknown structured corpus run")
    count = 0
    whiskey_ids = db.review_identities.distinct("whiskey_id", {"status": "resolved", "whiskey_id": {"$ne": None}})
    for whiskey_id in whiskey_ids:
        identities = db.review_identities.find({"whiskey_id": whiskey_id, "status": "resolved", "facts.multiple_products": {"$ne": True}}, {"review_id": 1})
        records: list[StructuredReviewEvidence] = []
        evidence_ids: list[str] = []
        batch: list[str] = []
        def collect(ids):
            items = list(db.extraction_run_items.find({"run_id": run_id, "review_id": {"$in": ids}, "status": "complete"}, {"evidence_id": 1}))
            for row in db.review_sensory_evidence.find({"_id": {"$in": [i["evidence_id"] for i in items]}, "schema_version": CORPUS_SCHEMA_VERSION}):
                records.append(StructuredReviewEvidence.model_validate(row))
                evidence_ids.append(str(row["_id"]))
        for identity in identities:
            batch.append(identity["review_id"])
            if len(batch) >= 250:
                collect(batch)
                batch = []
        if batch:
            collect(batch)
        if not records:
            continue
        fingerprint = digest(sorted({r.prompt_schema_hash for r in records}))
        input_hash = digest(sorted((r.review_id, r.model_dump(mode="json")) for r in records))
        all_mentions = aggregate_mentions(records)
        family_ids = {family.value for family in FlavorFamily}
        profile = StructuredWhiskeyProfile(whiskey_id=whiskey_id, ontology_version=ONTOLOGY_VERSION,
            extraction_fingerprint=fingerprint, aggregation_version="mention-rates-v1", input_hash=input_hash,
            review_count=len(records), evidence_ids=sorted(evidence_ids),
            concepts=[s for s in all_mentions if s.concept_id not in family_ids],
            families=[s for s in all_mentions if s.concept_id in family_ids],
            axes=aggregate_axes(records), family_probability_summaries=aggregate_family_probabilities(records))
        key = {"whiskey_id": whiskey_id, "model": run["model"], "question_set": fingerprint,
               "aggregation_version": "mention-rates-v1", "input_hash": input_hash,
               "schema_version": CORPUS_SCHEMA_VERSION}
        db.whiskey_sensory_profiles.update_many({"whiskey_id": whiskey_id, "schema_version": CORPUS_SCHEMA_VERSION}, {"$set": {"stale": True}})
        db.whiskey_sensory_profiles.update_one(key, {"$set": profile.model_dump(mode="json") | {"model": run["model"], "question_set": fingerprint, "run_id": run_id}}, upsert=True)
        count += 1
    return count


def enrich_family_probabilities(db: Any, client: Any, run_id: str, *, model: str = "gpt-6-luna") -> dict[str, int]:
    from .corpus_models import FamilyEnrichment, FamilyProbability, RequestAudit
    from .decision_extraction import FAMILY_INSTRUCTIONS
    from .durable_sensory import _call, _dump, _value
    from .tasting_cost_comparison import screening_questions
    version = "family-phase-v2"
    questions = [q for q in screening_questions() if q.get("phase") is not None]
    family_context = ("Evaluate only explicitly stated sensory evidence in the requested phase; "
        "do not infer phase or flavor from product identity. Family definitions:\n" +
        "\n".join(f"{family.value}: {definition}" for family, definition in FAMILY_INSTRUCTIONS.items()))
    for spec in questions:
        spec["question"]["instructions"] = f"Is family {spec['family']} explicitly described in the {spec['phase']}?"
    counts = {"completed": 0, "skipped": 0, "errors": 0}
    for item in db.extraction_run_items.find({"run_id": run_id, "status": "complete"}).batch_size(250):
        row = db.review_sensory_evidence.find_one({"_id": item["evidence_id"], "schema_version": CORPUS_SCHEMA_VERSION})
        if not row:
            continue
        if any(x.get("version") == version and x.get("model") == model for x in row.get("family_enrichments", [])):
            counts["skipped"] += 1
            continue
        doc = db.submissions.find_one({"_id": item["source_id"]})
        source = source_from_submission(doc) if doc else None
        if not source or source_digest(source) != item["source_hash"]:
            counts["errors"] += 1
            continue
        options = {"input": [{"role": "developer", "content": [{"type": "input_text", "text": family_context,
                    "prompt_cache_breakpoint": {"mode": "explicit"}}]},
                    {"role": "user", "content": [{"type": "input_text", "text": source.review_text}]}],
                   "extra_body": {"prompt_cache_options": {"mode": "explicit", "ttl": "30m"},
                                  "prompt_cache_key": "whiskey-family-" + digest({"model": model, "context": family_context})[:40]}}
        response, _, attempts = _call(client, model, source.review_text, questions, request_options=options)
        answers = {_value(a, "name"): a for a in _value(response, "answers", [])} if response is not None else {}
        values = []
        for spec in questions:
            answer = answers.get(spec["question"]["name"])
            probability = _value(answer, "probability")
            valid = isinstance(probability, (int, float)) and 0 <= probability <= 1
            values.append(FamilyProbability(family=spec["family"], phase=spec["phase"],
                probability=float(probability) if valid else None,
                status="answered" if valid else "error" if response is None else "refused" if _value(answer, "type") == "refusal" else "missing",
                raw=_dump(answer) if answer else None))
        audits = [RequestAudit(request_id=a.get("request_id"), method="decisions", model=model,
            input_tokens=a.get("input_tokens"), cached_input_tokens=a.get("cached_input_tokens"),
            cache_write_tokens=a.get("cache_write_tokens"), output_tokens=a.get("output_tokens"),
            estimated_cost_usd=a.get("estimated_cost_usd"), elapsed_ms=a["duration_ms"],
            status=a.get("status", "error"), error=a.get("error"), raw_usage=a.get("raw_usage")) for a in attempts]
        enrichment = FamilyEnrichment(version=version, model=model,
            status="error" if response is None else "complete" if all(v.status == "answered" for v in values) else "partial", results=values, requests=audits)
        db.review_sensory_evidence.update_one({"_id": row["_id"], "family_enrichments": {"$not": {"$elemMatch": {"version": version, "model": model}}}},
            {"$push": {"family_enrichments": enrichment.model_dump(mode="json")}})
        db.whiskey_sensory_profiles.update_many({"evidence_ids": str(row["_id"]), "schema_version": CORPUS_SCHEMA_VERSION}, {"$set": {"stale": True}})
        counts["errors" if response is None else "completed"] += 1
    return counts


def corpus_report(db: Any, run_id: str) -> dict[str, Any]:
    run = db.extraction_runs.find_one({"run_id": run_id, "schema_version": CORPUS_SCHEMA_VERSION})
    if not run:
        raise ValueError("Unknown structured corpus run")
    counts = {x["_id"]: x["count"] for x in db.extraction_run_items.aggregate([
        {"$match": {"run_id": run_id}}, {"$group": {"_id": "$status", "count": {"$sum": 1}}}])}
    identity_counts = {x["_id"]: x["count"] for x in db.extraction_run_items.aggregate([
        {"$match": {"run_id": run_id}}, {"$lookup": {"from": "review_identities", "localField": "review_id", "foreignField": "review_id", "as": "identity"}},
        {"$unwind": {"path": "$identity", "preserveNullAndEmptyArrays": True}},
        {"$group": {"_id": {"$ifNull": ["$identity.status", "missing"]}, "count": {"$sum": 1}}}])}
    totals = {"requests": 0, "input_tokens": 0, "cached_input_tokens": 0, "cache_write_tokens": 0,
              "output_tokens": 0, "estimated_cost_usd": 0.0}
    durations = []
    enrichment_totals: dict[str, dict[str, float | int]] = {}
    ids = []
    def collect(batch):
        for evidence in db.review_sensory_evidence.find({"_id": {"$in": batch}}, {"requests": 1, "family_enrichments": 1}):
            for request in evidence.get("requests", []):
                totals["requests"] += 1
                for name in totals:
                    if name != "requests":
                        totals[name] += request.get(name) or 0
                if request.get("elapsed_ms") is not None:
                    durations.append(request["elapsed_ms"])
            for enrichment in evidence.get("family_enrichments", []):
                key = f"{enrichment.get('version')}:{enrichment.get('model')}"
                total = enrichment_totals.setdefault(key, {"reviews": 0, "requests": 0, "input_tokens": 0,
                    "cached_input_tokens": 0, "cache_write_tokens": 0, "estimated_cost_usd": 0.0})
                total["reviews"] += 1
                for request in enrichment.get("requests", []):
                    total["requests"] += 1
                    for name in ("input_tokens", "cached_input_tokens", "cache_write_tokens", "estimated_cost_usd"):
                        total[name] += request.get(name) or 0
    for item in db.extraction_run_items.find({"run_id": run_id, "evidence_id": {"$exists": True}}, {"evidence_id": 1}).batch_size(250):
        ids.append(item["evidence_id"])
        if len(ids) == 250:
            collect(ids)
            ids = []
    if ids:
        collect(ids)
    durations.sort()
    failed_usage = {"requests": 0, "unknown_usage_calls": 0, "estimated_cost_usd": 0.0,
                    "tracking_complete": run.get("cost_tracking_version") == "v1"}
    for item in db.extraction_run_items.find({"run_id": run_id, "attempts": {"$exists": True}}, {"attempts": 1}).batch_size(250):
        for attempt in item.get("attempts", []):
            failed_usage["requests"] += 1
            failed_usage["unknown_usage_calls"] += bool(attempt.get("usage_unknown"))
            failed_usage["estimated_cost_usd"] += (attempt.get("usage") or {}).get("estimated_cost_usd") or 0
    return {"run_id": run_id, "sample_count": run.get("sample_count"), "statuses": counts, "identity_statuses": identity_counts,
            "evidence_usage": totals, "enrichment_usage": enrichment_totals,
            "failed_request_usage": failed_usage,
            "run_new_request_cost_usd": run.get("estimated_cost_usd", 0) if run.get("cost_tracking_version") == "v1" else None,
            "median_request_ms": statistics.median(durations) if durations else None,
            "p95_request_ms": durations[max(0, (95 * len(durations) + 99) // 100 - 1)] if durations else None,
            "note": "Evidence usage can include reused records; failed requests can have unknown usage."}
