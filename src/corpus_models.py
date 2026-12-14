"""Typed structured-output evidence for the corpus pipeline.

These models are additive: historical Decisions records have a different schema.
"""
from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field, model_validator
from .durable_models import WhiskeyIdentityFacts
from .whiskey_tasting_ontology import (
    Astringency, Balance, BasicTaste, Body, Complexity, FinishLength, FlavorFamily,
    Heat, SensoryPhase, TastingConceptId, TastingObservation, Texture, WhiskeyTastingProfile,
)

CORPUS_SCHEMA_VERSION = "structured-corpus-v1"


class CoreAxes(BaseModel):
    basic_tastes: list[BasicTaste] = Field(default_factory=list)
    body: Body | None = None
    textures: list[Texture] = Field(default_factory=list)
    heat: Heat | None = None
    astringency: Astringency | None = None
    finish_length: FinishLength | None = None
    balance: Balance | None = None
    complexity: Complexity | None = None


class StructuredTastingExtraction(BaseModel):
    tasting: WhiskeyTastingProfile
    phases_described: list[SensoryPhase] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_phase_coverage(self):
        self.phases_described = list(dict.fromkeys(self.phases_described))
        if not {o.phase for o in self.tasting.observations}.issubset(self.phases_described):
            raise ValueError("Every observation must be attributed to a described phase")
        return self


class CombinedStructuredExtraction(StructuredTastingExtraction):
    identity: WhiskeyIdentityFacts


class RequestAudit(BaseModel):
    request_id: str | None = None
    method: str
    model: str
    input_tokens: int | None = Field(None, ge=0)
    cached_input_tokens: int | None = Field(None, ge=0)
    cache_write_tokens: int | None = Field(None, ge=0)
    output_tokens: int | None = Field(None, ge=0)
    estimated_cost_usd: float | None = Field(None, ge=0)
    elapsed_ms: float = Field(ge=0)
    status: Literal["success", "error"] = "success"
    error: str | None = None
    raw_usage: dict[str, Any] | None = None


class FamilyProbability(BaseModel):
    family: FlavorFamily
    phase: SensoryPhase
    probability: float | None = Field(None, ge=0, le=1)
    status: Literal["answered", "missing", "refused", "error"]
    raw: dict[str, Any] | None = None

    @model_validator(mode="after")
    def validate_probability(self):
        if (self.status == "answered") != (self.probability is not None):
            raise ValueError("Only answered probabilities may have a numeric value")
        return self


class FamilyEnrichment(BaseModel):
    version: str
    model: str
    status: Literal["complete", "partial", "error"] = "complete"
    results: list[FamilyProbability]
    requests: list[RequestAudit] = Field(default_factory=list)


class StructuredReviewEvidence(BaseModel):
    schema_version: Literal["structured-corpus-v1"] = CORPUS_SCHEMA_VERSION
    extraction_mode: Literal["structured"] = "structured"
    review_id: str
    source_hash: str
    model: str
    ontology_version: str
    extractor_version: str
    prompt_schema_hash: str
    observations: list[TastingObservation] = Field(default_factory=list)
    core_axes: CoreAxes = Field(default_factory=CoreAxes)
    phases_described: list[SensoryPhase] = Field(default_factory=list)
    family_enrichments: list[FamilyEnrichment] = Field(default_factory=list)
    requests: list[RequestAudit] = Field(default_factory=list)
    status: Literal["complete", "needs_segmentation", "refused", "error"]

    @model_validator(mode="after")
    def validate_observations(self):
        self.phases_described = list(dict.fromkeys(self.phases_described))
        seen = set()
        self.observations = [o for o in self.observations if not ((o.phase, o.concept_id) in seen or seen.add((o.phase, o.concept_id)))]
        if not {o.phase for o in self.observations}.issubset(self.phases_described):
            raise ValueError("Every observation must be attributed to a described phase")
        return self


class MentionStatistic(BaseModel):
    phase: SensoryPhase
    concept_id: TastingConceptId
    direct_mentions: int = Field(ge=0)
    rolled_up_mentions: int = Field(ge=0)
    all_review_count: int = Field(ge=0)
    phase_review_count: int = Field(ge=0)
    all_review_rate: float | None = Field(None, ge=0, le=1)
    phase_review_rate: float | None = Field(None, ge=0, le=1)


class AxisStatistic(BaseModel):
    axis: str
    value: str
    mentions: int = Field(ge=0)
    observed_count: int = Field(ge=0)


class FamilyProbabilitySummary(BaseModel):
    version: str
    model: str
    family: FlavorFamily
    phase: SensoryPhase
    mean_probability: float = Field(ge=0, le=1)
    evaluated_review_count: int = Field(ge=1)


class StructuredWhiskeyProfile(BaseModel):
    schema_version: Literal["structured-corpus-v1"] = CORPUS_SCHEMA_VERSION
    whiskey_id: str
    ontology_version: str
    extraction_fingerprint: str
    aggregation_version: str
    input_hash: str
    review_count: int = Field(ge=0)
    evidence_ids: list[str]
    concepts: list[MentionStatistic]
    families: list[MentionStatistic] = Field(default_factory=list)
    axes: list[AxisStatistic] = Field(default_factory=list)
    family_probability_summaries: list[FamilyProbabilitySummary] = Field(default_factory=list)
    stale: bool = False
