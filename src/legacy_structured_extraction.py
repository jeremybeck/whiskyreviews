"""Direct Responses API baseline: all metadata via enum-constrained Structured Outputs."""

from __future__ import annotations

import os
import time
from datetime import datetime, timezone
from typing import Optional

from openai import OpenAI

try:  # Supports `python src/...` as well as package imports.
    from decision_extraction import _metrics
    from whiskey_structures import LegacyStructuredReviewRecord, SourceReview, Whiskey, WhiskeyReview
except ImportError:  # pragma: no cover
    from src.decision_extraction import _metrics  # type: ignore
    from src.whiskey_structures import LegacyStructuredReviewRecord, SourceReview, Whiskey, WhiskeyReview  # type: ignore


PIPELINE_VERSION = "legacy-enum-structured-v2-tasting"


class LegacyEnumStructuredExtractor:
    """Historical one-call extraction shape, validated by the shared ontology."""

    def __init__(self, client: Optional[OpenAI] = None, *, model: str = "gpt-6-luna"):
        self.client = client or OpenAI(api_key=os.environ.get("whiskey_key"))
        self.model = model

    def extract(self, source: SourceReview) -> LegacyStructuredReviewRecord:
        prompt = (
            "Extract product identity, ontology metadata, and the full whiskey tasting profile into the supplied schema. "
            "For every enum field, choose only a schema value. Use Other only when a known "
            "value is outside the taxonomy; use null when the review lacks enough evidence. "
            "For each tasting observation, assign nose, palate, or finish and select the most specific "
            "concept explicitly supported by the text. Preserve a broad family or subfamily when the "
            "wording is broad; never infer a more specific child. Only populate basic tastes, body, "
            "texture, heat, astringency, finish length, balance, and complexity when explicitly supported. "
            "Do not invent source ID, reviewer, or rating.\n\n"
            f"Title: {source.title or ''}\nReview:\n{source.review_text}"
        )
        started = time.perf_counter()
        response = self.client.responses.parse(model=self.model, input=prompt, text_format=Whiskey)
        latency_ms = (time.perf_counter() - started) * 1000
        extracted = Whiskey.model_validate(response.output_parsed)
        metadata = WhiskeyReview(
            **extracted.model_dump(), uuid=source.uuid, user=source.user, rating=source.rating,
        )
        return LegacyStructuredReviewRecord(
            source=source,
            metadata=metadata,
            pipeline_version=PIPELINE_VERSION,
            structured_model=self.model,
            structured_latency_ms=latency_ms,
            structured_metrics=_metrics(response, latency_ms, self.model, "structured_outputs"),
            created_at=datetime.now(timezone.utc).isoformat(),
        )
