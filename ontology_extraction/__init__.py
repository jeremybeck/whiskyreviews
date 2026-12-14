"""Portable, ontology-guided extraction with OpenAI Structured Outputs and Decisions.

Copy this directory into another project, then define ordinary Pydantic models
and mark decision fields with :class:`Decision`.
"""

from .errors import ExtractionError
from .extractor import OntologyExtractor
from .markers import Decision, DecisionSpec
from .models import (
    DecisionAudit,
    ExtractionAudit,
    ExtractionInput,
    ExtractionMetrics,
    ExtractionResult,
    RateCard,
    TokenRates,
    UsageMetrics,
)

__all__ = [
    "Decision", "DecisionSpec", "DecisionAudit", "ExtractionAudit", "ExtractionError",
    "ExtractionInput", "ExtractionMetrics", "ExtractionResult", "OntologyExtractor",
    "RateCard", "TokenRates", "UsageMetrics",
]
