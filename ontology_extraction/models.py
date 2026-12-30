"""Portable result, audit, and cost models."""

from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field


class TokenRates(BaseModel):
    """USD per one million tokens for a single provider method."""

    input: float = Field(ge=0)
    cached_input: float = Field(ge=0)
    cache_write: float = Field(ge=0)
    output: float = Field(ge=0)


class RateCard(BaseModel):
    """Explicit, caller-overridable token pricing used for estimates only."""

    structured_outputs: TokenRates
    decisions: TokenRates

    @classmethod
    def luna_default(cls) -> "RateCard":
        """Current package default; update or replace it when pricing changes."""
        return cls(
            structured_outputs=TokenRates(input=0.10, cached_input=0.01, cache_write=0.125, output=0.50),
            decisions=TokenRates(input=0.10, cached_input=0.10, cache_write=0.10, output=0.0),
        )


class UsageMetrics(BaseModel):
    requests: int = 0
    walltime_ms: float = 0.0
    input_tokens: int = 0
    cached_input_tokens: int = 0
    cache_write_tokens: int = 0
    output_tokens: int = 0
    reasoning_tokens: int = 0
    total_tokens: int = 0
    estimated_cost_usd: float = 0.0

    @classmethod
    def combine(cls, *items: "UsageMetrics") -> "UsageMetrics":
        return cls(**{name: sum(getattr(item, name) for item in items) for name in cls.model_fields})


class ExtractionMetrics(BaseModel):
    decisions: UsageMetrics = Field(default_factory=UsageMetrics)
    structured_outputs: UsageMetrics = Field(default_factory=UsageMetrics)

    @property
    def total(self) -> UsageMetrics:
        return UsageMetrics.combine(self.decisions, self.structured_outputs)


class DecisionAudit(BaseModel):
    field: str
    answer_type: str
    raw_value: Any | None = None
    confidence: float | None = Field(None, ge=0, le=1)
    probabilities: dict[str, float] = Field(default_factory=dict)
    accepted: bool = False
    acceptance_threshold: float | None = Field(None, ge=0, le=1)
    model: str
    prompt_version: str
    latency_ms: float | None = Field(None, ge=0)
    status: str = "answered"


class ExtractionAudit(BaseModel):
    decisions: dict[str, DecisionAudit] = Field(default_factory=dict)
    mode: str
    prompt_version: str
    schema_version: str


class ExtractionInput(BaseModel):
    text: str
    context: dict[str, Any] = Field(default_factory=dict)


OutputT = TypeVar("OutputT", bound=BaseModel)


class ExtractionResult(BaseModel, Generic[OutputT]):
    data: OutputT
    audit: ExtractionAudit
    metrics: ExtractionMetrics
