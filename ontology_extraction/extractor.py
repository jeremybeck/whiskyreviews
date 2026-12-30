"""Generic OpenAI extractor for Pydantic ontologies."""

from __future__ import annotations

import json
import time
from collections.abc import Iterable, Mapping
from enum import Enum
from typing import Any, Generic, Literal, TypeVar

from openai import OpenAI
from pydantic import BaseModel

from .errors import ExtractionError
from .markers import DecisionSpec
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
from .schema import allowed_values, decision_specs, enum_values, subset_model


OutputT = TypeVar("OutputT", bound=BaseModel)


def _value(item: Any, name: str, default: Any = None) -> Any:
    return item.get(name, default) if isinstance(item, Mapping) else getattr(item, name, default)


def _answers(response: Any) -> dict[str, Any]:
    return {_value(answer, "name"): answer for answer in (_value(response, "answers", []) or [])}


def _probabilities(answer: Any) -> dict[str, float]:
    raw = _value(answer, "probabilities", {}) or {}
    if isinstance(raw, Mapping):
        return {str(key): float(value) for key, value in raw.items()}
    return {str(_value(item, "value")): float(_value(item, "probability")) for item in raw}


def _metrics(response: Any, latency_ms: float, rates: TokenRates) -> UsageMetrics:
    usage = _value(response, "usage", {}) or {}
    input_details = _value(usage, "input_tokens_details", {}) or {}
    output_details = _value(usage, "output_tokens_details", {}) or {}
    input_tokens = int(_value(usage, "input_tokens", 0) or 0)
    cached = int(_value(input_details, "cached_tokens", 0) or 0)
    cache_write = int(_value(input_details, "cache_write_tokens", 0) or 0)
    output = int(_value(usage, "output_tokens", 0) or 0)
    cost = (
        input_tokens * rates.input
        - cached * (rates.input - rates.cached_input)
        + cache_write * (rates.cache_write - rates.input)
        + output * rates.output
    ) / 1_000_000
    return UsageMetrics(
        requests=1,
        walltime_ms=latency_ms,
        input_tokens=input_tokens,
        cached_input_tokens=cached,
        cache_write_tokens=cache_write,
        output_tokens=output,
        reasoning_tokens=int(_value(output_details, "reasoning_tokens", 0) or 0),
        total_tokens=int(_value(usage, "total_tokens", input_tokens + output) or 0),
        estimated_cost_usd=cost,
    )


class OntologyExtractor(Generic[OutputT]):
    """Extract a Pydantic output model in one structured or hybrid workflow."""

    def __init__(
        self,
        output_model: type[OutputT],
        *,
        mode: Literal["structured", "hybrid"] = "hybrid",
        client: Any | None = None,
        api_key: str | None = None,
        structured_model: str = "gpt-6-luna",
        decision_model: str = "gpt-6-luna",
        thresholds: Mapping[str, float] | None = None,
        pricing: RateCard | None = None,
        prompt_version: str = "v1",
        schema_version: str = "v1",
    ):
        if mode not in {"structured", "hybrid"}:
            raise ValueError("mode must be 'structured' or 'hybrid'")
        if client is not None and api_key is not None:
            raise ValueError("Pass either client or api_key, not both")
        if client is None:
            if not api_key:
                raise ValueError("Pass an explicit OpenAI client or api_key")
            client = OpenAI(api_key=api_key)
        self.output_model = output_model
        self.mode = mode
        self.client = client
        self.structured_model = structured_model
        self.decision_model = decision_model
        self.specs = decision_specs(output_model)
        unknown_thresholds = set(thresholds or {}) - set(self.specs)
        if unknown_thresholds:
            raise ValueError(f"Thresholds contain non-decision fields: {sorted(unknown_thresholds)}")
        for field, value in (thresholds or {}).items():
            if not 0 <= value <= 1:
                raise ValueError(f"Threshold for {field!r} must be between 0 and 1")
        # A zero default preserves a usable first pass. Callers should calibrate
        # thresholds before treating accepted fields as production truth.
        self.thresholds = {name: 0.0 for name in self.specs}
        self.thresholds.update(thresholds or {})
        self.pricing = pricing or RateCard.luna_default()
        self.prompt_version = prompt_version
        self.schema_version = schema_version

    def extract(self, text: str, context: Mapping[str, Any] | None = None) -> ExtractionResult[OutputT]:
        if not isinstance(text, str) or not text.strip():
            raise ValueError("text must be a non-empty string")
        context_dict = dict(context or {})
        audit = ExtractionAudit(mode=self.mode, prompt_version=self.prompt_version, schema_version=self.schema_version)
        metrics = ExtractionMetrics()
        data: dict[str, Any] = {}
        try:
            if self.mode == "hybrid" and self.specs:
                decision_values, decision_metrics = self._extract_decisions(text, context_dict, audit)
                metrics.decisions = decision_metrics
                data.update(decision_values)
                text_fields = set(self.output_model.model_fields) - set(self.specs)
            else:
                text_fields = set(self.output_model.model_fields)
            text_values, structured_metrics = self._extract_structured(text, context_dict, text_fields)
            metrics.structured_outputs = structured_metrics
            data.update(text_values)
            output = self.output_model.model_validate(data)
            return ExtractionResult(data=output, audit=audit, metrics=metrics)
        except ExtractionError as error:
            if error.audit is None:
                error.audit = audit
            if error.metrics is None:
                error.metrics = metrics
            raise
        except Exception as error:
            raise ExtractionError("validation", str(error), audit=audit, metrics=metrics, cause=error) from error

    def extract_many(self, inputs: Iterable[ExtractionInput | Mapping[str, Any]]) -> list[ExtractionResult[OutputT]]:
        """Sequential convenience wrapper. The caller owns retry and concurrency policy."""
        results: list[ExtractionResult[OutputT]] = []
        for item in inputs:
            parsed = item if isinstance(item, ExtractionInput) else ExtractionInput.model_validate(item)
            results.append(self.extract(parsed.text, parsed.context))
        return results

    def _input(self, text: str, context: Mapping[str, Any]) -> str:
        return f"Context (facts supplied by the caller):\n{json.dumps(context, default=str, sort_keys=True)}\n\nText to extract from:\n{text}"

    def _extract_structured(
        self, text: str, context: Mapping[str, Any], field_names: set[str]
    ) -> tuple[dict[str, Any], UsageMetrics]:
        schema = subset_model(self.output_model, field_names, suffix="StructuredOutput")
        if schema is None:
            return {}, UsageMetrics()
        prompt = (
            "Extract only the fields in the supplied output schema. Use null when evidence is insufficient. "
            "Use an enum value of Other only when the text supports a known value outside the listed taxonomy. "
            "Do not invent caller-supplied context as output unless the schema explicitly asks for it.\n\n"
            + self._input(text, context)
        )
        started = time.perf_counter()
        try:
            response = self.client.responses.parse(model=self.structured_model, input=prompt, text_format=schema)
            latency = (time.perf_counter() - started) * 1000
            parsed = schema.model_validate(_value(response, "output_parsed"))
            return parsed.model_dump(), _metrics(response, latency, self.pricing.structured_outputs)
        except Exception as error:
            raise ExtractionError("structured_outputs", str(error), cause=error) from error

    def _extract_decisions(
        self, text: str, context: Mapping[str, Any], audit: ExtractionAudit
    ) -> tuple[dict[str, Any], UsageMetrics]:
        values: dict[str, Any] = {}
        metrics: list[UsageMetrics] = []
        independent = {name: spec for name, spec in self.specs.items() if not spec.depends_on}
        if independent:
            answers, latency, request_metrics = self._decision_request(text, context, independent)
            metrics.append(request_metrics)
            for name, spec in independent.items():
                field = self.output_model.model_fields[name]
                record = self._audit_answer(name, spec, answers.get(name), latency)
                audit.decisions[name] = record
                if record.accepted:
                    values[name] = self._accepted_value(record, spec)

        try:
            pending = {name: spec for name, spec in self.specs.items() if spec.depends_on}
            while pending:
                ready = {
                    name: spec for name, spec in pending.items()
                    if spec.depends_on in audit.decisions
                }
                if not ready:
                    for name, spec in pending.items():
                        audit.decisions[name] = self._skipped_audit(name, spec, "dependency_unresolved")
                    break
                for name, spec in ready.items():
                    pending.pop(name)
                    parent = audit.decisions[spec.depends_on or ""]
                    if not parent.accepted:
                        audit.decisions[name] = self._skipped_audit(name, spec, "parent_not_accepted")
                        continue
                    allowed = allowed_values(spec, self._accepted_value(parent, self.specs[spec.depends_on or ""]))
                    if not allowed:
                        audit.decisions[name] = self._skipped_audit(name, spec, "parent_has_no_allowed_choices")
                    elif len(allowed) == 1:
                        record = DecisionAudit(
                            field=name, answer_type="derived_choice", raw_value=allowed[0], confidence=parent.confidence,
                            probabilities={allowed[0]: 1.0},
                            accepted=parent.confidence is not None and parent.confidence >= self.thresholds[name],
                            acceptance_threshold=self.thresholds[name], model=self.decision_model,
                            prompt_version=self.prompt_version, latency_ms=0.0, status="derived",
                        )
                        audit.decisions[name] = record
                        if record.accepted:
                            values[name] = record.raw_value
                    else:
                        answers, latency, request_metrics = self._decision_request(text, context, {name: spec}, allowed={name: allowed})
                        metrics.append(request_metrics)
                        record = self._audit_answer(name, spec, answers.get(name), latency)
                        audit.decisions[name] = record
                        if record.accepted:
                            values[name] = self._accepted_value(record, spec)
            return values, UsageMetrics.combine(*metrics)
        except ExtractionError as error:
            error.audit = error.audit or audit
            error.metrics = error.metrics or ExtractionMetrics(decisions=UsageMetrics.combine(*metrics))
            raise

    def _decision_request(
        self, text: str, context: Mapping[str, Any], specs: Mapping[str, DecisionSpec], *, allowed: Mapping[str, list[str]] | None = None
    ) -> tuple[dict[str, Any], float, UsageMetrics]:
        questions = [self._question(name, spec, (allowed or {}).get(name)) for name, spec in specs.items()]
        started = time.perf_counter()
        try:
            response = self.client.decisions.create(
                model=self.decision_model, input=self._input(text, context), questions=questions,
            )
            latency = (time.perf_counter() - started) * 1000
            return _answers(response), latency, _metrics(response, latency, self.pricing.decisions)
        except Exception as error:
            raise ExtractionError("decisions", str(error), cause=error) from error

    def _question(self, name: str, spec: DecisionSpec, allowed: list[str] | None) -> dict[str, Any]:
        if spec.answer_type == "predicate":
            return {"type": "predicate", "name": name, "instructions": spec.instructions}
        enum_members = enum_values(self.output_model.model_fields[name].annotation)
        choices = allowed or [str(member.value) for member in enum_members]
        if len(choices) < 2:
            raise ValueError(f"{name}: Decisions choice questions require at least two choices")
        descriptions = {str(key.value) if isinstance(key, Enum) else str(key): value for key, value in spec.choice_descriptions.items()}
        return {
            "type": "choice", "name": name, "instructions": spec.instructions,
            "choices": [{"value": value, "description": descriptions.get(value, value)} for value in choices],
        }

    def _audit_answer(self, name: str, spec: DecisionSpec, answer: Any, latency: float) -> DecisionAudit:
        probabilities = _probabilities(answer)
        raw_value = _value(answer, "probability") if spec.answer_type == "predicate" else _value(answer, "choice")
        confidence = _value(answer, "confidence")
        if confidence is None and spec.answer_type == "predicate" and raw_value is not None:
            confidence = max(float(raw_value), 1 - float(raw_value))
        if confidence is None and probabilities:
            confidence = max(probabilities.values())
        accepted = confidence is not None and float(confidence) >= self.thresholds[name]
        return DecisionAudit(
            field=name, answer_type=spec.answer_type, raw_value=raw_value, confidence=confidence,
            probabilities=probabilities, accepted=accepted, acceptance_threshold=self.thresholds[name],
            model=self.decision_model, prompt_version=self.prompt_version, latency_ms=latency,
            status="answered" if answer is not None else "missing_answer",
        )

    def _accepted_value(self, record: DecisionAudit, spec: DecisionSpec) -> Any:
        if spec.answer_type == "predicate":
            return bool(float(record.raw_value) >= 0.5)
        return record.raw_value

    def _skipped_audit(self, name: str, spec: DecisionSpec, status: str) -> DecisionAudit:
        return DecisionAudit(
            field=name, answer_type=spec.answer_type, acceptance_threshold=self.thresholds[name],
            model=self.decision_model, prompt_version=self.prompt_version, status=status,
        )
