"""Canonical ontology and audit records for whiskey metadata extraction."""

from __future__ import annotations

from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field, computed_field

try:
    from .whiskey_tasting_ontology import FlavorFamily, ONTOLOGY_VERSION, SensoryPhase, WhiskeyTastingProfile
except ImportError:  # pragma: no cover
    from whiskey_tasting_ontology import FlavorFamily, ONTOLOGY_VERSION, SensoryPhase, WhiskeyTastingProfile  # type: ignore


class WhiskeyType(str, Enum):
    Rye = "Rye"
    Bourbon = "Bourbon"
    Scotch = "Scotch"
    Irish = "Irish"
    Japanese = "Japanese"
    Other = "Other"


class DistilleryRegion(str, Enum):
    HIGHLANDS = "Highlands"
    LOWLANDS = "Lowlands"
    SPEYSIDE = "Speyside"
    ISLAY = "Islay"
    CAMPBELTOWN = "Campbeltown"
    KENTUCKY = "Kentucky"
    TENNESSEE = "Tennessee"
    OTHER_USA = "Other USA"
    IRELAND = "Ireland"
    JAPAN = "Japan"
    CANADA = "Canada"
    INDIA = "India"
    AUSTRALIA = "Australia"
    WALES = "Wales"
    OTHER = "Other"


class DistilleryCountry(str, Enum):
    SCOTLAND = "Scotland"
    UNITED_STATES = "United States"
    IRELAND = "Ireland"
    JAPAN = "Japan"
    CANADA = "Canada"
    INDIA = "India"
    AUSTRALIA = "Australia"
    WALES = "Wales"
    OTHER = "Other"


class OpenTextMetadata(BaseModel):
    """Only fields that cannot be represented by a fixed decision choice."""

    year: Optional[int] = Field(None, description="Bottling year when stated in the review")
    whiskey_name: Optional[str] = Field(None, description="Product name without producer or age")
    age: Optional[int] = Field(None, description="Age statement in years")
    distillery: Optional[str] = Field(None, description="Producer or bottler")
    tasting_profile: WhiskeyTastingProfile = Field(default_factory=WhiskeyTastingProfile)

    @computed_field
    @property
    def ontology_version(self) -> str:
        return ONTOLOGY_VERSION

    @computed_field
    @property
    def nose_tags(self) -> list[str]:
        return self.tasting_profile.legacy_tags(SensoryPhase.NOSE)

    @computed_field
    @property
    def palette_tags(self) -> list[str]:
        """Historical misspelling retained as a deterministic compatibility projection."""
        return self.tasting_profile.legacy_tags(SensoryPhase.PALATE)

    @computed_field
    @property
    def finish_tags(self) -> list[str]:
        return self.tasting_profile.legacy_tags(SensoryPhase.FINISH)


class Whiskey(OpenTextMetadata):
    whiskey_country_of_origin: Optional[DistilleryCountry] = None
    distillery_region: Optional[DistilleryRegion] = None
    is_blend: Optional[bool] = None
    whiskey_type: Optional[WhiskeyType] = None


class SourceReview(BaseModel):
    """Facts copied from the source document; they are never model-generated."""

    uuid: str
    user: Optional[str] = None
    rating: Optional[int] = Field(None, ge=0, le=100)
    review_text: str
    title: Optional[str] = None


class WhiskeyReview(Whiskey):
    uuid: str
    user: Optional[str] = None
    rating: Optional[int] = Field(None, ge=0, le=100)


class DecisionAudit(BaseModel):
    """The raw result and acceptance state of one Decisions API question."""

    question: str
    answer_type: str
    raw_value: Optional[Any] = None
    confidence: Optional[float] = Field(None, ge=0, le=1)
    probabilities: dict[str, float] = Field(default_factory=dict)
    accepted: bool = False
    acceptance_threshold: Optional[float] = Field(None, ge=0, le=1)
    model: str
    prompt_version: str
    latency_ms: Optional[float] = Field(None, ge=0)


class OntologyDecisions(BaseModel):
    whiskey_type: DecisionAudit
    whiskey_country_of_origin: DecisionAudit
    is_blend: DecisionAudit
    distillery_region: DecisionAudit
    tasting_families: dict[str, DecisionAudit] = Field(default_factory=dict)


class MethodMetrics(BaseModel):
    """Observed provider usage and an estimated token-billed cost for one method."""

    requests: int = 0
    walltime_ms: float = 0.0
    input_tokens: int = 0
    cached_input_tokens: int = 0
    cache_write_tokens: int = 0
    output_tokens: int = 0
    reasoning_tokens: int = 0
    total_tokens: int = 0
    estimated_cost_usd: float = 0.0


class ShadowReviewRecord(BaseModel):
    """Review-level output persisted in the shadow collection."""

    source: SourceReview
    metadata: WhiskeyReview
    decisions: OntologyDecisions
    pipeline_version: str
    structured_model: str
    decision_model: str
    extraction_mode: str = "hybrid"
    ontology_version: str = ONTOLOGY_VERSION
    structured_latency_ms: Optional[float] = Field(None, ge=0)
    decision_metrics: MethodMetrics = Field(default_factory=MethodMetrics)
    structured_metrics: MethodMetrics = Field(default_factory=MethodMetrics)
    created_at: str

    @computed_field
    @property
    def tasting_family_probabilities(self) -> dict[str, Optional[float]]:
        """Unthresholded positive evidence probabilities for radar-style consumers."""
        output: dict[str, Optional[float]] = {}
        for family in FlavorFamily:
            audit = self.decisions.tasting_families.get(family.value)
            raw = audit.raw_value if audit else None
            output[family.value] = float(raw) if isinstance(raw, (int, float)) else None
        return output


class LegacyStructuredReviewRecord(BaseModel):
    """One-call, enum-constrained Structured Outputs baseline result."""

    source: SourceReview
    metadata: WhiskeyReview
    pipeline_version: str
    structured_model: str
    extraction_mode: str = "structured"
    ontology_version: str = ONTOLOGY_VERSION
    structured_latency_ms: Optional[float] = Field(None, ge=0)
    structured_metrics: MethodMetrics = Field(default_factory=MethodMetrics)
    created_at: str
