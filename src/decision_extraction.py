"""Hybrid review extractor: Decisions for ontology fields, Structured Outputs for text."""

from __future__ import annotations

import os
import time
from collections.abc import Mapping
from datetime import datetime, timezone
from typing import Any, Optional

from openai import OpenAI
from pydantic import Field, create_model

try:  # Supports `python src/...` as well as package imports.
    from whiskey_structures import (
        DecisionAudit, DistilleryCountry, DistilleryRegion, OntologyDecisions,
        MethodMetrics, OpenTextMetadata, ShadowReviewRecord, SourceReview, WhiskeyReview,
        WhiskeyType,
    )
    from whiskey_tasting_ontology import FlavorFamily, restricted_tasting_profile_model
except ImportError:  # pragma: no cover
    from src.whiskey_structures import (  # type: ignore
        DecisionAudit, DistilleryCountry, DistilleryRegion, OntologyDecisions,
        MethodMetrics, OpenTextMetadata, ShadowReviewRecord, SourceReview, WhiskeyReview,
        WhiskeyType,
    )
    from src.whiskey_tasting_ontology import FlavorFamily, restricted_tasting_profile_model  # type: ignore


PIPELINE_VERSION = "ontology-shadow-v2-tasting"
DECISION_PROMPT_VERSION = "whiskey-ontology-v2-tasting"

FAMILY_QUESTION_PREFIX = "tasting_family_"
FAMILY_INSTRUCTIONS = {
    FlavorFamily.FRUITY: "Does the review explicitly describe fruity, estery, citrus, orchard, tropical, berry, or dried-fruit sensory notes?",
    FlavorFamily.FLORAL: "Does the review explicitly describe floral, perfumed, grassy, leafy, green, or herbal sensory notes?",
    FlavorFamily.PEATY: "Does the review explicitly describe peat, smoke, burnt, medicinal, tar, earthy, or maritime sensory notes?",
    FlavorFamily.CEREAL: "Does the review explicitly describe cereal, grain, malt, yeast, bread, starchy, or roasted sensory notes?",
    FlavorFamily.WOODY: "Does the review explicitly describe oak, wood, nuts, vanilla, coconut, honey, caramel, or other cask-derived woody notes?",
    FlavorFamily.FEINTY: "Does the review explicitly describe waxy, fatty, plastic, sweaty, tobacco, tea, or leathery sensory notes?",
    FlavorFamily.SPICY: "Does the review explicitly describe spice, pepper, ginger, dried spice, sherry, madeira, or wine-cask sensory notes?",
    FlavorFamily.SULPHURY: "Does the review explicitly describe cooked vegetable, meaty, savory, struck-match, sulfur, or rubbery sensory notes?",
}

TYPE_DESCRIPTIONS = {
    WhiskeyType.Rye: "Whiskey primarily identified as rye.",
    WhiskeyType.Bourbon: "Bourbon whiskey.",
    WhiskeyType.Scotch: "Whisky produced in Scotland and identified as Scotch.",
    WhiskeyType.Irish: "Whiskey identified as Irish whiskey.",
    WhiskeyType.Japanese: "Whisky identified as Japanese whisky.",
    WhiskeyType.Other: "A known whiskey type outside the supplied taxonomy.",
}
COUNTRY_DESCRIPTIONS = {
    country: f"The distillery or bottler is based in {country.value}."
    for country in DistilleryCountry
}
REGION_DESCRIPTIONS = {
    region: f"The product's distillery region is {region.value}."
    for region in DistilleryRegion
}
REGIONS_BY_COUNTRY = {
    DistilleryCountry.SCOTLAND: [DistilleryRegion.HIGHLANDS, DistilleryRegion.LOWLANDS,
                                 DistilleryRegion.SPEYSIDE, DistilleryRegion.ISLAY,
                                 DistilleryRegion.CAMPBELTOWN],
    DistilleryCountry.UNITED_STATES: [DistilleryRegion.KENTUCKY, DistilleryRegion.TENNESSEE,
                                      DistilleryRegion.OTHER_USA],
    DistilleryCountry.IRELAND: [DistilleryRegion.IRELAND],
    DistilleryCountry.JAPAN: [DistilleryRegion.JAPAN],
    DistilleryCountry.CANADA: [DistilleryRegion.CANADA],
    DistilleryCountry.INDIA: [DistilleryRegion.INDIA],
    DistilleryCountry.AUSTRALIA: [DistilleryRegion.AUSTRALIA],
    DistilleryCountry.WALES: [DistilleryRegion.WALES],
    DistilleryCountry.OTHER: [DistilleryRegion.OTHER],
}

# Prices per million tokens. Keep these explicit and report them as estimates;
# update them if the configured models or pricing change.
PRICE_PER_MILLION = {
    # Decisions bills gpt-6-luna input only.
    "decisions": {
        "gpt-6-luna": {"input": 0.10, "cached_input": 0.10, "cache_write": 0.10, "output": 0.0},
    },
    # Responses model pricing, including cache discounts/write premiums.
    "structured_outputs": {
        "gpt-6-luna": {"input": 0.10, "cached_input": 0.01, "cache_write": 0.125, "output": 0.50},
        "gpt-4o-mini": {"input": 0.15, "cached_input": 0.075, "cache_write": 0.15, "output": 0.60},
    },
}


def _value(item: Any, key: str, default: Any = None) -> Any:
    if isinstance(item, Mapping):
        return item.get(key, default)
    return getattr(item, key, default)


def _answer_map(response: Any) -> dict[str, Any]:
    return {_value(answer, "name"): answer for answer in _value(response, "answers", [])}


def _probabilities(answer: Any) -> dict[str, float]:
    probabilities = _value(answer, "probabilities", {}) or {}
    if isinstance(probabilities, Mapping):
        return {str(key): float(value) for key, value in probabilities.items()}
    return {str(_value(item, "value")): float(_value(item, "probability")) for item in probabilities}


def _metrics(response: Any, latency_ms: float, model: str, method: str) -> MethodMetrics:
    usage = _value(response, "usage", {}) or {}
    details = _value(usage, "input_tokens_details", {}) or {}
    output_details = _value(usage, "output_tokens_details", {}) or {}
    input_tokens = int(_value(usage, "input_tokens", 0) or 0)
    cached = int(_value(details, "cached_tokens", 0) or 0)
    cache_write = int(_value(details, "cache_write_tokens", 0) or 0)
    output = int(_value(usage, "output_tokens", 0) or 0)
    prices = PRICE_PER_MILLION.get(method, {}).get(
        model, {"input": 0.0, "cached_input": 0.0, "cache_write": 0.0, "output": 0.0}
    )
    # `input_tokens` includes cached/cache-write tokens. Apply their rate delta
    # once rather than counting them twice.
    cost = (input_tokens * prices["input"]
            - cached * (prices["input"] - prices["cached_input"])
            + cache_write * (prices["cache_write"] - prices["input"])
            + output * prices["output"]) / 1_000_000
    return MethodMetrics(
        requests=1, walltime_ms=latency_ms, input_tokens=input_tokens, cached_input_tokens=cached,
        cache_write_tokens=cache_write, output_tokens=output,
        reasoning_tokens=int(_value(output_details, "reasoning_tokens", 0) or 0),
        total_tokens=int(_value(usage, "total_tokens", input_tokens + output) or 0),
        estimated_cost_usd=cost,
    )


def _combine_metrics(*metrics: MethodMetrics) -> MethodMetrics:
    return MethodMetrics(**{field: sum(getattr(metric, field) for metric in metrics) for field in MethodMetrics.model_fields})


def _audit(answer: Any, question: str, model: str, threshold: Optional[float],
           latency_ms: float, predicate: bool = False) -> DecisionAudit:
    probabilities = _probabilities(answer)
    raw_value = _value(answer, "probability") if predicate else _value(answer, "choice")
    confidence = _value(answer, "confidence")
    if confidence is None and predicate and raw_value is not None:
        confidence = max(float(raw_value), 1 - float(raw_value))
    if confidence is None and probabilities:
        confidence = max(probabilities.values())
    accepted = confidence is not None and threshold is not None and float(confidence) >= threshold
    if predicate and accepted:
        raw_value = bool(float(raw_value) >= 0.5)
    return DecisionAudit(
        question=question,
        answer_type="predicate" if predicate else "choice",
        raw_value=raw_value,
        confidence=confidence,
        probabilities=probabilities,
        accepted=accepted,
        acceptance_threshold=threshold,
        model=model,
        prompt_version=DECISION_PROMPT_VERSION,
        latency_ms=latency_ms,
    )


def _family_audit(answer: Any, family: FlavorFamily, model: str, threshold: float,
                  latency_ms: float) -> DecisionAudit:
    """Accept tasting families by positive predicate probability, not symmetric confidence."""
    probability = _value(answer, "probability")
    positive_probability = float(probability) if probability is not None else None
    return DecisionAudit(
        question=f"{FAMILY_QUESTION_PREFIX}{family.value}",
        answer_type="predicate",
        raw_value=positive_probability,
        confidence=positive_probability,
        probabilities={"true": positive_probability, "false": 1 - positive_probability}
        if positive_probability is not None else {},
        accepted=positive_probability is not None and positive_probability >= threshold,
        acceptance_threshold=threshold,
        model=model,
        prompt_version=DECISION_PROMPT_VERSION,
        latency_ms=latency_ms,
    )


def _restricted_open_text_model(families: set[FlavorFamily]) -> type[Any]:
    """Generate one stable-schema class for the admitted tasting-family set."""
    tasting_model = restricted_tasting_profile_model(families)
    fields: dict[str, Any] = {
        name: (field.annotation, field)
        for name, field in OpenTextMetadata.model_fields.items()
        if name != "tasting_profile"
    }
    fields["tasting_profile"] = (tasting_model, Field(default_factory=tasting_model))
    suffix = "".join(family.value.title() for family in sorted(families, key=lambda item: item.value)) or "Unknown"
    return create_model(f"HybridOpenTextMetadata{suffix}", **fields)


class HybridWhiskeyExtractor:
    def __init__(self, client: Optional[OpenAI] = None, *, decision_model: str = "gpt-6-luna",
                 structured_model: str = "gpt-6-luna", thresholds: Optional[Mapping[str, float]] = None,
                 family_threshold: float = 0.5):
        self.client = client or OpenAI(api_key=os.environ.get("whiskey_key"))
        self.decision_model = decision_model
        self.structured_model = structured_model
        self.thresholds = dict(thresholds or {})
        if not 0 <= family_threshold <= 1:
            raise ValueError("family_threshold must be between 0 and 1")
        self.family_threshold = family_threshold

    @staticmethod
    def _choices(values: list[Any], descriptions: Mapping[Any, str]) -> list[dict[str, str]]:
        return [{"value": value.value, "description": descriptions[value]} for value in values]

    def _decide(self, review_text: str, questions: list[dict[str, Any]]) -> tuple[dict[str, Any], float, MethodMetrics]:
        started = time.perf_counter()
        response = self.client.decisions.create(model=self.decision_model, input=review_text, questions=questions)
        latency_ms = (time.perf_counter() - started) * 1000
        return _answer_map(response), latency_ms, _metrics(response, latency_ms, self.decision_model, "decisions")

    def classify_ontology(self, review_text: str) -> tuple[OntologyDecisions, MethodMetrics]:
        questions = [
            {"type": "choice", "name": "whiskey_type", "instructions": "Classify the whiskey type from stated evidence only. Do not infer from flavor notes.",
             "choices": self._choices(list(WhiskeyType), TYPE_DESCRIPTIONS)},
            {"type": "choice", "name": "whiskey_country_of_origin", "instructions": "Select the distillery or bottler country from stated evidence only.",
             "choices": self._choices(list(DistilleryCountry), COUNTRY_DESCRIPTIONS)},
            {"type": "predicate", "name": "is_blend", "instructions": "Is the reviewed product explicitly a blend? Do not treat an unstated product as a blend."},
        ]
        questions.extend({
            "type": "predicate", "name": f"{FAMILY_QUESTION_PREFIX}{family.value}",
            "instructions": instructions,
        } for family, instructions in FAMILY_INSTRUCTIONS.items())
        answers, latency, first_metrics = self._decide(review_text, questions)
        type_audit = _audit(answers.get("whiskey_type"), "whiskey_type", self.decision_model,
                            self.thresholds.get("whiskey_type"), latency)
        country_audit = _audit(answers.get("whiskey_country_of_origin"), "whiskey_country_of_origin",
                               self.decision_model, self.thresholds.get("whiskey_country_of_origin"), latency)
        blend_audit = _audit(answers.get("is_blend"), "is_blend", self.decision_model,
                             self.thresholds.get("is_blend"), latency, predicate=True)
        family_audits = {
            family.value: _family_audit(
                answers.get(f"{FAMILY_QUESTION_PREFIX}{family.value}"), family, self.decision_model,
                self.thresholds.get(f"tasting_family.{family.value}", self.family_threshold), latency,
            )
            for family in FlavorFamily
        }
        region_audit = DecisionAudit(question="distillery_region", answer_type="choice", model=self.decision_model,
                                     prompt_version=DECISION_PROMPT_VERSION, acceptance_threshold=self.thresholds.get("distillery_region"))
        metrics = first_metrics
        if country_audit.accepted and country_audit.raw_value:
            country = DistilleryCountry(country_audit.raw_value)
            allowed = REGIONS_BY_COUNTRY[country]
            if len(allowed) == 1:
                # Decisions choice questions require more than one choice. When
                # the ontology leaves exactly one possible region, this is a
                # deterministic consequence of the accepted country decision.
                threshold = self.thresholds.get("distillery_region")
                region_audit = DecisionAudit(
                    question="distillery_region",
                    answer_type="derived_choice",
                    raw_value=allowed[0].value,
                    confidence=country_audit.confidence,
                    probabilities={allowed[0].value: 1.0},
                    accepted=threshold is not None and country_audit.confidence is not None
                    and country_audit.confidence >= threshold,
                    acceptance_threshold=threshold,
                    model=self.decision_model,
                    prompt_version=DECISION_PROMPT_VERSION,
                    latency_ms=0.0,
                )
            else:
                region_answers, region_latency, region_metrics = self._decide(review_text, [{
                    "type": "choice", "name": "distillery_region",
                    "instructions": f"The country has been classified as {country.value}. Select its applicable region from stated evidence only.",
                    "choices": self._choices(allowed, REGION_DESCRIPTIONS),
                }])
                region_audit = _audit(region_answers.get("distillery_region"), "distillery_region", self.decision_model,
                                      self.thresholds.get("distillery_region"), region_latency)
                metrics = _combine_metrics(first_metrics, region_metrics)
        return OntologyDecisions(whiskey_type=type_audit, whiskey_country_of_origin=country_audit,
                                 is_blend=blend_audit, distillery_region=region_audit,
                                 tasting_families=family_audits), metrics

    def extract_open_text(self, source: SourceReview, allowed_families: set[FlavorFamily]) -> tuple[OpenTextMetadata, float, MethodMetrics]:
        prompt = (
            "Extract product identity and the whiskey tasting profile from this Reddit review. "
            "Do not classify country, region, type, or blend status. Use null or an empty list when evidence is absent. "
            "For tasting observations, choose the most specific concept explicitly supported by the review; "
            "preserve a broad family or subfamily concept when the review is broad, and never invent a more specific child. "
            "Attach every tasting concept to nose, palate, or finish. Core taste, mouthfeel, heat, astringency, "
            "finish length, balance, and complexity must also be explicit in the review.\n\n"
            f"Title: {source.title or ''}\nReview:\n{source.review_text}"
        )
        text_format = _restricted_open_text_model(allowed_families)
        started = time.perf_counter()
        response = self.client.responses.parse(model=self.structured_model, input=prompt, text_format=text_format)
        latency_ms = (time.perf_counter() - started) * 1000
        parsed = OpenTextMetadata.model_validate(response.output_parsed.model_dump())
        return parsed, latency_ms, _metrics(response, latency_ms, self.structured_model, "structured_outputs")

    def extract(self, source: SourceReview) -> ShadowReviewRecord:
        decision_input = f"Title: {source.title}\n\n{source.review_text}" if source.title else source.review_text
        decisions, decision_metrics = self.classify_ontology(decision_input)
        allowed_families = {
            FlavorFamily(name) for name, audit in decisions.tasting_families.items() if audit.accepted
        }
        text, structured_latency, structured_metrics = self.extract_open_text(source, allowed_families)
        metadata = WhiskeyReview(
            **text.model_dump(), uuid=source.uuid, user=source.user, rating=source.rating,
            whiskey_type=decisions.whiskey_type.raw_value if decisions.whiskey_type.accepted else None,
            whiskey_country_of_origin=decisions.whiskey_country_of_origin.raw_value if decisions.whiskey_country_of_origin.accepted else None,
            is_blend=decisions.is_blend.raw_value if decisions.is_blend.accepted else None,
            distillery_region=decisions.distillery_region.raw_value if decisions.distillery_region.accepted else None,
        )
        return ShadowReviewRecord(source=source, metadata=metadata, decisions=decisions,
                                  pipeline_version=PIPELINE_VERSION, structured_model=self.structured_model,
                                  decision_model=self.decision_model, structured_latency_ms=structured_latency,
                                  decision_metrics=decision_metrics, structured_metrics=structured_metrics,
                                  created_at=datetime.now(timezone.utc).isoformat())
