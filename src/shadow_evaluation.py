"""Comparison and audit-sampling helpers for shadow extraction results."""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any, Iterable, Mapping

ONTOLOGY_FIELDS = ("whiskey_type", "whiskey_country_of_origin", "distillery_region", "is_blend")


def summarize_method_metrics(shadow: Iterable[Mapping[str, Any]]) -> dict[str, dict[str, float | int]]:
    """Sum persisted provider usage, estimated cost, and wall time by method."""
    totals: dict[str, Counter] = {"decisions": Counter(), "structured_outputs": Counter()}
    metric_keys = ("requests", "walltime_ms", "input_tokens", "cached_input_tokens", "cache_write_tokens",
                   "output_tokens", "reasoning_tokens", "total_tokens", "estimated_cost_usd")
    for row in shadow:
        for report_name, record_name in (("decisions", "decision_metrics"), ("structured_outputs", "structured_metrics")):
            metrics = row.get(record_name, {})
            for key in metric_keys:
                totals[report_name][key] += metrics.get(key, 0) or 0
    return {name: dict(values) for name, values in totals.items()}


def compare_records(legacy: Iterable[Mapping[str, Any]], shadow: Iterable[Mapping[str, Any]]) -> dict[str, dict[str, float | int]]:
    # Legacy documents use a Mongo ObjectId for `_id`; the submission UUID is
    # the stable cross-collection join key.
    legacy_by_id = {
        str(row.get("uuid") or row.get("source", {}).get("uuid") or row.get("_id")): row
        for row in legacy
    }
    result: dict[str, dict[str, float | int]] = {}
    for field in ONTOLOGY_FIELDS:
        total = covered = agreements = compared = 0
        for row in shadow:
            total += 1
            metadata = row.get("metadata", row)
            value = metadata.get(field)
            if value is not None:
                covered += 1
            prior = legacy_by_id.get(str(metadata.get("uuid") or row.get("uuid") or row.get("_id")))
            # The legacy extractor misspelled this field in some records.
            prior_metadata = prior.get("metadata", prior) if prior else {}
            legacy_value = prior_metadata.get(field) if prior else None
            if field == "distillery_region" and legacy_value is None and prior:
                legacy_value = prior_metadata.get("disillery_region")
            if prior and value is not None and legacy_value is not None:
                compared += 1
                agreements += value == legacy_value
        result[field] = {"total": total, "coverage": covered / total if total else 0.0,
                         "compared": compared, "agreement": agreements / compared if compared else 0.0}
    return result


def audit_strata(shadow: Iterable[Mapping[str, Any]], *, per_stratum: int = 25) -> dict[str, list[Mapping[str, Any]]]:
    """Deterministic candidates for high/low confidence and abstention review."""
    strata: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in shadow:
        decisions = row.get("decisions", {})
        for field in ONTOLOGY_FIELDS:
            audit = decisions.get(field, {})
            if audit.get("raw_value") is None or not audit.get("accepted"):
                bucket = f"{field}:abstained"
            elif (audit.get("confidence") or 0) < 0.8:
                bucket = f"{field}:low_confidence"
            else:
                bucket = f"{field}:high_confidence"
            if len(strata[bucket]) < per_stratum:
                strata[bucket].append(row)
    return dict(strata)
