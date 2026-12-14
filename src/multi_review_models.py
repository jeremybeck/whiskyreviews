"""Models and verified source attribution for multi-whiskey posts."""
from __future__ import annotations

from typing import Any, Literal
from uuid import NAMESPACE_URL, uuid5

from pydantic import BaseModel, Field, model_validator

from .durable_models import WhiskeyIdentityFacts
from .corpus_models import CoreAxes, FamilyEnrichment
from .whiskey_tasting_ontology import SensoryPhase, TastingObservation, WhiskeyTastingProfile


class SourceLocator(BaseModel):
    start_quote: str = Field(min_length=1)
    end_quote: str = Field(min_length=1)


class SourceSpan(BaseModel):
    start: int = Field(ge=0)
    end: int = Field(gt=0)

    @model_validator(mode="after")
    def validate_range(self):
        if self.end <= self.start:
            raise ValueError("Source span must have positive length")
        return self


class ExtractedWhiskeyReview(BaseModel):
    product_label: str = Field(min_length=1)
    identity: WhiskeyIdentityFacts
    tasting: WhiskeyTastingProfile
    phases_described: list[SensoryPhase] = Field(default_factory=list)
    source_sections: list[SourceLocator] = Field(default_factory=list)
    attribution_status: Literal["clear", "needs_review"]
    review_reasons: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_phase_coverage(self):
        self.phases_described = list(dict.fromkeys(self.phases_described))
        if not {o.phase for o in self.tasting.observations}.issubset(self.phases_described):
            raise ValueError("Every observation must belong to a described phase")
        return self


class ExtractedPost(BaseModel):
    reviews: list[ExtractedWhiskeyReview] = Field(default_factory=list)


class PostExtraction(BaseModel):
    id: str = Field(alias="_id")
    source_post_id: str
    source_hash: str
    fingerprint: str
    model: str
    schema_version: str
    status: Literal["pending", "received", "materializing", "complete"]
    receipt_id: str | None = None
    unit_count: int | None = Field(None, ge=0)


class ReviewUnit(BaseModel):
    id: str = Field(alias="_id")
    post_extraction_id: str
    source_post_id: str
    source_hash: str
    ordinal: int = Field(ge=0)
    product_label: str
    source_sections: list[SourceSpan]
    attribution_status: Literal["clear", "needs_review"]
    review_reasons: list[str]
    created_at: str


class ReviewUnitIdentity(BaseModel):
    review_unit_id: str
    source_post_id: str
    whiskey_id: str | None
    status: Literal["resolved", "pending"]
    reason: str | None
    facts: WhiskeyIdentityFacts
    method: str
    history: list[dict[str, Any]] = Field(default_factory=list)
    created_at: str


class ReviewUnitSensoryEvidence(BaseModel):
    review_unit_id: str
    post_extraction_id: str
    source_post_id: str
    source_hash: str
    model: str
    fingerprint: str
    ontology_version: str
    observations: list[TastingObservation]
    core_axes: CoreAxes
    phases_described: list[SensoryPhase]
    receipt_id: str | None
    family_enrichments: list[FamilyEnrichment] = Field(default_factory=list)
    created_at: str


class RequestReceipt(BaseModel):
    id: str = Field(alias="_id")
    post_extraction_id: str
    run_id: str | None = None
    model: str
    method: str
    request_id: str | None
    metrics: dict[str, Any]
    raw_usage: dict[str, Any]
    raw_response: dict[str, Any] | None = None
    raw_archive: dict[str, Any] | None = None
    created_at: str


def review_unit_id(post_extraction_id: str, ordinal: int) -> str:
    if ordinal < 0:
        raise ValueError("Unit ordinal must be nonnegative")
    return str(uuid5(NAMESPACE_URL, f"whiskey-review-unit:{post_extraction_id}:{ordinal}"))


def resolve_locator(text: str, locator: SourceLocator) -> SourceSpan | None:
    """Only accept anchors with a unique occurrence and valid order."""
    start = text.find(locator.start_quote)
    end = text.find(locator.end_quote)
    if start < 0 or end < 0:
        return None
    if text.find(locator.start_quote, start + 1) >= 0 or text.find(locator.end_quote, end + 1) >= 0:
        return None
    end += len(locator.end_quote)
    return SourceSpan(start=start, end=end) if end > start else None


def verified_sections(text: str, review: ExtractedWhiskeyReview) -> tuple[list[SourceSpan], list[str]]:
    spans: list[SourceSpan] = []
    reasons = list(review.review_reasons)
    if not review.source_sections:
        reasons.append("No source section was provided")
    for locator in review.source_sections:
        span = resolve_locator(text, locator)
        if span is None:
            reasons.append("A source section could not be uniquely verified")
        else:
            spans.append(span)
    if review.attribution_status == "needs_review" and not reasons:
        reasons.append("Model marked attribution ambiguous")
    return spans, reasons
