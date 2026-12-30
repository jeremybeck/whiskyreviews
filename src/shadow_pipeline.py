"""MongoDB runner and per-whiskey shadow aggregation for the ontology pilot."""

from __future__ import annotations

import re
import statistics
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from typing import Any, Optional

try:
    from .decision_extraction import HybridWhiskeyExtractor
    from .whiskey_structures import ShadowReviewRecord, SourceReview
    from .whiskey_tasting_ontology import FlavorFamily
except ImportError:  # Allows execution as `python src/shadow_pipeline.py`.
    from decision_extraction import HybridWhiskeyExtractor  # type: ignore
    from whiskey_structures import ShadowReviewRecord, SourceReview  # type: ignore
    from whiskey_tasting_ontology import FlavorFamily  # type: ignore


def source_from_submission(document: Mapping[str, Any]) -> Optional[SourceReview]:
    text = document.get("selftext") or document.get("first_comment")
    if not text or not str(text).strip():
        return None
    rating = document.get("rating") or document.get("reviewer_rating")
    try:
        parsed_rating = int(float(str(rating).strip())) if rating is not None and str(rating).strip() else None
    except (TypeError, ValueError):
        parsed_rating = None
    if parsed_rating is not None and not 0 <= parsed_rating <= 100:
        parsed_rating = None
    return SourceReview(uuid=str(document["_id"]), user=document.get("user") or document.get("author") or document.get("redditor_name"),
                        rating=parsed_rating, review_text=str(text),
                        title=document.get("title"))


def persist_shadow_reviews(source_collection: Any, shadow_collection: Any, extractor: HybridWhiskeyExtractor,
                           *, limit: Optional[int] = None) -> dict[str, int]:
    """Upsert only to the shadow collection; legacy parsed records are never modified."""
    stats = Counter()
    for document in source_collection.find():
        if limit is not None and stats["seen"] >= limit:
            break
        stats["seen"] += 1
        source = source_from_submission(document)
        if source is None:
            stats["skipped"] += 1
            continue
        record = extractor.extract(source)
        payload = record.model_dump(mode="json")
        shadow_collection.replace_one({"_id": source.uuid}, {"_id": source.uuid, **payload}, upsert=True)
        stats["written"] += 1
    return dict(stats)


def _normalise_name(value: Optional[str]) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", (value or "").lower())).strip()


def _legacy_name_clusters(names: set[str], threshold: float = 0.15) -> dict[str, int]:
    """Reproduce the previous token-sort/ward clustering with deterministic input order."""
    ordered = sorted(names)
    if len(ordered) == 1:
        return {ordered[0]: 1}
    from thefuzz import fuzz
    try:
        # Match the historical notebook when the optional native dependency is
        # healthy.
        import numpy as np
        from scipy.cluster.hierarchy import fcluster, linkage
        from scipy.spatial.distance import pdist
        name_array = np.array(ordered, dtype=object).reshape(-1, 1)
        distances = pdist(name_array, lambda left, right: (100 - fuzz.token_sort_ratio(left[0], right[0])) / 100)
        clusters = fcluster(linkage(distances, method="ward"), t=threshold, criterion="distance")
        return dict(zip(ordered, clusters.tolist()))
    except ImportError:
        # A dependency-free fallback for hosts with an incompatible SciPy wheel.
        # It retains the same token-sort distance threshold, using connected
        # components rather than Ward linkage.
        parent = list(range(len(ordered)))
        def find(index: int) -> int:
            while parent[index] != index:
                parent[index] = parent[parent[index]]
                index = parent[index]
            return index
        def union(left: int, right: int) -> None:
            left, right = find(left), find(right)
            if left != right:
                parent[right] = left
        for left, name in enumerate(ordered):
            for right in range(left + 1, len(ordered)):
                if (100 - fuzz.token_sort_ratio(name, ordered[right])) / 100 <= threshold:
                    union(left, right)
        roots = {root: number for number, root in enumerate(sorted({find(index) for index in range(len(ordered))}), start=1)}
        return {name: roots[find(index)] for index, name in enumerate(ordered)}


def aggregate_shadow_whiskies(records: Iterable[ShadowReviewRecord], *, cluster_threshold: float = 0.15) -> list[dict[str, Any]]:
    """Aggregate with the existing fuzzy-name + age identity semantics."""
    records = list(records)
    clusters = _legacy_name_clusters({_normalise_name(record.metadata.whiskey_name) for record in records if _normalise_name(record.metadata.whiskey_name)}, cluster_threshold)
    groups: dict[tuple[int, Optional[int]], list[ShadowReviewRecord]] = defaultdict(list)
    for record in records:
        name = _normalise_name(record.metadata.whiskey_name)
        if name:
            groups[(clusters[name], record.metadata.age)].append(record)
    output = []
    for (cluster_id, age), items in groups.items():
        def modal(field: str) -> Any:
            values = [getattr(item.metadata, field) for item in items if getattr(item.metadata, field) is not None]
            return Counter(values).most_common(1)[0][0] if values else None

        def weighted(field: str) -> Any:
            support: dict[str, float] = defaultdict(float)
            for item in items:
                audit = getattr(item.decisions, field)
                if audit.accepted and audit.raw_value is not None:
                    support[str(audit.raw_value)] += audit.confidence or 0.0
            return max(support, key=support.get) if support else None

        family_evidence_profile = {}
        for family in FlavorFamily:
            audits = [item.decisions.tasting_families.get(family.value) for item in items]
            values = [float(audit.raw_value) for audit in audits
                      if audit is not None and isinstance(audit.raw_value, (int, float))]
            family_evidence_profile[family.value] = {
                "mean_probability": sum(values) / len(values) if values else None,
                "standard_deviation": statistics.pstdev(values) if len(values) > 1 else (0.0 if values else None),
                "minimum_probability": min(values) if values else None,
                "maximum_probability": max(values) if values else None,
                "admission_rate": sum(bool(audit and audit.accepted) for audit in audits) / len(items),
                "review_count": len(values),
            }

        identifier = f"{cluster_id}:{age if age is not None else 'nas'}"
        output.append({
            "_id": identifier, "whiskey_name": modal("whiskey_name"), "age": age,
            "year": modal("year"), "distillery": modal("distillery"),
            "whiskey_type": weighted("whiskey_type"), "whiskey_country_of_origin": weighted("whiskey_country_of_origin"),
            "distillery_region": weighted("distillery_region"), "is_blend": weighted("is_blend"),
            "nose_tags": sorted({tag for item in items for tag in item.metadata.nose_tags}),
            "palette_tags": sorted({tag for item in items for tag in item.metadata.palette_tags}),
            "finish_tags": sorted({tag for item in items for tag in item.metadata.finish_tags}),
            "tasting_family_evidence_profile": family_evidence_profile,
            "provenance": {"review_ids": [item.source.uuid for item in items], "review_count": len(items),
                           "pipeline_version": items[0].pipeline_version,
                           "decision_distributions": {field: [getattr(item.decisions, field).model_dump(mode="json") for item in items]
                                                      for field in ("whiskey_type", "whiskey_country_of_origin", "distillery_region", "is_blend")},
                           "tasting_family_decisions": {
                               family.value: [item.decisions.tasting_families[family.value].model_dump(mode="json")
                                              for item in items if family.value in item.decisions.tasting_families]
                               for family in FlavorFamily
                           }},
        })
    return output


def persist_shadow_whiskies(review_shadow_collection: Any, whiskey_shadow_collection: Any, *,
                            cluster_threshold: float = 0.15) -> int:
    """Materialize the per-whiskey shadow view into its own collection."""
    records = [ShadowReviewRecord.model_validate({key: value for key, value in document.items() if key != "_id"})
               for document in review_shadow_collection.find()]
    aggregates = aggregate_shadow_whiskies(records, cluster_threshold=cluster_threshold)
    for aggregate in aggregates:
        whiskey_shadow_collection.replace_one({"_id": aggregate["_id"]}, aggregate, upsert=True)
    return len(aggregates)


def run_shadow_pipeline(source_collection: Any, review_shadow_collection: Any, whiskey_shadow_collection: Any,
                        extractor: HybridWhiskeyExtractor, *, limit: Optional[int] = None,
                        cluster_threshold: float = 0.15) -> dict[str, int]:
    """Run both shadow materializations without modifying legacy collections."""
    stats = persist_shadow_reviews(source_collection, review_shadow_collection, extractor, limit=limit)
    stats["whiskies_written"] = persist_shadow_whiskies(review_shadow_collection, whiskey_shadow_collection,
                                                         cluster_threshold=cluster_threshold)
    return stats
