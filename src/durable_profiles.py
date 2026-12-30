"""Rebuild versioned whiskey profiles locally from review evidence."""
from __future__ import annotations

import statistics
from collections import defaultdict
from typing import Any

from .durable_identity import digest
from .durable_models import WhiskeySensoryProfile
from .shadow_pipeline import source_from_submission
from .whiskey_tasting_ontology import CONCEPTS, TastingConceptId

AGGREGATION_VERSION = "mean-probability-v1"


def rebuild_profiles(db: Any, *, model: str, question_set: str, threshold: float = 0.5) -> list[dict[str, Any]]:
    if not 0 <= threshold <= 1:
        raise ValueError("threshold must be between 0 and 1")
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for identity in db.review_identities.find({"status": "resolved", "whiskey_id": {"$ne": None}}):
        if identity.get("facts", {}).get("multiple_products"):
            continue
        document = db.submissions.find_one({"_id": identity["review_id"]})
        if not document:
            continue
        source = source_from_submission(document)
        if source is None:
            continue
        source_hash = digest({"review_text": source.review_text, "preprocessing": "review-text-v1"})
        evidence = db.review_sensory_evidence.find_one({"review_id": identity["review_id"], "source_hash": source_hash,
                                                       "model": model, "question_set": question_set})
        if evidence and any(answer.get("status") == "answered" for answer in evidence.get("answers", [])):
            groups[identity["whiskey_id"]].append(evidence)
    results = []
    for whiskey_id, records in groups.items():
        values: dict[tuple[str, str], list[float]] = defaultdict(list)
        axes: dict[tuple[str, str], list[float]] = defaultdict(list)
        inconsistencies = 0
        for evidence in records:
            row = {(a.get("phase"), a.get("concept_id")): a["probability"] for a in evidence.get("answers", [])
                   if a.get("status") == "answered" and a.get("concept_id") and a.get("probability") is not None}
            for (phase, cid), probability in row.items():
                values[(phase, cid)].append(probability)
                parent = CONCEPTS[TastingConceptId(cid)].parent_id
                if parent and (phase, parent.value) in row and probability > row[(phase, parent.value)]:
                    inconsistencies += 1
            for answer in evidence.get("answers", []):
                if answer.get("status") != "answered" or not answer.get("axis"):
                    continue
                axis = answer["axis"]
                if answer.get("probability") is not None:
                    axes[(axis, answer.get("axis_value", ""))].append(answer["probability"])
                elif answer.get("choice"):
                    raw = answer.get("raw") or {}
                    for item in raw.get("probabilities", []) or []:
                        if isinstance(item, dict) and item.get("value") is not None and item.get("probability") is not None:
                            axes[(axis, str(item["value"]))].append(float(item["probability"]))
        concepts = [{"phase": phase, "concept_id": cid, "mean_probability": statistics.mean(vals),
                     "standard_deviation": statistics.pstdev(vals) if len(vals) > 1 else 0.0,
                     "evaluated_review_count": len(vals)} for (phase, cid), vals in sorted(values.items())]
        axis_values = [{"axis": axis, "value": value, "mean_probability": statistics.mean(vals),
                        "evaluated_review_count": len(vals)} for (axis, value), vals in sorted(axes.items())]
        tags: dict[str, list[str]] = {}
        for phase in ("nose", "palate", "finish"):
            accepted = {c["concept_id"] for c in concepts if c["phase"] == phase and c["mean_probability"] >= threshold}
            ancestors = set()
            for cid in accepted:
                parent = CONCEPTS[TastingConceptId(cid)].parent_id
                while parent:
                    ancestors.add(parent.value)
                    parent = CONCEPTS[parent].parent_id
            tags[phase + "_tags"] = sorted(accepted - ancestors)
        ids = sorted(str(record["_id"]) for record in records)
        input_hash = digest({"evidence_ids": ids, "threshold": threshold})
        profile = WhiskeySensoryProfile(whiskey_id=whiskey_id, model=model, question_set=question_set,
                                        aggregation_version=AGGREGATION_VERSION, input_hash=input_hash,
                                        review_count=len(records), evidence_ids=ids, concepts=concepts, axes=axis_values,
                                        tags=tags, hierarchy_inconsistencies=inconsistencies)
        key = {"whiskey_id": whiskey_id, "model": model, "question_set": question_set,
               "aggregation_version": AGGREGATION_VERSION, "input_hash": input_hash}
        db.whiskey_sensory_profiles.update_many({"whiskey_id": whiskey_id, "model": model, "question_set": question_set}, {"$set": {"stale": True}})
        db.whiskey_sensory_profiles.update_one(key, {"$set": profile.model_dump(mode="json") | {"threshold": threshold}}, upsert=True)
        results.append(profile.model_dump(mode="json"))
    return results
