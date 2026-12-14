"""Enum-constrained replacement for the legacy single-call review extractor.

Unlike the Decisions shadow pipeline, this module deliberately retains the
legacy approach of asking one structured-output model to extract every metadata
field.  Its output is nevertheless validated against the project's canonical
``Whiskey`` model, so ontology fields cannot drift into arbitrary strings.
"""

from __future__ import annotations

import os
from typing import Any, Protocol

try:  # Supports `python src/...` as well as package imports.
    from whiskey_structures import SourceReview, Whiskey, WhiskeyReview
except ImportError:  # pragma: no cover
    from src.whiskey_structures import SourceReview, Whiskey, WhiskeyReview  # type: ignore


LEGACY_ENUM_PROMPT_VERSION = "legacy-enum-v1"

_PROMPT = """Extract metadata for one whiskey review.

Return only the schema fields. The ontology fields are closed vocabularies:
- Use `Other` only when the review supports a known value outside the supplied taxonomy.
- Use null when the review does not provide enough evidence; do not guess.
- For `is_blend`, use null when blend status is not stated or otherwise supported.

Do not generate source facts such as review ID, reviewer, or rating. Those are
copied by the application after extraction.

Title: {title}
Review:
{review_text}
"""


class StructuredChain(Protocol):
    def invoke(self, input: dict[str, str]) -> Any: ...


def build_legacy_enum_chain(*, model: str = "gpt-6-luna", api_key: str | None = None) -> StructuredChain:
    """Build the legacy-style LangChain call using the canonical enum schema.

    Imports are local so schema validation and offline tests do not require
    LangChain to be installed. ``whiskey_key`` is the only default credential.
    """
    from langchain_core.prompts import ChatPromptTemplate
    from langchain_openai import ChatOpenAI

    llm = ChatOpenAI(
        model=model,
        temperature=0,
        api_key=api_key or os.environ.get("whiskey_key"),
    )
    return ChatPromptTemplate.from_template(_PROMPT) | llm.with_structured_output(Whiskey)


def extract_legacy_enum(source: SourceReview, *, chain: StructuredChain) -> WhiskeyReview:
    """Extract canonical metadata and deterministically restore source facts."""
    extracted = Whiskey.model_validate(chain.invoke({
        "title": source.title or "",
        "review_text": source.review_text,
    }))
    return WhiskeyReview(
        **extracted.model_dump(),
        uuid=source.uuid,
        user=source.user,
        rating=source.rating,
    )
