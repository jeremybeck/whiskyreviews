"""Resumable, additive extraction of independently reviewed whiskeys from posts."""
from __future__ import annotations

import json
import time
from collections import Counter, defaultdict
from typing import Any
from uuid import uuid4

from .corpus_aggregation import aggregate_axes, aggregate_mentions
from .corpus_models import CoreAxes, StructuredReviewEvidence
from .corpus_pipeline import source_digest
from .decision_extraction import PRICE_PER_MILLION, _metrics, REGIONS_BY_COUNTRY
from .durable_identity import compatible, digest, distinct_release, normalise, now, signature, source_hash, valid_country_region
from .durable_models import WhiskeyIdentityFacts
from .multi_review_models import (ExtractedPost, PostExtraction, RequestReceipt, ReviewUnit,
                                  ReviewUnitIdentity, ReviewUnitSensoryEvidence, review_unit_id, verified_sections)
from .shadow_pipeline import source_from_submission
from .whiskey_tasting_ontology import ONTOLOGY_VERSION, FlavorFamily
from .raw_response_archive import write_response, load_response, find_orphan

VERSION = "structured-multi-v2"
PROMPT = """Extract a list of independently reviewed whiskey products from this Reddit post.
Return one item per distinct reviewed product or release, combining separate sections about
that same release. A passing comparison, ingredient of a blend, or product mentioned without
its own review is not a separate review. If none are reviewed return an empty list. Extract
identity and tasting only for that product, never transfer another product's notes or infer
flavors from identity. Assign notes to nose, palate or finish only when supported; choose the
most specific ontology concept explicitly supported and never infer a child from a broad note.
Other means a known note outside the taxonomy, not uncertainty. Extract core axes only when
stated. Mark phases_described when that phase has sensory evidence. For each separate section
about a product return start_quote and end_quote copied EXACTLY from the review body, each long
enough to occur only once. They must delimit the relevant text in order; use multiple source
sections when needed. Quotes must come from the body, not the title. If sections cannot be
attributed to one product, mark needs_review and explain. Don't invent source quotes."""


def fingerprint(model: str) -> str:
    return digest({"version": VERSION, "prompt": PROMPT, "schema": ExtractedPost.model_json_schema(), "model": model})


def init_indexes(db: Any) -> None:
    db.post_extractions.create_index([("source_post_id", 1), ("source_hash", 1), ("fingerprint", 1)], unique=True)
    db.review_units.create_index([("post_extraction_id", 1), ("ordinal", 1)], unique=True)
    db.review_unit_identities.create_index("review_unit_id", unique=True)
    db.review_unit_sensory_evidence.create_index([("review_unit_id", 1), ("post_extraction_id", 1)], unique=True)
    db.request_receipts.create_index("post_extraction_id")
    db.whiskey_sensory_profiles.create_index(
        [("whiskey_id", 1), ("model", 1), ("question_set", 1), ("aggregation_version", 1), ("input_hash", 1)],
        unique=True, name="structured_multi_profile_unique",
        partialFilterExpression={"schema_version": VERSION})
    db.canonical_whiskeys.create_index("signature", unique=True)
    db.canonical_whiskeys.create_index("normalized_aliases")
    db.extraction_runs.create_index("run_id", unique=True)
    db.extraction_run_items.create_index([("run_id", 1), ("review_id", 1)], unique=True)


def create_manifest(db: Any, run_id: str, *, model: str, limit: int | None, reuse_from_run: str | None = None, ids: list[str] | None = None, force_extract: bool = False) -> dict:
    from pymongo import UpdateOne
    if limit is not None and limit < 1:
        raise ValueError("limit must be positive")
    if force_extract and reuse_from_run:
        raise ValueError("--force-extract cannot be combined with --reuse-from-run")
    variant = {"extractor": fingerprint(model), "reuse_from_run": reuse_from_run, "forced_run": run_id if force_extract else None}
    config = {"schema_version": VERSION, "model": model, "limit": limit, "reuse_from_run": reuse_from_run, "force_extract": force_extract,
              "fingerprint": digest(variant), "selected_ids": sorted(ids) if ids is not None else None}
    run = db.extraction_runs.find_one({"run_id": run_id})
    if run and any(run.get(k) != v for k, v in config.items()):
        raise ValueError("Run configuration differs; choose a new run ID")
    if run and run.get("manifest_complete"):
        return run
    db.extraction_runs.update_one({"run_id": run_id}, {"$setOnInsert": {**config, "created_at": now(), "manifest_complete": False}}, upsert=True)
    query = {"_id": {"$in": ids}} if ids is not None else {}
    count = 0
    operations = []
    for document in db.submissions.find(query).sort("_id", 1).batch_size(250):
        source = source_from_submission(document)
        if not source:
            continue
        if limit is not None and count >= limit:
            break
        count += 1
        operations.append(UpdateOne({"run_id": run_id, "review_id": source.uuid}, {"$setOnInsert": {
            "source_id": document["_id"], "source_hash": source_digest(source), "status": "pending", "created_at": now()}}, upsert=True))
        if len(operations) == 250:
            db.extraction_run_items.bulk_write(operations, ordered=False)
            operations.clear()
            if count % 2500 == 0:
                print(f"Manifest: selected {count} eligible posts", flush=True)
    if operations:
        db.extraction_run_items.bulk_write(operations, ordered=False)
    if ids is not None and count != len(set(ids)):
        raise ValueError(f"Only {count} of {len(set(ids))} requested reviews were found and eligible")
    db.extraction_runs.update_one({"run_id": run_id}, {"$set": {"manifest_complete": True, "sample_count": count}})
    return db.extraction_runs.find_one({"run_id": run_id})


def _legacy(db: Any, run: dict, source: Any) -> tuple[ExtractedPost, dict] | None:
    if not run.get("reuse_from_run"):
        return None
    item = db.extraction_run_items.find_one({"run_id": run["reuse_from_run"], "review_id": source.uuid, "status": "complete", "source_hash": source_digest(source)})
    if not item or not item.get("evidence_id"):
        return None
    row = db.review_sensory_evidence.find_one({"_id": item["evidence_id"], "status": "complete", "source_hash": source_digest(source), "schema_version": "structured-corpus-v1"})
    if not row or not row.get("identity_result") or row["identity_result"].get("multiple_products") is not False:
        return None
    evidence = StructuredReviewEvidence.model_validate(row)
    profile = {**evidence.core_axes.model_dump(mode="json"), "observations": [o.model_dump(mode="json") for o in evidence.observations]}
    # Whole-body attribution is valid only for previously verified single-product posts.
    if not source.review_text:
        return None
    data = {"reviews": [{"product_label": row["identity_result"].get("whiskey_name") or "Unknown whiskey",
        "identity": row["identity_result"], "tasting": profile, "phases_described": evidence.phases_described,
        "source_sections": [{"start_quote": source.review_text, "end_quote": source.review_text}],
        "attribution_status": "clear", "review_reasons": []}]}
    return ExtractedPost.model_validate(data), row


def _parse_provider_body(body: dict) -> tuple[ExtractedPost, list[dict]]:
    """Validate saved output and record conservative consistency corrections."""
    parts = [part for output in body.get("output", []) for part in output.get("content", [])
             if part.get("type") == "output_text"]
    if not parts:
        raise ValueError("Provider response contains no structured output text or was refused")
    data = json.loads(parts[0]["text"])
    events = []
    if isinstance(data, dict) and isinstance(data.get("reviews"), list):
        for ordinal, review in enumerate(data["reviews"]):
            identity = review.get("identity") if isinstance(review, dict) else None
            if isinstance(identity, dict) and identity.get("age_status") == "stated" and identity.get("age") is None:
                identity["age_status"] = "unknown"
                events.append({"review_ordinal": ordinal, "field": "identity.age_status", "original": "stated",
                    "normalized": "unknown", "reason": "age stated without a numeric value; identity requires review"})
            elif isinstance(identity, dict) and identity.get("age_status") == "nas" and identity.get("age") is not None:
                identity["age_status"] = "stated"
                events.append({"review_ordinal": ordinal, "field": "identity.age_status", "original": "nas",
                    "normalized": "stated", "reason": "numeric age conflicts with NAS; identity requires review"})
            if isinstance(review, dict):
                tasting, phases = review.get("tasting"), review.get("phases_described")
                observations = tasting.get("observations") if isinstance(tasting, dict) else None
                if isinstance(phases, list) and isinstance(observations, list):
                    missing = []
                    for observation in observations:
                        phase = observation.get("phase") if isinstance(observation, dict) else None
                        if phase in ("nose", "palate", "finish") and phase not in phases and phase not in missing:
                            missing.append(phase)
                    if missing:
                        before = list(phases)
                        phases.extend(missing)
                        events.append({"review_ordinal": ordinal, "field": "phases_described", "original": before,
                            "normalized": list(phases), "reason": "included phases already present in observations"})
    return ExtractedPost.model_validate(data), events


def _provider_response(db: Any, client: Any, post_id: str, source: Any, model: str, run_id: str | None = None) -> tuple[ExtractedPost, str, list[dict]]:
    started = time.perf_counter()
    receipt_id = str(uuid4())
    # The raw HTTP payload and usage are durable before local schema validation.
    raw = client.responses.with_raw_response.parse(model=model, input=PROMPT + "\n\nTitle: " + (source.title or "") + "\nReview body:\n" + source.review_text, text_format=ExtractedPost)
    elapsed = (time.perf_counter() - started) * 1000
    body = raw.http_response.json()
    usage = body.get("usage") or {}
    metrics = _metrics(body, elapsed, model, "structured_outputs").model_dump(mode="json")
    if model not in PRICE_PER_MILLION.get("structured_outputs", {}):
        metrics["estimated_cost_usd"] = None
    receipt_data = {"_id": receipt_id, "post_extraction_id": post_id, "run_id": run_id, "model": model,
        "method": "structured_outputs", "request_id": raw.http_response.headers.get("x-request-id"),
        "metrics": metrics, "raw_usage": usage, "created_at": now()}
    reference = write_response(post_id, body, receipt_data)
    receipt = RequestReceipt.model_validate({**receipt_data, "raw_archive": reference})
    db.request_receipts.insert_one(receipt.model_dump(mode="json", by_alias=True, exclude_none=True))
    db.post_extractions.update_one({"_id": post_id}, {"$set": {"raw_archive": reference, "receipt_id": receipt_id, "status": "received"}})
    parsed, events = _parse_provider_body(body)
    return parsed, receipt_id, events


def _unit_identity(db: Any, unit: dict, facts: WhiskeyIdentityFacts, source: Any, single: bool,
                   identity_issue: str | None = None) -> None:
    uid = unit["_id"]
    if db.review_unit_identities.find_one({"review_unit_id": uid}):
        return
    reason = identity_issue
    prior = db.review_identities.find_one({"review_id": source.uuid, "status": "resolved"}) if single else None
    whiskey_id = None
    method = "exact"
    from .identity_rules import has_identity_anchor, semantic_exact
    if prior and prior.get("source_hash") == source_hash(source) and semantic_exact(facts, WhiskeyIdentityFacts.model_validate(prior.get("facts", {}))):
        whiskey_id = prior.get("whiskey_id")
        method = "verified_single_identity"
    if not valid_country_region(facts):
        reason = "country and region conflict"
    if not has_identity_anchor(facts):
        reason = reason or "missing product name or producer"
    sig = signature(facts)
    candidates = list(db.canonical_whiskeys.find({"normalized_aliases": normalise(facts.whiskey_name)})) if facts.whiskey_name else []
    exacts = [c for c in candidates if semantic_exact(facts, WhiskeyIdentityFacts.model_validate(c['facts']))]
    exact = exacts[0] if len(exacts) == 1 else None
    if len(exacts) > 1:
        reason = reason or "multiple exact canonical candidates require review"
    if not whiskey_id and exact:
        whiskey_id = exact["whiskey_id"]
    if not whiskey_id and candidates:
        if any(compatible(facts, WhiskeyIdentityFacts.model_validate(c["facts"])) for c in candidates):
            reason = reason or "possible match has missing release details"
        elif not all(distinct_release(facts, WhiskeyIdentityFacts.model_validate(c["facts"])) for c in candidates):
            reason = reason or "conflicting alias requires review"
    if not whiskey_id and not reason and not candidates:
        import re
        from thefuzz import fuzz
        from .identity_rules import fuzzy_release_conflict, producer_lookup_pattern
        producers = [{f"facts.{field}": producer_lookup_pattern(getattr(facts, field), field)}
                     for field in ("distillery", "bottler") if getattr(facts, field)]
        if producers and any(fuzz.token_sort_ratio(normalise(facts.whiskey_name), normalise(c.get("facts", {}).get("whiskey_name"))) >= 85
                             and not fuzzy_release_conflict(facts, WhiskeyIdentityFacts.model_validate(c['facts']))
                             for c in db.canonical_whiskeys.find({"$or": producers})):
            reason = "fuzzy-only name match requires review"
    if not whiskey_id and not reason:
        identifier = str(uuid4())
        db.canonical_whiskeys.update_one({"signature": sig}, {"$setOnInsert": {"whiskey_id": identifier, "signature": sig,
            "facts": facts.model_dump(mode="json"), "aliases": [facts.whiskey_name],
            "normalized_aliases": [normalise(facts.whiskey_name)], "provenance": [{"collection": "review_units", "document_id": uid}], "history": []}}, upsert=True)
        whiskey_id = db.canonical_whiskeys.find_one({"signature": sig})["whiskey_id"]
        method = "new_exact"
    identity_data = {"review_unit_id": uid,
        "source_post_id": source.uuid, "whiskey_id": whiskey_id if not reason else None,
        "status": "resolved" if whiskey_id and not reason else "pending", "reason": reason,
        "facts": facts.model_dump(mode="json"), "method": method, "history": [], "created_at": now()}
    identity_data = ReviewUnitIdentity.model_validate(identity_data).model_dump(mode="json")
    db.review_unit_identities.update_one({"review_unit_id": uid}, {"$setOnInsert": identity_data}, upsert=True)


def materialize(db: Any, post: dict, source: Any, extracted: ExtractedPost, receipt_id: str | None) -> None:
    rows = []
    for ordinal, review in enumerate(extracted.reviews):
        spans, reasons = verified_sections(source.review_text, review)
        rows.append([ordinal, review, spans, reasons])
    for i, (_, left, left_spans, reasons) in enumerate(rows):
        for _, right, right_spans, other_reasons in rows[i+1:]:
            if any(a.start < b.end and b.start < a.end for a in left_spans for b in right_spans):
                reasons.append("Source sections overlap another product")
                other_reasons.append("Source sections overlap another product")
            if signature(left.identity) == signature(right.identity):
                reasons.append("Duplicate product identity in this post")
                other_reasons.append("Duplicate product identity in this post")
    for ordinal, review, spans, reasons in rows:
        uid = review_unit_id(post["_id"], ordinal)
        unit = {"_id": uid, "post_extraction_id": post["_id"], "source_post_id": source.uuid,
            "source_hash": post["source_hash"], "ordinal": ordinal, "product_label": review.product_label,
            "source_sections": [s.model_dump(mode="json") for s in spans],
            "attribution_status": "needs_review" if reasons else "clear", "review_reasons": list(dict.fromkeys(reasons)), "created_at": now()}
        unit = ReviewUnit.model_validate(unit).model_dump(mode="json", by_alias=True)
        db.review_units.update_one({"_id": uid}, {"$setOnInsert": unit}, upsert=True)
        issues = [event["reason"] for event in post.get("normalization_events", [])
                  if event.get("review_ordinal") == ordinal and event.get("field", "").startswith("identity.")]
        _unit_identity(db, unit, review.identity, source, len(rows) == 1, "; ".join(issues) or None)
        tasting = review.tasting.model_dump(mode="json")
        evidence = ReviewUnitSensoryEvidence.model_validate({"review_unit_id": uid, "post_extraction_id": post["_id"], "source_post_id": source.uuid,
            "source_hash": post["source_hash"], "model": post["model"], "fingerprint": post["fingerprint"],
            "ontology_version": ONTOLOGY_VERSION, "observations": tasting.pop("observations"), "core_axes": tasting,
            "phases_described": [p.value for p in review.phases_described], "receipt_id": receipt_id,
            "family_enrichments": [], "created_at": now()})
        db.review_unit_sensory_evidence.update_one({"review_unit_id": uid, "post_extraction_id": post["_id"]},
            {"$setOnInsert": evidence.model_dump(mode="json")}, upsert=True)


def remove_duplicate_receipt_response(db: Any, post_id: str, receipt_id: str | None) -> bool:
    """Keep the receipt's response until the post has a complete, identical copy."""
    if not receipt_id:
        return False
    post = db.post_extractions.find_one({"_id": post_id, "status": "complete", "extracted": {"$type": "object"}},
                                        {"provider_response": 1})
    response = post.get("provider_response") if post else None
    if not isinstance(response, dict):
        return False
    result = db.request_receipts.update_one({"_id": receipt_id, "post_extraction_id": post_id,
                                             "raw_response": response}, {"$unset": {"raw_response": ""}})
    return bool(result.modified_count)


def process_item(db: Any, client: Any, run: dict, item: dict) -> str:
    document = db.submissions.find_one({"_id": item["source_id"]})
    source = source_from_submission(document) if document else None
    if not source or source_digest(source) != item["source_hash"]:
        db.extraction_run_items.update_one({"_id": item["_id"]}, {"$set": {"status": "source_changed"}})
        return "source_changed"
    pid = digest({"source_post_id": source.uuid, "source_hash": item["source_hash"], "fingerprint": run["fingerprint"]})
    db.extraction_run_items.update_one({"_id": item["_id"]}, {"$set": {"post_extraction_id": pid}})
    db.post_extractions.update_one({"_id": pid}, {"$setOnInsert": {"source_post_id": source.uuid, "source_hash": item["source_hash"],
        "fingerprint": run["fingerprint"], "model": run["model"], "schema_version": VERSION, "status": "pending", "created_at": now()}}, upsert=True)
    post = db.post_extractions.find_one({"_id": pid})
    receipt_id = post.get("receipt_id")
    events = post.get("normalization_events", [])
    if post.get("provider_response") is None and post.get("raw_archive") is None and post.get("extracted") is None:
        # Recover a receipt committed just before interruption of the post update.
        saved_receipt = db.request_receipts.find_one({"post_extraction_id": pid, "raw_response": {"$ne": None}})
        if saved_receipt and saved_receipt.get("raw_response"):
            receipt_id = saved_receipt["_id"]
            post["provider_response"] = saved_receipt["raw_response"]
            db.post_extractions.update_one({"_id": pid}, {"$set": {"provider_response": post["provider_response"], "receipt_id": receipt_id, "status": "received"}})
        else:
            saved_receipt = db.request_receipts.find_one({"post_extraction_id": pid, "raw_archive": {"$exists": True}})
            if saved_receipt and saved_receipt.get("raw_archive"):
                receipt_id = saved_receipt["_id"]
                post["raw_archive"] = saved_receipt["raw_archive"]
            else:
                orphan = find_orphan(pid)
                if orphan:
                    reference, envelope = orphan
                    receipt_data = envelope.get("receipt")
                    if not receipt_data:
                        raise ValueError("Archived response has no request receipt for recovery")
                    receipt_id = receipt_data["_id"]
                    db.request_receipts.update_one({"_id": receipt_id}, {"$setOnInsert": {**receipt_data, "raw_archive": reference}}, upsert=True)
                    post["raw_archive"] = reference
            if post.get("raw_archive"):
                db.post_extractions.update_one({"_id": pid}, {"$set": {"raw_archive": post["raw_archive"], "receipt_id": receipt_id, "status": "received"}})
    if post.get("extracted") is not None:
        extracted = ExtractedPost.model_validate(post["extracted"])
    elif post.get("provider_response") is not None:
        extracted, events = _parse_provider_body(post["provider_response"])
    elif post.get("raw_archive") is not None:
        extracted, events = _parse_provider_body(load_response(post["raw_archive"])["body"])
    else:
        legacy = _legacy(db, run, source)
        if legacy:
            extracted, row = legacy
            db.post_extractions.update_one({"_id": pid}, {"$set": {"reused_from": {"collection": "review_sensory_evidence", "document_id": str(row["_id"]), "run_id": run["reuse_from_run"]}}})
        else:
            extracted, receipt_id, events = _provider_response(db, client, pid, source, run["model"], run["run_id"])
    db.post_extractions.update_one({"_id": pid}, {"$set": {"extracted": extracted.model_dump(mode="json"), "normalization_events": events, "status": "materializing", "receipt_id": receipt_id}})
    post["normalization_events"] = events
    materialize(db, post, source, extracted, receipt_id)
    db.post_extractions.update_one({"_id": pid}, {"$set": {"status": "complete", "unit_count": len(extracted.reviews), "updated_at": now()}})
    remove_duplicate_receipt_response(db, pid, receipt_id)
    status = "complete" if extracted.reviews else "no_reviews"
    db.extraction_run_items.update_one({"_id": item["_id"]}, {"$set": {"status": status, "updated_at": now()}, "$unset": {"error": ""}})
    return status


def run_manifest(db: Any, client: Any, run_id: str, *, max_cost_usd: float | None = None, workers: int = 4) -> dict:
    import concurrent.futures
    if workers < 1:
        raise ValueError("workers must be positive")
    run = db.extraction_runs.find_one({"run_id": run_id, "schema_version": VERSION})
    if not run or not run.get("manifest_complete"):
        raise ValueError("Unknown or incomplete multi-review manifest")
    if max_cost_usd is not None and run["model"] not in PRICE_PER_MILLION.get("structured_outputs", {}):
        raise ValueError("Cannot enforce a cost limit for a model without configured pricing")
    receipts = list(db.request_receipts.find({"post_extraction_id": {"$in": db.extraction_run_items.distinct("post_extraction_id", {"run_id": run_id})}}))
    seen_receipts = {r["_id"] for r in receipts}
    spent = sum((r.get("metrics", {}).get("estimated_cost_usd") or 0) for r in receipts if r.get("run_id") in (None, run_id))

    def work(item):
        db.extraction_run_items.update_one({"_id": item["_id"]}, {"$set": {"status": "processing"}})
        for attempt in range(3):
            try:
                return process_item(db, client, run, item)
            except Exception as exc:
                transient = getattr(exc, "status_code", None) in (408, 409, 429, 500, 502, 503, 504) or type(exc).__name__ in ("APIConnectionError", "APITimeoutError")
                db.extraction_run_items.update_one({"_id": item["_id"]}, {"$push": {"attempts": {"at": now(), "error": f"{type(exc).__name__}: {exc}", "usage_unknown": True}}})
                if transient and attempt < 2:
                    time.sleep(0.5 * 2 ** attempt)
                    continue
                db.extraction_run_items.update_one({"_id": item["_id"]}, {"$set": {"status": "error", "error": f"{type(exc).__name__}: {exc}"}})
                return f"error: {type(exc).__name__}: {exc}"

    # A single runner owns a run ID. Batch size bounds calls in flight and cap overshoot.
    processed = 0
    batch_number = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        while max_cost_usd is None or spent < max_cost_usd:
            batch = list(db.extraction_run_items.find({"run_id": run_id, "status": {"$in": ["pending", "processing"]}}).sort("_id", 1).limit(workers))
            if not batch:
                break
            batch_number += 1
            futures = {pool.submit(work, item): item for item in batch}
            for future in concurrent.futures.as_completed(futures):
                item = futures[future]
                status = future.result()
                latest = db.extraction_run_items.find_one({"_id": item["_id"]})
                if latest and latest.get("post_extraction_id"):
                    for receipt in db.request_receipts.find({"post_extraction_id": latest["post_extraction_id"]}):
                        if receipt["_id"] not in seen_receipts:
                            if receipt.get("run_id") in (None, run_id):
                                spent += receipt.get("metrics", {}).get("estimated_cost_usd") or 0
                            seen_receipts.add(receipt["_id"])
                processed += 1
                print(f"[{processed}] {item['review_id']}: {status}; estimated run cost ${spent:.4f}", flush=True)
            print(f"Batch {batch_number} complete: {processed} posts this session; "
                  f"estimated run cost ${spent:.4f}", flush=True)
    if max_cost_usd is not None and spent >= max_cost_usd:
        print(f"Stopped at estimated cost ${spent:.4f}", flush=True)
    return dict(Counter(x["status"] for x in db.extraction_run_items.find({"run_id": run_id}, {"status": 1})))


def threshold_tags(mentions: list, threshold: float = 0.5) -> dict[str, list[str]]:
    """Display supported concepts by phase, suppressing redundant ancestors."""
    from .whiskey_tasting_ontology import CONCEPTS, SensoryPhase
    if not 0 <= threshold <= 1:
        raise ValueError("threshold must be between zero and one")
    result = {}
    for phase in SensoryPhase:
        selected = {s.concept_id for s in mentions if s.phase == phase and s.phase_review_rate is not None and s.phase_review_rate >= threshold}
        ancestors = set()
        for cid in selected:
            parent = CONCEPTS[cid].parent_id
            while parent is not None:
                ancestors.add(parent)
                parent = CONCEPTS[parent].parent_id
        result[phase.value + "_tags"] = sorted(cid.value for cid in selected - ancestors)
    return result


def rebuild_profiles(db: Any, run_id: str) -> int:
    run = db.extraction_runs.find_one({"run_id": run_id, "schema_version": VERSION})
    if not run:
        raise ValueError("Unknown multi-review run")
    grouped: dict[str, list] = defaultdict(list)
    for item in db.extraction_run_items.find({"run_id": run_id, "status": "complete"}):
        document = db.submissions.find_one({"_id": item["source_id"]})
        source = source_from_submission(document) if document else None
        if not source or source_digest(source) != item["source_hash"]:
            continue
        for unit in db.review_units.find({"post_extraction_id": item.get("post_extraction_id"), "attribution_status": "clear"}):
            identity = db.review_unit_identities.find_one({"review_unit_id": unit["_id"], "status": "resolved"})
            evidence = db.review_unit_sensory_evidence.find_one({"review_unit_id": unit["_id"]})
            if identity and identity.get("whiskey_id") and evidence:
                grouped[identity["whiskey_id"]].append((unit, evidence))
    # A previous snapshot may have lost all its qualifying reviews after reassignment.
    db.whiskey_sensory_profiles.update_many({"schema_version": VERSION, "run_id": run_id}, {"$set": {"stale": True}})
    count = 0
    for whiskey_id, rows in grouped.items():
        counts = Counter(unit["source_post_id"] for unit, _ in rows)
        rows = [(u, e) for u, e in rows if counts[u["source_post_id"]] == 1]
        if not rows:
            continue
        records = [StructuredReviewEvidence(review_id=u["_id"], source_hash=e["source_hash"], model=e["model"],
            ontology_version=e["ontology_version"], extractor_version=VERSION, prompt_schema_hash=e["fingerprint"],
            observations=e["observations"], core_axes=e["core_axes"], phases_described=e["phases_described"],
            family_enrichments=e.get("family_enrichments", []), status="complete") for u, e in rows]
        from .corpus_aggregation import aggregate_family_probabilities
        all_mentions = aggregate_mentions(records)
        family_ids = {family.value for family in FlavorFamily}
        input_hash = digest(sorted((r.review_id, r.model_dump(mode="json")) for r in records))
        key = {"whiskey_id": whiskey_id, "model": run["model"], "question_set": run["fingerprint"],
               "aggregation_version": "mention-rates-v2", "input_hash": input_hash, "schema_version": VERSION}
        db.whiskey_sensory_profiles.update_one(key, {"$set": {**key, "run_id": run_id, "ontology_version": ONTOLOGY_VERSION,
            "review_count": len(records), "evidence_ids": [u["_id"] for u, _ in rows],
            "concepts": [x.model_dump(mode="json") for x in all_mentions if x.concept_id.value not in family_ids],
            "families": [x.model_dump(mode="json") for x in all_mentions if x.concept_id.value in family_ids],
            "axes": [x.model_dump(mode="json") for x in aggregate_axes(records)],
            "tags": threshold_tags(all_mentions), "tag_threshold": 0.5, "tag_threshold_status": "provisional",
            "family_probability_summaries": [x.model_dump(mode="json") for x in aggregate_family_probabilities(records)],
            "stale": False, "updated_at": now()}}, upsert=True)
        count += 1
    return count


def report(db: Any, run_id: str) -> dict:
    run = db.extraction_runs.find_one({"run_id": run_id, "schema_version": VERSION})
    if not run:
        raise ValueError("Unknown multi-review run")
    items = list(db.extraction_run_items.find({"run_id": run_id}))
    post_ids = [i["post_extraction_id"] for i in items if i.get("post_extraction_id")]
    units = list(db.review_units.find({"post_extraction_id": {"$in": post_ids}}))
    ids = [u["_id"] for u in units]
    identities = list(db.review_unit_identities.find({"review_unit_id": {"$in": ids}}))
    receipts = list(db.request_receipts.find({"post_extraction_id": {"$in": post_ids}}))
    identity_by_unit = {i["review_unit_id"]: i for i in identities}
    posts = list(db.post_extractions.find({"_id": {"$in": post_ids}}))
    metrics = [r.get("metrics", {}) for r in receipts]
    evidence = list(db.review_unit_sensory_evidence.find({"review_unit_id": {"$in": ids}}))
    decision_requests = [request for e in evidence for enrichment in e.get("family_enrichments", []) for request in enrichment.get("requests", [])]
    durations = sorted(m["walltime_ms"] for m in metrics if m.get("walltime_ms") is not None)
    import statistics
    return {"run_id": run_id, "schema_version": VERSION, "source_posts": len(items),
        "post_status": dict(Counter(i["status"] for i in items)), "units": len(units),
        "units_per_post": dict(Counter(str(p.get("unit_count", 0)) for p in posts if p.get("status") == "complete")),
        "zero_review_posts": [p["source_post_id"] for p in posts if p.get("status") == "complete" and p.get("unit_count") == 0],
        "attribution_status": dict(Counter(u["attribution_status"] for u in units)),
        "identity_status": dict(Counter(i["status"] for i in identities)),
        "reused_posts": sum(bool(p.get("reused_from")) for p in posts), "requests": len(receipts),
        "input_tokens": sum(m.get("input_tokens") or 0 for m in metrics),
        "output_tokens": sum(m.get("output_tokens") or 0 for m in metrics),
        "estimated_cost_usd": sum(m.get("estimated_cost_usd") or 0 for m in metrics),
        "unknown_price_requests": sum(m.get("estimated_cost_usd") is None for m in metrics),
        "incurred_by_this_run_usd": sum(r.get("metrics", {}).get("estimated_cost_usd") or 0 for r in receipts if r.get("run_id") == run_id),
        "unattributed_receipt_cost_usd": sum(r.get("metrics", {}).get("estimated_cost_usd") or 0 for r in receipts if not r.get("run_id")),
        "structured_request_walltime_ms": sum(m.get("walltime_ms") or 0 for m in metrics),
        "median_request_ms": statistics.median(durations) if durations else None,
        "p95_request_ms": durations[min(len(durations)-1, int(0.95 * len(durations)))] if durations else None,
        "cached_input_tokens": sum(m.get("cached_input_tokens") or 0 for m in metrics),
        "decisions_requests": len(decision_requests),
        "decisions_estimated_cost_usd": sum(m.get("estimated_cost_usd") or 0 for m in decision_requests),
        "decisions_unknown_price_requests": sum(m.get("estimated_cost_usd") is None for m in decision_requests),
        "review_queue": [{"review_unit_id": u["_id"], "source_post_id": u["source_post_id"], "product_label": u["product_label"],
            "attribution_status": u["attribution_status"], "identity_status": identity_by_unit.get(u["_id"], {}).get("status", "missing"),
            "reasons": u["review_reasons"] + ([identity_by_unit[u["_id"]]["reason"]] if identity_by_unit.get(u["_id"], {}).get("reason") else [])}
            for u in units if u["attribution_status"] != "clear" or identity_by_unit.get(u["_id"], {}).get("status") != "resolved"],
        "examples": [{"source_post_id": p["source_post_id"], "unit_count": p.get("unit_count"),
            "products": [u["product_label"] for u in units if u["post_extraction_id"] == p["_id"]]} for p in posts[:20]]}


def enrich_families(db: Any, client: Any, run_id: str, *, model: str = "gpt-6-luna") -> dict:
    from .corpus_models import FamilyEnrichment, FamilyProbability, RequestAudit
    from .decision_extraction import FAMILY_INSTRUCTIONS
    from .durable_sensory import _call, _dump, _value
    from .tasting_cost_comparison import screening_questions
    questions = [q for q in screening_questions() if q.get("phase") is not None]
    for spec in questions:
        spec["question"]["instructions"] = f"Is family {spec['family']} explicitly described in the {spec['phase']}?"
    context = ("Evaluate only explicitly stated sensory evidence in the requested phase. Do not infer flavors or phase. Family definitions:\n" +
        "\n".join(f"{family.value}: {definition}" for family, definition in FAMILY_INSTRUCTIONS.items()))
    counts = Counter()
    for item in db.extraction_run_items.find({"run_id": run_id, "status": "complete"}):
        doc = db.submissions.find_one({"_id": item["source_id"]})
        source = source_from_submission(doc) if doc else None
        if not source or source_digest(source) != item["source_hash"]:
            counts["source_changed"] += 1
            continue
        for unit in db.review_units.find({"post_extraction_id": item["post_extraction_id"], "attribution_status": "clear"}):
            row = db.review_unit_sensory_evidence.find_one({"review_unit_id": unit["_id"]})
            if not row:
                continue
            if any(x.get("version") == "family-phase-unit-v1" and x.get("model") == model for x in row.get("family_enrichments", [])):
                counts["skipped"] += 1
                continue
            text = "\n\n".join(source.review_text[s["start"]:s["end"]] for s in unit["source_sections"])
            options = {"input": [{"role": "developer", "content": [{"type": "input_text", "text": context,
                        "prompt_cache_breakpoint": {"mode": "explicit"}}]},
                        {"role": "user", "content": [{"type": "input_text", "text": text}]}],
                       "extra_body": {"prompt_cache_options": {"mode": "explicit", "ttl": "30m"},
                                      "prompt_cache_key": "whiskey-family-" + digest({"model": model, "context": context})[:40]}}
            response, _, attempts = _call(client, model, text, questions, request_options=options)
            answers = {_value(a, "name"): a for a in _value(response, "answers", [])} if response is not None else {}
            values = []
            for spec in questions:
                answer = answers.get(spec["question"]["name"])
                probability = _value(answer, "probability")
                valid = isinstance(probability, (int, float)) and 0 <= probability <= 1
                values.append(FamilyProbability(family=spec["family"], phase=spec["phase"], probability=float(probability) if valid else None,
                    status="answered" if valid else "error" if response is None else "refused" if _value(answer, "type") == "refusal" else "missing",
                    raw=_dump(answer) if answer else None))
            audits = [RequestAudit(request_id=a.get("request_id"), method="decisions", model=model, input_tokens=a.get("input_tokens"),
                cached_input_tokens=a.get("cached_input_tokens"), cache_write_tokens=a.get("cache_write_tokens"), output_tokens=a.get("output_tokens"),
                estimated_cost_usd=a.get("estimated_cost_usd"), elapsed_ms=a["duration_ms"], status=a.get("status", "error"),
                error=a.get("error"), raw_usage=a.get("raw_usage")) for a in attempts]
            enrichment = FamilyEnrichment(version="family-phase-unit-v1", model=model,
                status="error" if response is None else "complete" if all(v.status == "answered" for v in values) else "partial", results=values, requests=audits)
            db.review_unit_sensory_evidence.update_one({"_id": row["_id"]}, {"$push": {"family_enrichments": enrichment.model_dump(mode="json")}})
            db.whiskey_sensory_profiles.update_many({"schema_version": VERSION, "evidence_ids": unit["_id"]}, {"$set": {"stale": True}})
            counts["errors" if response is None else "completed"] += 1
    return dict(counts)


def report_markdown(result: dict) -> str:
    lines = ["# Multi-review extraction report", "", f"Run: `{result['run_id']}`", "",
        f"- Source posts: {result['source_posts']}", f"- Review units: {result['units']}",
        f"- Post status: {result['post_status']}", f"- Units per post: {result['units_per_post']}",
        f"- Attribution: {result['attribution_status']}", f"- Identity: {result['identity_status']}",
        f"- Reused posts: {result['reused_posts']}",
        f"- Structured receipts linked: {result['requests']}; total attributed cost: ${result['estimated_cost_usd']:.4f}",
        f"- Incurred by this run: ${result['incurred_by_this_run_usd']:.4f}; receipts without a recorded run: ${result['unattributed_receipt_cost_usd']:.4f}",
        f"- Input / output tokens: {result['input_tokens']} / {result['output_tokens']} (cached input: {result['cached_input_tokens']})",
        f"- Median / p95 request time: {result['median_request_ms']} / {result['p95_request_ms']} ms",
        f"- Optional Decisions requests: {result['decisions_requests']}; estimated cost: ${result['decisions_estimated_cost_usd']:.4f}",
        "", "## Example posts", "", "| Source post ID | Units | Products |", "| --- | ---: | --- |"]
    for example in result["examples"]:
        products = "; ".join(str(x).replace("|", "\\|").replace("\n", " ") for x in example["products"])
        lines.append(f"| `{example['source_post_id']}` | {example['unit_count']} | {products} |")
    lines.extend(["", "## Posts with no review units", ""])
    lines.extend(f"- `{source_id}`" for source_id in result["zero_review_posts"])
    if not result["zero_review_posts"]:
        lines.append("None.")
    lines.extend(["", "## Attribution and identity queue", ""])
    for entry in result["review_queue"]:
        lines.append(f"- `{entry['source_post_id']}` / {entry['product_label']}: {'; '.join(entry['reasons'])}")
    if not result["review_queue"]:
        lines.append("No pending cases.")
    return "\n".join(lines) + "\n"
