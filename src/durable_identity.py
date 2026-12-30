"""Conservative canonical identity resolution and migration helpers."""
from __future__ import annotations

import hashlib
import json
import re
import time
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from .durable_models import CanonicalWhiskey, ReviewIdentity, WhiskeyIdentityFacts
from .decision_extraction import REGIONS_BY_COUNTRY
from .whiskey_structures import DistilleryRegion
from .shadow_pipeline import source_from_submission

IDENTITY_VERSION = "identity-v1"
SIGNATURE_FIELDS = ("whiskey_name", "expression", "distillery", "bottler", "age", "age_status",
                    "bottling_year", "vintage_year", "batch", "cask", "abv")


def valid_country_region(facts: WhiskeyIdentityFacts) -> bool:
    """Other is an explicit out-of-taxonomy value for any known country."""
    return (not facts.country or not facts.region or facts.region == DistilleryRegion.OTHER
            or facts.region in REGIONS_BY_COUNTRY.get(facts.country, []))


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str, separators=(",", ":")).encode()).hexdigest()


def normalise(value: str | None) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", (value or "").casefold())).strip()


def source_hash(source: Any) -> str:
    return digest({"title": source.title, "text": source.review_text})


def signature(facts: WhiskeyIdentityFacts) -> str:
    values = facts.model_dump(mode="json")
    return digest({key: normalise(values[key]) if isinstance(values[key], str) else values[key]
                   for key in SIGNATURE_FIELDS})


def facts_from_legacy(document: dict[str, Any]) -> WhiskeyIdentityFacts:
    row = document.get("metadata", document)
    data = {"whiskey_name": row.get("whiskey_name"), "distillery": row.get("distillery"),
            "bottler": row.get("bottler"), "expression": row.get("expression"), "age": row.get("age"),
            "age_status": "stated" if row.get("age") is not None else "unknown",
            "bottling_year": row.get("year"), "vintage_year": row.get("vintage_year"),
            "batch": row.get("batch"), "cask": row.get("cask"), "abv": row.get("abv"),
            "whiskey_type": row.get("whiskey_type"), "country": row.get("whiskey_country_of_origin"),
            "region": row.get("distillery_region") or row.get("disillery_region"), "is_blend": row.get("is_blend")}
    # Historical records contain values outside the modern taxonomy. Preserve the
    # source separately, but do not let one invalid field discard other facts.
    for field in ("whiskey_type", "country", "region"):
        try:
            WhiskeyIdentityFacts.model_validate({field: data[field]})
        except ValueError:
            data[field] = None
    try:
        return WhiskeyIdentityFacts.model_validate(data)
    except ValueError:
        return WhiskeyIdentityFacts(whiskey_name=row.get("whiskey_name"))


def compatible(a: WhiskeyIdentityFacts, b: WhiskeyIdentityFacts) -> bool:
    from .identity_rules import compare
    return not compare(a, b).hard_conflicts


def distinct_release(a: WhiskeyIdentityFacts, b: WhiskeyIdentityFacts) -> bool:
    """Only distinguish releases when the producer matches and both values are stated."""
    from .identity_rules import normalize_producer
    same_producer = any(normalize_producer(getattr(a, field), field) and normalize_producer(getattr(a, field), field) == normalize_producer(getattr(b, field), field)
                        for field in ("distillery", "bottler"))
    if not same_producer:
        return False
    av, bv = a.model_dump(mode="json"), b.model_dump(mode="json")
    # Free-form expression/cask wording and ABV rounding do not reliably prove
    # two releases are distinct. Leave those cases pending instead of creating
    # duplicate canonical records.
    for field in ("age", "age_status", "bottling_year", "vintage_year", "batch"):
        left, right = av[field], bv[field]
        if field == "age_status" and "unknown" in (left, right):
            continue
        if left is not None and right is not None:
            if isinstance(left, str) and isinstance(right, str):
                if normalise(left) != normalise(right):
                    return True
            elif left != right:
                return True
    return False


def init_indexes(db: Any) -> None:
    db.canonical_whiskeys.create_index("signature", unique=True)
    db.canonical_whiskeys.create_index("normalized_aliases")
    db.review_identities.create_index("review_id", unique=True)
    db.review_sensory_evidence.create_index([("review_id", 1), ("source_hash", 1), ("model", 1), ("question_set", 1)], unique=True)
    db.whiskey_sensory_profiles.create_index([("whiskey_id", 1), ("model", 1), ("question_set", 1), ("aggregation_version", 1), ("input_hash", 1)], unique=True)
    db.extraction_runs.create_index("run_id", unique=True)


def legacy_candidates(db: Any, review_id: str) -> list[tuple[WhiskeyIdentityFacts, dict[str, Any]]]:
    output = []
    for collection in ("parsed_reviews", "parsed_reviews_tasting_hybrid_shadow", "parsed_reviews_tasting_structured_shadow",
                       "parsed_reviews_decision_shadow", "parsed_reviews_legacy_enum_shadow"):
        for row in db[collection].find({"$or": [{"uuid": review_id}, {"source.uuid": review_id}, {"_id": review_id}]}):
            facts = facts_from_legacy(row)
            if facts.whiskey_name:
                output.append((facts, {"collection": collection, "document_id": str(row.get("_id"))}))
    return output


def set_identity(db: Any, record: ReviewIdentity) -> None:
    previous = db.review_identities.find_one({"review_id": record.review_id})
    if previous:
        record.history = previous.get("history", []) + [{"at": now(), "previous_whiskey_id": previous.get("whiskey_id"),
                                                          "previous_status": previous.get("status"),
                                                          "previous_facts": previous.get("facts"),
                                                          "previous_source_hash": previous.get("source_hash"), "method": record.method}]
        old_id = previous.get("whiskey_id")
        if old_id:
            db.whiskey_sensory_profiles.update_many({"whiskey_id": old_id}, {"$set": {"stale": True}})
    if record.whiskey_id:
        db.whiskey_sensory_profiles.update_many({"whiskey_id": record.whiskey_id}, {"$set": {"stale": True}})
    db.review_identities.replace_one({"review_id": record.review_id}, record.model_dump(mode="json"), upsert=True)


def resolve(db: Any, source: Any, facts: WhiskeyIdentityFacts, provenance: list[dict[str, Any]], *, apply: bool, reason: str | None = None) -> ReviewIdentity:
    existing = db.review_identities.find_one({"review_id": source.uuid})
    shash = source_hash(source)
    if existing:
        result = ReviewIdentity.model_validate(existing)
        if result.source_hash != shash:
            result.status, result.reason = "stale", "source changed; identity requires review"
            if apply and existing.get("status") != "stale":
                set_identity(db, result)
            return result
        if result.status != "pending" or result.facts.whiskey_name or not facts.whiskey_name:
            return result
    if facts.multiple_products:
        reason = "multiple products require review"
    if not valid_country_region(facts):
        reason = "country and region conflict"
    from .identity_rules import has_identity_anchor
    if not normalise(facts.whiskey_name):
        reason = "missing product name"
    elif not has_identity_anchor(facts):
        reason = reason or "missing distillery or bottler"
    sig = signature(facts)
    candidates = list(db.canonical_whiskeys.find({"normalized_aliases": normalise(facts.whiskey_name)})) if facts.whiskey_name else []
    from .identity_rules import semantic_exact, producer_lookup_pattern
    exacts = [c for c in candidates if semantic_exact(facts.model_copy(update={"whiskey_name": c.get("facts", {}).get("whiskey_name")}),
                                                      WhiskeyIdentityFacts.model_validate(c['facts']))]
    exact = exacts[0] if len(exacts) == 1 else None
    if len(exacts) > 1:
        reason = reason or "multiple exact canonical candidates require review"
    if not candidates and not reason:
        from thefuzz import fuzz
        producers = [{f"facts.{field}": producer_lookup_pattern(getattr(facts, field), field)}
                     for field in ("distillery", "bottler") if getattr(facts, field)]
        if producers:
            from .identity_rules import fuzzy_release_conflict
            possible = [item for item in db.canonical_whiskeys.find({"$or": producers})
                        if fuzz.token_sort_ratio(normalise(facts.whiskey_name),
                                                 normalise(item.get("facts", {}).get("whiskey_name"))) >= 85
                        and not fuzzy_release_conflict(facts, WhiskeyIdentityFacts.model_validate(item['facts']))]
            if possible:
                reason = "fuzzy-only name match requires review"
                provenance = provenance + [{"collection": "canonical_whiskeys", "document_id": item["whiskey_id"],
                                            "relationship": "fuzzy_candidate"} for item in possible]
    # Missing release details cannot act as a wildcard to a known release.
    if not exact and candidates and any(compatible(facts, WhiskeyIdentityFacts.model_validate(c["facts"])) for c in candidates):
        reason = reason or "possible match has missing identity or release details"
    if not exact and candidates and not reason and not all(
        distinct_release(facts, WhiskeyIdentityFacts.model_validate(c["facts"])) for c in candidates
    ):
        reason = "same alias has conflicting identity or release details"
    identifier = exact.get("whiskey_id") if exact else None
    if not reason and not exact and apply:
        identifier = str(uuid4())
        canonical = CanonicalWhiskey(whiskey_id=identifier, signature=sig, facts=facts,
                                     aliases=[facts.whiskey_name], provenance=provenance)
        payload = canonical.model_dump(mode="json")
        payload["normalized_aliases"] = [normalise(facts.whiskey_name)]
        db.canonical_whiskeys.update_one({"signature": sig}, {"$setOnInsert": payload}, upsert=True)
        identifier = db.canonical_whiskeys.find_one({"signature": sig})["whiskey_id"]
    status = "resolved" if not reason and (identifier or not apply) else "pending"
    result = ReviewIdentity(review_id=source.uuid, whiskey_id=identifier, facts=facts, status=status,
                            reason=reason, method="exact" if exact else "legacy_candidate", source_hash=shash, provenance=provenance)
    if apply:
        set_identity(db, result)
    return result


def migrate_one(db: Any, document: dict[str, Any], *, apply: bool = False, client: Any = None, model: str = "gpt-6-luna") -> ReviewIdentity | None:
    source = source_from_submission(document)
    if source is None:
        return None
    current = db.review_identities.find_one({"review_id": source.uuid})
    if current:
        prior = ReviewIdentity.model_validate(current)
        attempted = any(item.get("identity_version") == IDENTITY_VERSION for item in prior.provenance)
        if prior.source_hash != source_hash(source) or prior.status != "pending" or prior.facts.whiskey_name or client is None or attempted:
            return resolve(db, source, prior.facts, prior.provenance, apply=apply)
    rows = legacy_candidates(db, source.uuid)
    if not rows and document.get("whiskey_name"):
        rows = [(facts_from_legacy(document), {"collection": "submissions", "document_id": source.uuid})]
    reason = None
    if rows:
        facts, _ = rows[0]
        if facts.age is None and re.search(r"\b(?:nas|no age statement)\b", f"{source.title or ''}\n{source.review_text}", re.IGNORECASE):
            facts = facts.model_copy(update={"age_status": "nas"})
        if any(not compatible(facts, candidate) for candidate, _ in rows[1:]):
            reason = "conflicting historical identity facts"
        provenance = [p for _, p in rows]
        for candidate in db.whiskies.find({"whiskey_name": facts.whiskey_name}).limit(20):
            provenance.append({"collection": "whiskies", "document_id": str(candidate.get("_id")), "relationship": "candidate_only"})
    elif client is not None:
        prompt = ("Extract identity of the one reviewed whiskey using only stated facts. Distinguish the distillery from an "
                  "independent bottler. Preserve age status, bottling and vintage years, batch, cask and ABV. "
                  "Set multiple_products true for multiple reviewed products; use null for unsupported values. "
                  f"Title: {source.title or ''}\nReview:\n{source.review_text}")
        started = time.perf_counter()
        response = client.responses.parse(model=model, input=prompt, text_format=WhiskeyIdentityFacts)
        elapsed = (time.perf_counter() - started) * 1000
        if response.output_parsed is None:
            raise ValueError("identity: structured output missing or refused")
        facts = WhiskeyIdentityFacts.model_validate(response.output_parsed)
        from .decision_extraction import PRICE_PER_MILLION, _metrics
        metrics = _metrics(response, elapsed, model, "structured_outputs").model_dump(mode="json")
        if model not in PRICE_PER_MILLION.get("structured_outputs", {}):
            metrics["estimated_cost_usd"] = None
        provenance = [{"collection": "submissions", "document_id": source.uuid, "model": model,
                       "identity_version": IDENTITY_VERSION, "metrics": metrics}]
    else:
        facts, provenance = WhiskeyIdentityFacts(), []
    return resolve(db, source, facts, provenance, apply=apply, reason=reason)
