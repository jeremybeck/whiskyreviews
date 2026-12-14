"""Durable identity, sensory evidence, and locally materialized profiles."""

from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field, model_validator
from .whiskey_structures import DistilleryCountry, DistilleryRegion, WhiskeyType


class WhiskeyIdentityFacts(BaseModel):
    whiskey_name: str | None = None
    expression: str | None = None
    distillery: str | None = None
    bottler: str | None = None
    age: int | None = Field(None, ge=0)
    age_status: Literal["stated", "nas", "unknown"] = "unknown"
    bottling_year: int | None = None
    vintage_year: int | None = None
    batch: str | None = None
    cask: str | None = None
    abv: float | None = Field(None, ge=0, le=100)
    whiskey_type: WhiskeyType | None = None
    country: DistilleryCountry | None = None
    region: DistilleryRegion | None = None
    is_blend: bool | None = None
    multiple_products: bool = False

    @model_validator(mode="after")
    def validate_age(self):
        if self.age is not None and self.age_status == "nas":
            raise ValueError("an age statement cannot also be NAS")
        if self.age is None and self.age_status == "stated":
            raise ValueError("stated age requires a number")
        if self.age is not None and self.age_status == "unknown":
            self.age_status = "stated"
        return self


class CanonicalWhiskey(BaseModel):
    whiskey_id: str
    signature: str
    facts: WhiskeyIdentityFacts
    aliases: list[str] = Field(default_factory=list)
    provenance: list[dict[str, Any]] = Field(default_factory=list)
    history: list[dict[str, Any]] = Field(default_factory=list)


class ReviewIdentity(BaseModel):
    review_id: str
    whiskey_id: str | None = None
    facts: WhiskeyIdentityFacts = Field(default_factory=WhiskeyIdentityFacts)
    status: Literal["resolved", "pending", "stale"] = "pending"
    reason: str | None = None
    method: str
    source_hash: str
    provenance: list[dict[str, Any]] = Field(default_factory=list)
    history: list[dict[str, Any]] = Field(default_factory=list)


class ReviewSensoryEvidence(BaseModel):
    review_id: str
    source_hash: str
    model: str
    ontology_version: str
    question_set: str
    preprocessing_version: str = "review-text-v1"
    answers: list[dict[str, Any]] = Field(default_factory=list)
    attempts: list[dict[str, Any]] = Field(default_factory=list)
    status: Literal["partial", "complete"] = "partial"
    elapsed_ms: float = 0


class WhiskeySensoryProfile(BaseModel):
    whiskey_id: str
    model: str
    question_set: str
    aggregation_version: str
    input_hash: str
    review_count: int
    evidence_ids: list[str]
    concepts: list[dict[str, Any]]
    axes: list[dict[str, Any]] = Field(default_factory=list)
    tags: dict[str, list[str]] = Field(default_factory=dict)
    hierarchy_inconsistencies: int = 0
    stale: bool = False
