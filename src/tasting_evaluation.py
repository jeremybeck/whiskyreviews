"""Evaluation helpers for paired structured/hybrid tasting shadow records."""

from __future__ import annotations

from collections import Counter
import statistics
from typing import Any, Iterable, Mapping

try:
    from .shadow_evaluation import summarize_method_metrics
    from .whiskey_tasting_ontology import CONCEPTS, ConceptLevel, FlavorFamily, family_for
except ImportError:  # pragma: no cover
    from shadow_evaluation import summarize_method_metrics  # type: ignore
    from whiskey_tasting_ontology import CONCEPTS, ConceptLevel, FlavorFamily, family_for  # type: ignore


def _metadata(row: Mapping[str, Any]) -> Mapping[str, Any]:
    return row.get("metadata", row)


def _observations(row: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    return list(_metadata(row).get("tasting_profile", {}).get("observations", []))


def _review_id(row: Mapping[str, Any]) -> str:
    source = row.get("source", {})
    return str(source.get("uuid") or _metadata(row).get("uuid") or row.get("_id"))


def _observation_set(row: Mapping[str, Any]) -> set[tuple[str, str]]:
    return {(str(item.get("phase")), str(item.get("concept_id"))) for item in _observations(row)}


def _family_set(row: Mapping[str, Any]) -> set[str]:
    result = set()
    for _, concept_id in _observation_set(row):
        try:
            family = family_for(concept_id)
            if family is not None:
                result.add(family.value)
        except (KeyError, ValueError):
            pass
    return result


def _jaccard(left: set[Any], right: set[Any]) -> float:
    return len(left & right) / len(left | right) if left or right else 1.0


def _latency_summary(values: Iterable[float]) -> dict[str, float | int | None]:
    ordered = sorted(float(value) for value in values if value is not None)
    if not ordered:
        return {"count": 0, "total_ms": 0.0, "mean_ms": None, "median_ms": None,
                "p90_ms": None, "p95_ms": None, "minimum_ms": None, "maximum_ms": None}

    def percentile(fraction: float) -> float:
        position = (len(ordered) - 1) * fraction
        lower = int(position)
        upper = min(lower + 1, len(ordered) - 1)
        weight = position - lower
        return ordered[lower] * (1 - weight) + ordered[upper] * weight

    return {
        "count": len(ordered), "total_ms": sum(ordered), "mean_ms": statistics.fmean(ordered),
        "median_ms": statistics.median(ordered), "p90_ms": percentile(0.90), "p95_ms": percentile(0.95),
        "minimum_ms": ordered[0], "maximum_ms": ordered[-1],
    }


def performance_summary(structured: Iterable[Mapping[str, Any]], hybrid: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    structured, hybrid = list(structured), list(hybrid)
    initial_decisions = [row.get("decisions", {}).get("whiskey_type", {}).get("latency_ms") for row in hybrid]
    region_decisions = [
        audit.get("latency_ms") for row in hybrid
        if (audit := row.get("decisions", {}).get("distillery_region", {})).get("answer_type") == "choice"
    ]
    decision_totals = [row.get("decision_metrics", {}).get("walltime_ms", 0) for row in hybrid]
    hybrid_structured = [row.get("structured_metrics", {}).get("walltime_ms", 0) for row in hybrid]
    baseline_structured = [row.get("structured_metrics", {}).get("walltime_ms", 0) for row in structured]
    return {
        "structured_baseline": _latency_summary(baseline_structured),
        "hybrid_initial_decisions": _latency_summary(initial_decisions),
        "hybrid_conditional_region_decisions": _latency_summary(region_decisions),
        "hybrid_all_decisions_per_review": _latency_summary(decision_totals),
        "hybrid_structured_outputs": _latency_summary(hybrid_structured),
        "hybrid_end_to_end": _latency_summary([
            decisions + generated for decisions, generated in zip(decision_totals, hybrid_structured)
        ]),
    }


def summarize_tasting_records(rows: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    rows = list(rows)
    family_counts: Counter[str] = Counter()
    concept_counts: Counter[str] = Counter()
    phase_counts: Counter[str] = Counter()
    level_counts: Counter[str] = Counter()
    other_count = invalid_count = projection_errors = 0
    total_observations = 0
    family_probabilities: dict[str, list[float]] = {family.value: [] for family in FlavorFamily}
    for row in rows:
        metadata = _metadata(row)
        for family, audit in row.get("decisions", {}).get("tasting_families", {}).items():
            raw = audit.get("raw_value")
            if family in family_probabilities and isinstance(raw, (int, float)):
                family_probabilities[family].append(float(raw))
        expected = {phase: [] for phase in ("nose", "palate", "finish")}
        for observation in _observations(row):
            total_observations += 1
            concept_id = str(observation.get("concept_id"))
            phase = str(observation.get("phase"))
            concept_counts[concept_id] += 1
            phase_counts[phase] += 1
            definition = CONCEPTS.get(concept_id)
            if definition is None:
                invalid_count += 1
                continue
            if definition.family is not None:
                family_counts[definition.family.value] += 1
            level_counts[definition.level.value] += 1
            other_count += definition.level is ConceptLevel.OTHER
            if phase in expected:
                expected[phase].append(concept_id)
        if sorted(set(expected["nose"])) != sorted(metadata.get("nose_tags", [])):
            projection_errors += 1
        if sorted(set(expected["palate"])) != sorted(metadata.get("palette_tags", [])):
            projection_errors += 1
        if sorted(set(expected["finish"])) != sorted(metadata.get("finish_tags", [])):
            projection_errors += 1
    return {
        "reviews": len(rows),
        "schema_validity_rate": (len(rows) - sum(bool(_metadata(row).get("validation_error")) for row in rows)) / len(rows) if rows else 0.0,
        "hierarchy_consistency_rate": 1 - invalid_count / total_observations if total_observations else 1.0,
        "legacy_projection_consistency_rate": 1 - projection_errors / (len(rows) * 3) if rows else 1.0,
        "observations": total_observations,
        "family_coverage": dict(sorted(family_counts.items())),
        "concept_coverage": dict(sorted(concept_counts.items())),
        "phase_distribution": dict(sorted(phase_counts.items())),
        "specificity_distribution": dict(sorted(level_counts.items())),
        "other_rate": other_count / total_observations if total_observations else 0.0,
        "family_probability_summary": {
            family: {
                "mean_probability": sum(values) / len(values) if values else None,
                "standard_deviation": statistics.pstdev(values) if len(values) > 1 else (0.0 if values else None),
                "review_count": len(values),
            }
            for family, values in family_probabilities.items()
        },
    }


def compare_tasting_modes(structured: Iterable[Mapping[str, Any]], hybrid: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    structured_by_id = {_review_id(row): row for row in structured}
    hybrid_by_id = {_review_id(row): row for row in hybrid}
    shared = sorted(structured_by_id.keys() & hybrid_by_id.keys())
    exact_observation = exact_family = 0
    observation_jaccard = family_jaccard = 0.0
    axis_fields = ("basic_tastes", "body", "textures", "heat", "astringency", "finish_length", "balance", "complexity")
    axis_matches: Counter[str] = Counter()
    for review_id in shared:
        left, right = structured_by_id[review_id], hybrid_by_id[review_id]
        left_obs, right_obs = _observation_set(left), _observation_set(right)
        left_families, right_families = _family_set(left), _family_set(right)
        exact_observation += left_obs == right_obs
        exact_family += left_families == right_families
        observation_jaccard += _jaccard(left_obs, right_obs)
        family_jaccard += _jaccard(left_families, right_families)
        left_profile = _metadata(left).get("tasting_profile", {})
        right_profile = _metadata(right).get("tasting_profile", {})
        for field in axis_fields:
            axis_matches[field] += left_profile.get(field) == right_profile.get(field)
    count = len(shared)
    return {
        "paired_reviews": count,
        "exact_observation_agreement": exact_observation / count if count else 0.0,
        "mean_observation_jaccard": observation_jaccard / count if count else 0.0,
        "exact_family_agreement": exact_family / count if count else 0.0,
        "mean_family_jaccard": family_jaccard / count if count else 0.0,
        "axis_agreement": {field: axis_matches[field] / count if count else 0.0 for field in axis_fields},
    }


def audit_candidates(structured: Iterable[Mapping[str, Any]], hybrid: Iterable[Mapping[str, Any]], *,
                     agreement_sample: int = 16, low_probability_ceiling: float = 0.70) -> dict[str, list[str]]:
    structured_by_id = {_review_id(row): row for row in structured}
    hybrid_by_id = {_review_id(row): row for row in hybrid}
    candidates: dict[str, list[str]] = {"disagreements": [], "other": [], "low_probability_admitted": [], "agreements": []}
    for review_id in sorted(structured_by_id.keys() & hybrid_by_id.keys()):
        left, right = structured_by_id[review_id], hybrid_by_id[review_id]
        if _observation_set(left) != _observation_set(right):
            candidates["disagreements"].append(review_id)
        elif len(candidates["agreements"]) < agreement_sample:
            candidates["agreements"].append(review_id)
        if any(CONCEPTS.get(concept_id) and CONCEPTS[concept_id].level is ConceptLevel.OTHER
               for _, concept_id in _observation_set(left) | _observation_set(right)):
            candidates["other"].append(review_id)
        audits = right.get("decisions", {}).get("tasting_families", {})
        if any(audit.get("accepted") and (audit.get("confidence") or 0) < low_probability_ceiling
               for audit in audits.values()):
            candidates["low_probability_admitted"].append(review_id)
    return candidates


def build_report(structured: list[Mapping[str, Any]], hybrid: list[Mapping[str, Any]], run: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "run": dict(run),
        "structured": summarize_tasting_records(structured),
        "hybrid": summarize_tasting_records(hybrid),
        "comparison": compare_tasting_modes(structured, hybrid),
        "metrics": {
            "structured": summarize_method_metrics(structured),
            "hybrid": summarize_method_metrics(hybrid),
        },
        "performance": performance_summary(structured, hybrid),
        "human_audit_candidates": audit_candidates(structured, hybrid),
        "interpretation_note": "Cross-mode agreement is not accuracy; wheel descriptors require human sensory judgment.",
    }


def markdown_report(report: Mapping[str, Any]) -> str:
    structured, hybrid, comparison = report["structured"], report["hybrid"], report["comparison"]
    lines = [
        "# Whiskey Tasting Ontology Pilot", "",
        f"Run ID: `{report['run'].get('run_id', '')}`  ",
        f"Ontology: `{report['run'].get('ontology_version', '')}`  ",
        f"Paired reviews: {comparison['paired_reviews']}", "",
        "## Quality and coverage", "",
        "| Measure | Structured | Hybrid |", "|---|---:|---:|",
        f"| Reviews | {structured['reviews']} | {hybrid['reviews']} |",
        f"| Observations | {structured['observations']} | {hybrid['observations']} |",
        f"| Hierarchy consistency | {structured['hierarchy_consistency_rate']:.1%} | {hybrid['hierarchy_consistency_rate']:.1%} |",
        f"| Legacy projection consistency | {structured['legacy_projection_consistency_rate']:.1%} | {hybrid['legacy_projection_consistency_rate']:.1%} |",
        f"| Other rate | {structured['other_rate']:.1%} | {hybrid['other_rate']:.1%} |", "",
        "## Cross-mode comparison", "",
        f"- Exact observation agreement: {comparison['exact_observation_agreement']:.1%}",
        f"- Mean observation Jaccard: {comparison['mean_observation_jaccard']:.3f}",
        f"- Exact family agreement: {comparison['exact_family_agreement']:.1%}",
        f"- Mean family Jaccard: {comparison['mean_family_jaccard']:.3f}", "",
        "Agreement is not accuracy. Audit every disagreement, every Other result, low-probability admitted families, and the sampled agreements.", "",
        "## Human-audit queue", "",
    ]
    for name, values in report["human_audit_candidates"].items():
        lines.append(f"- {name.replace('_', ' ').title()}: {len(values)}")
    lines.extend(["", "## Family coverage", ""])
    for family in FlavorFamily:
        lines.append(f"- {family.value.title()}: structured {structured['family_coverage'].get(family.value, 0)}, hybrid {hybrid['family_coverage'].get(family.value, 0)}")
    return "\n".join(lines) + "\n"


def _observation_lines(row: Mapping[str, Any]) -> list[str]:
    grouped: dict[str, list[str]] = {"nose": [], "palate": [], "finish": []}
    for observation in _observations(row):
        phase = str(observation.get("phase"))
        concept_id = str(observation.get("concept_id"))
        definition = CONCEPTS.get(concept_id)
        label = definition.label if definition else concept_id
        grouped.setdefault(phase, []).append(f"{label} (`{concept_id}`)")
    return [f"- {phase.title()}: {', '.join(values) if values else 'None'}" for phase, values in grouped.items()]


def markdown_examples_report(structured: Iterable[Mapping[str, Any]], hybrid: Iterable[Mapping[str, Any]], *,
                             run_id: str, maximum: int = 12) -> str:
    """Render representative paired records for qualitative human review."""
    structured_by_id = {_review_id(row): row for row in structured}
    hybrid_by_id = {_review_id(row): row for row in hybrid}
    candidates = audit_candidates(structured_by_id.values(), hybrid_by_id.values(), agreement_sample=maximum)
    reasons_by_id: dict[str, list[str]] = {}
    # Put rare/high-value cases first, then ordinary disagreements and agreements.
    ordered_buckets = ("other", "low_probability_admitted", "disagreements", "agreements")
    quotas = {"other": 3, "low_probability_admitted": 3, "disagreements": 4, "agreements": 2}
    selected: list[str] = []
    for bucket in ordered_buckets:
        for review_id in candidates[bucket]:
            reasons_by_id.setdefault(review_id, []).append(bucket.replace("_", " "))
            if review_id not in selected and sum(item in selected for item in candidates[bucket]) < quotas[bucket]:
                selected.append(review_id)
            if len(selected) >= maximum:
                break
        if len(selected) >= maximum:
            break
    # Fill any unused capacity deterministically from the paired corpus.
    for review_id in sorted(structured_by_id.keys() & hybrid_by_id.keys()):
        if review_id not in selected:
            selected.append(review_id)
        if len(selected) >= maximum:
            break

    lines = [
        "# Whiskey Tasting Pilot — Example Reviews", "",
        f"Run ID: `{run_id}`  ",
        f"Examples: {len(selected)}", "",
        "These examples are qualitative inspection material. Family probabilities are model-estimated evidence probabilities, not flavor intensity.", "",
    ]
    for number, review_id in enumerate(selected, start=1):
        left, right = structured_by_id[review_id], hybrid_by_id[review_id]
        source = right.get("source", left.get("source", {}))
        left_meta, right_meta = _metadata(left), _metadata(right)
        reasons = reasons_by_id.get(review_id, ["corpus sample"])
        title = source.get("title") or right_meta.get("whiskey_name") or left_meta.get("whiskey_name") or review_id
        review = str(source.get("review_text") or "").strip()
        if len(review) > 1200:
            review = review[:1197].rstrip() + "..."
        lines.extend([
            f"## {number}. {title}", "",
            f"Review ID: `{review_id}`  ",
            f"Selected because: {', '.join(sorted(set(reasons)))}", "",
            "### Source excerpt", "",
            *[f"> {line}" if line else ">" for line in review.splitlines()], "",
            "### Structured baseline", "",
            *_observation_lines(left), "",
            "### Hybrid", "",
            *_observation_lines(right), "",
            "### Hybrid family evidence", "",
            "| Family | Probability | Admitted |", "|---|---:|:---:|",
        ])
        family_audits = right.get("decisions", {}).get("tasting_families", {})
        for family in FlavorFamily:
            audit = family_audits.get(family.value, {})
            raw = audit.get("raw_value")
            probability = f"{float(raw):.3f}" if isinstance(raw, (int, float)) else "—"
            lines.append(f"| {family.value.title()} | {probability} | {'Yes' if audit.get('accepted') else 'No'} |")
        left_only = sorted(_observation_set(left) - _observation_set(right))
        right_only = sorted(_observation_set(right) - _observation_set(left))
        lines.extend([
            "", "### Difference", "",
            f"- Structured only: {', '.join(f'{phase}: `{concept}`' for phase, concept in left_only) or 'None'}",
            f"- Hybrid only: {', '.join(f'{phase}: `{concept}`' for phase, concept in right_only) or 'None'}",
            "", "---", "",
        ])
    return "\n".join(lines)
