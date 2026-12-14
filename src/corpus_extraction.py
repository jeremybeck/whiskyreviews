"""Structured tasting extraction; persistence and scheduling are separate."""
from __future__ import annotations

import time
from typing import Any

from .corpus_models import (
    CombinedStructuredExtraction, CoreAxes, RequestAudit, StructuredReviewEvidence,
    StructuredTastingExtraction,
)
from .decision_extraction import PRICE_PER_MILLION, _metrics
from .durable_identity import digest
from .whiskey_structures import SourceReview
from .whiskey_tasting_ontology import ONTOLOGY_VERSION

EXTRACTOR_VERSION = "structured-corpus-v1"


class StructuredRefusalError(ValueError):
    """The provider returned a refusal rather than a structured profile."""

    def __init__(self, message: str, usage: dict):
        super().__init__(message)
        self.usage = usage
PROMPT = (
    "Extract only explicitly stated sensory evidence. Assign each observation to nose, "
    "palate, or finish only when that phase is stated; select the most specific supported "
    "ontology concept without inferring a specific child from broad wording. Other means "
    "a known note outside the taxonomy, never uncertainty. Mark phases_described when "
    "the review discusses sensory details in that phase, including unrecognized notes. "
    "Populate core axes only when supported. Do not infer flavors from product identity. "
    "If identity is requested, extract only stated identity facts and flag multiple reviewed products."
)


def extraction_fingerprint(model: str, include_identity: bool) -> str:
    schema = CombinedStructuredExtraction if include_identity else StructuredTastingExtraction
    return digest({"prompt": PROMPT, "schema": schema.model_json_schema(), "model": model})


def extract_structured(client: Any, source: SourceReview, *, model: str = "gpt-6-luna",
                       include_identity: bool = False) -> tuple[StructuredReviewEvidence, Any | None]:
    schema = CombinedStructuredExtraction if include_identity else StructuredTastingExtraction
    prompt_hash = extraction_fingerprint(model, include_identity)
    text = f"Title: {source.title or ''}\nReview:\n{source.review_text}"
    started = time.perf_counter()
    response = client.responses.parse(model=model, input=PROMPT + "\n\n" + text, text_format=schema)
    elapsed = (time.perf_counter() - started) * 1000
    parsed = getattr(response, "output_parsed", None)
    if parsed is None:
        parts = [part for output in (getattr(response, "output", None) or [])
                 for part in (getattr(output, "content", None) or [])]
        if any(getattr(part, "type", None) == "refusal" for part in parts):
            usage = _metrics(response, elapsed, model, "structured_outputs").model_dump(mode="json")
            if model not in PRICE_PER_MILLION["structured_outputs"]:
                usage["estimated_cost_usd"] = None
            raise StructuredRefusalError("Structured extraction was refused", usage)
        raise ValueError("Structured extraction returned no parsed result")
    result = schema.model_validate(parsed)
    metrics = _metrics(response, elapsed, model, "structured_outputs")
    audit = RequestAudit(request_id=getattr(response, "_request_id", None), method="structured_outputs",
        model=model, input_tokens=metrics.input_tokens, cached_input_tokens=metrics.cached_input_tokens,
        cache_write_tokens=metrics.cache_write_tokens, output_tokens=metrics.output_tokens,
        estimated_cost_usd=metrics.estimated_cost_usd if model in PRICE_PER_MILLION["structured_outputs"] else None,
        elapsed_ms=elapsed)
    identity = result.identity if include_identity else None
    multiple = bool(identity and identity.multiple_products)
    evidence = StructuredReviewEvidence(review_id=source.uuid,
        source_hash=digest({"title": source.title, "review_text": source.review_text}), model=model,
        ontology_version=ONTOLOGY_VERSION, extractor_version=EXTRACTOR_VERSION,
        prompt_schema_hash=prompt_hash, observations=[] if multiple else result.tasting.observations,
        core_axes=CoreAxes() if multiple else CoreAxes.model_validate(result.tasting.model_dump()),
        phases_described=[] if multiple else result.phases_described, requests=[audit],
        status="needs_segmentation" if multiple else "complete")
    return evidence, identity
