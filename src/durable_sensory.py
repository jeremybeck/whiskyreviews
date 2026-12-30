"""Repeatable Decisions sensory evidence, independent of product identity."""
from __future__ import annotations

import concurrent.futures
import time
from typing import Any

from .durable_identity import digest, now
from .durable_models import ReviewSensoryEvidence
from .whiskey_tasting_ontology import (CONCEPTS, ONTOLOGY_VERSION, ConceptLevel, SensoryPhase,
    BasicTaste, Texture, Body, Heat, Astringency, FinishLength, Balance, Complexity)

QUESTION_VERSION = "sensory-decisions-v1"
PRICING_VERSION = "luna-2026-10"
RATES = {"input": 0.10, "cached_input": 0.01, "cache_write": 0.125, "output": 0.0}


def _question(name: str, instructions: str, kind: str = "predicate", choices: list[str] | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {"type": kind, "name": name, "instructions": instructions}
    if choices is not None:
        out["choices"] = [{"value": value, "description": "Not explicitly supported by the review." if value == "unsupported" else f"Explicitly described as {value}."} for value in choices]
    return out


def make_questions(model: str) -> list[dict[str, Any]]:
    result = []
    for phase in SensoryPhase:
        for cid, definition in CONCEPTS.items():
            chain = []
            parent = definition.parent_id
            while parent:
                chain.append(CONCEPTS[parent].label)
                parent = CONCEPTS[parent].parent_id
            aliases = ", ".join(definition.aliases)
            if definition.level == ConceptLevel.OTHER:
                meaning = (f"a clearly stated sensory note outside the known taxonomy for {definition.family.value}" if definition.family
                           else "a clearly stated sensory note outside all known tasting families")
                known = [c.label for c in CONCEPTS.values() if c.level != ConceptLevel.OTHER
                         and (definition.family is None or c.family == definition.family)]
                extra = (" An unspecified broad family, uncertainty, or missing detail is not Other. "
                         "Known taxonomy terms include: " + ", ".join(dict.fromkeys(known)) + ".")
            else:
                meaning = f"{definition.label} ({' > '.join(reversed(chain))})" if chain else definition.label
                extra = " Broad wording alone is not evidence for a more specific child."
            instruction = (f"Does the review explicitly describe {meaning} in the {phase.value}? "
                           f"Recognize equivalent wording{': ' + aliases if aliases else ''}. "
                           "Do not infer the note from the whiskey identity, expected flavors, or another phase. "
                           "Unphased flavor notes do not establish a phase." + extra)
            name = "q_" + digest([phase.value, cid.value])[:24]
            question = _question(name, instruction)
            fp = digest({"model": model, "question": question, "concept": definition.model_dump(mode="json")})
            result.append({"phase": phase.value, "concept_id": cid.value, "question": question, "fingerprint": fp})
    axes = (("basic_taste", BasicTaste, True), ("texture", Texture, True), ("body", Body, False),
            ("heat", Heat, False), ("astringency", Astringency, False),
            ("finish_length", FinishLength, False), ("balance", Balance, False), ("complexity", Complexity, False))
    for name, enum, multiple in axes:
        values = [item.value for item in enum]
        if multiple:
            for value in values:
                question = _question(f"axis_{name}_{value}", f"Does the review explicitly describe {value} as a {name.replace('_', ' ')} of the reviewed whiskey?")
                result.append({"phase": "palate", "axis": name, "axis_value": value, "question": question,
                               "fingerprint": digest({"model": model, "question": question})})
        else:
            question = _question(f"axis_{name}", f"Classify {name.replace('_', ' ')} only if explicitly described; otherwise choose unsupported.",
                                 "choice", values + ["unsupported"])
            result.append({"phase": "palate", "axis": name, "question": question,
                           "fingerprint": digest({"model": model, "question": question})})
    return result


def question_set(questions: list[dict[str, Any]]) -> str:
    return digest([q["fingerprint"] for q in questions])


def attach_question_provenance(db: Any, evidence: dict[str, Any], specs: list[dict[str, Any]]) -> dict[str, Any]:
    """Backfill exact question text without changing answers or calling the API."""
    questions = {spec["fingerprint"]: spec["question"] for spec in specs}
    changed = False
    for answer in evidence.get("answers", []):
        if "question" not in answer and answer.get("fingerprint") in questions:
            answer["question"] = questions[answer["fingerprint"]]
            changed = True
    if changed:
        db.review_sensory_evidence.update_one({"_id": evidence["_id"]}, {"$set": {"answers": evidence["answers"]}})
    return evidence


def _value(obj: Any, key: str, default: Any = None) -> Any:
    return obj.get(key, default) if isinstance(obj, dict) else getattr(obj, key, default)


def _dump(obj: Any) -> Any:
    if hasattr(obj, "model_dump"):
        return obj.model_dump(mode="json")
    if isinstance(obj, dict):
        return obj
    return {key: getattr(obj, key) for key in ("name", "type", "probability", "choice", "confidence", "probabilities") if hasattr(obj, key)}


def _usage(response: Any, model: str) -> dict[str, Any]:
    usage = _value(response, "usage", {}) or {}
    details = _value(usage, "input_tokens_details", {}) or {}
    inputs = int(_value(usage, "input_tokens", 0) or 0)
    cached = int(_value(details, "cached_tokens", 0) or 0)
    writes = int(_value(details, "cache_write_tokens", 0) or 0)
    cost = ((inputs * RATES["input"] - cached * (RATES["input"] - RATES["cached_input"])
            + writes * (RATES["cache_write"] - RATES["input"])) / 1_000_000) if model == "gpt-6-luna" else None
    return {"input_tokens": inputs, "cached_input_tokens": cached, "cache_write_tokens": writes,
            "output_tokens": int(_value(usage, "output_tokens", 0) or 0), "estimated_cost_usd": cost,
            "pricing_version": PRICING_VERSION if cost is not None else None, "rate_card": RATES if cost is not None else None}


def _call(client: Any, model: str, text: str, specs: list[dict[str, Any]], *, request_options: dict[str, Any] | None = None) -> tuple[Any, float, list[dict[str, Any]]]:
    attempts = []
    for attempt in range(3):
        start = time.perf_counter()
        try:
            params = {"model": model, "input": text, "questions": [q["question"] for q in specs]}
            params.update(request_options or {})
            response = client.decisions.create(**params)
            elapsed = (time.perf_counter() - start) * 1000
            attempts.append({"at": now(), "status": "success", "duration_ms": elapsed,
                             "request_id": _value(response, "_request_id"),
                             "raw_usage": _dump(_value(response, "usage", {}) or {}), **_usage(response, model)})
            return response, elapsed, attempts
        except Exception as error:
            elapsed = (time.perf_counter() - start) * 1000
            attempts.append({"at": now(), "status": "error", "duration_ms": elapsed,
                             "error": f"{type(error).__name__}: {error}", "usage_unknown": True})
            transient = getattr(error, "status_code", None) in (408, 409, 429, 500, 502, 503, 504) or type(error).__name__ in ("APIConnectionError", "APITimeoutError")
            if not transient or attempt == 2:
                return None, elapsed, attempts
            time.sleep(0.5 * (2 ** attempt))
    raise AssertionError("unreachable")


def extract_sensory(db: Any, client: Any, review_id: str, review_text: str, *, model: str = "gpt-6-luna") -> dict[str, Any]:
    """Persist every phase independently and reuse unchanged successful answers."""
    started = time.perf_counter()
    specs = make_questions(model)
    qset = question_set(specs)
    shash = digest({"review_text": review_text, "preprocessing": "review-text-v1"})
    key = {"review_id": review_id, "source_hash": shash, "model": model, "question_set": qset}
    current = db.review_sensory_evidence.find_one(key)
    if current:
        current = attach_question_provenance(db, current, specs)
        if current.get("status") == "complete":
            return current
    evidence = ReviewSensoryEvidence.model_validate(current or {**key, "ontology_version": ONTOLOGY_VERSION})
    answers = {a["fingerprint"]: a for a in evidence.answers}
    for old in db.review_sensory_evidence.find({"review_id": review_id, "source_hash": shash, "model": model}):
        for answer in old.get("answers", []):
            if answer.get("status") == "answered":
                answers.setdefault(answer["fingerprint"], {**answer, "reused_from_evidence_id": str(old.get("_id"))})
    evidence.answers = list(answers.values())
    evidence.answers = [answers[s["fingerprint"]] for s in specs if s["fingerprint"] in answers]
    evidence.status = "complete" if len(evidence.answers) == len(specs) and all(a["status"] == "answered" for a in evidence.answers) else "partial"
    db.review_sensory_evidence.update_one(key, {"$set": evidence.model_dump(mode="json")}, upsert=True)
    phase_specs = {phase.value: [q for q in specs if q["phase"] == phase.value and
                   (q["fingerprint"] not in answers or answers[q["fingerprint"]].get("status") == "missing")]
                   for phase in SensoryPhase}
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        futures = {pool.submit(_call, client, model, review_text, group): phase for phase, group in phase_specs.items() if group}
        for future in concurrent.futures.as_completed(futures):
            phase = futures[future]
            group = phase_specs[phase]
            response, _, attempts = future.result()
            evidence.attempts.extend([{**item, "phase": phase, "question_count": len(group)} for item in attempts])
            returned = {_value(a, "name"): a for a in (_value(response, "answers", []) or [])}
            for spec in group:
                answer = returned.get(spec["question"]["name"])
                raw = _dump(answer) if answer is not None else None
                prob = _value(answer, "probability") if answer is not None else None
                choice = _value(answer, "choice") if answer is not None else None
                expected = spec["question"]["type"]
                valid = ((expected == "predicate" and isinstance(prob, (int, float)) and 0 <= prob <= 1)
                         or (expected == "choice" and choice in [c["value"] for c in spec["question"]["choices"]]))
                item = dict(spec)
                item.update({"name": spec["question"]["name"], "status": "answered" if valid else "refused" if _value(answer, "type") == "refusal" else "missing",
                             "raw": raw, "probability": float(prob) if valid and prob is not None else None,
                             "choice": choice if valid else None})
                answers[spec["fingerprint"]] = item
            evidence.answers = [answers[s["fingerprint"]] for s in specs if s["fingerprint"] in answers]
            evidence.elapsed_ms += (time.perf_counter() - started) * 1000
            started = time.perf_counter()
            evidence.status = "complete" if len(evidence.answers) == len(specs) and all(a["status"] == "answered" for a in evidence.answers) else "partial"
            db.review_sensory_evidence.update_one(key, {"$set": evidence.model_dump(mode="json")}, upsert=True)
            db.whiskey_sensory_profiles.update_many({"evidence_ids": str(db.review_sensory_evidence.find_one(key)["_id"])}, {"$set": {"stale": True}})
    return db.review_sensory_evidence.find_one(key)
