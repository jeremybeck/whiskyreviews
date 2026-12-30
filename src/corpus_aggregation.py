"""Pure mention aggregation for structured review evidence."""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable
import statistics
from typing import Any

from .corpus_models import AxisStatistic, FamilyProbabilitySummary, MentionStatistic, StructuredReviewEvidence
from .whiskey_tasting_ontology import CONCEPTS, SensoryPhase, TastingConceptId


def aggregate_mentions(records: Iterable[StructuredReviewEvidence]) -> list[MentionStatistic]:
    """Count direct and ancestor evidence once per review, retaining denominators."""
    direct: Counter[tuple[SensoryPhase, TastingConceptId]] = Counter()
    rolled: Counter[tuple[SensoryPhase, TastingConceptId]] = Counter()
    phases: Counter[SensoryPhase] = Counter()
    seen_reviews: set[str] = set()
    for evidence in records:
        if evidence.status != "complete":
            continue
        if evidence.review_id in seen_reviews:
            raise ValueError(f"Duplicate review evidence: {evidence.review_id}")
        seen_reviews.add(evidence.review_id)
        phases.update(set(evidence.phases_described))
        direct_set = {(o.phase, o.concept_id) for o in evidence.observations}
        rolled_set = set(direct_set)
        for phase, cid in direct_set:
            parent = CONCEPTS[cid].parent_id
            while parent is not None:
                rolled_set.add((phase, parent))
                parent = CONCEPTS[parent].parent_id
        direct.update(direct_set)
        rolled.update(rolled_set)
    total = len(seen_reviews)
    return [MentionStatistic(phase=phase, concept_id=cid.value,
        direct_mentions=direct[(phase, cid)], rolled_up_mentions=count,
        all_review_count=total, phase_review_count=phases[phase],
        all_review_rate=count / total if total else None,
        phase_review_rate=count / phases[phase] if phases[phase] else None)
        for (phase, cid), count in sorted(rolled.items(), key=lambda item: (item[0][0].value, item[0][1].value))]


def aggregate_axes(records: Iterable[StructuredReviewEvidence]) -> list[AxisStatistic]:
    counts: Counter[tuple[str, str]] = Counter()
    observed: Counter[str] = Counter()
    for record in records:
        if record.status != "complete":
            continue
        for axis, value in record.core_axes.model_dump(mode="json").items():
            values = value if isinstance(value, list) else ([] if value is None else [value])
            if values:
                observed[axis] += 1
                counts.update((axis, item) for item in set(values))
    return [AxisStatistic(axis=axis, value=value, mentions=count, observed_count=observed[axis])
            for (axis, value), count in sorted(counts.items())]


def aggregate_family_probabilities(records: Iterable[StructuredReviewEvidence]) -> list[FamilyProbabilitySummary]:
    groups = defaultdict(list)
    for record in records:
        for enrichment in record.family_enrichments:
            for result in enrichment.results:
                if result.status == "answered" and result.probability is not None:
                    groups[(enrichment.version, enrichment.model, result.family.value, result.phase.value)].append(result.probability)
    return [FamilyProbabilitySummary(version=version, model=model, family=family, phase=phase,
            mean_probability=statistics.mean(values), evaluated_review_count=len(values))
            for (version, model, family, phase), values in sorted(groups.items())]
