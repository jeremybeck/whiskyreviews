"""Paired, tasting-only comparison of compact SO and selective Decisions."""
from __future__ import annotations

import math
import statistics
import time
from collections import Counter
from typing import Any

from .decision_extraction import FAMILY_INSTRUCTIONS, PRICE_PER_MILLION, _metrics
from .durable_identity import digest, now
from .durable_reporting import specific_only
from .durable_sensory import RATES, _call, _dump, _question, _value, make_questions
from .whiskey_tasting_ontology import CONCEPTS, ConceptLevel, FlavorFamily, ONTOLOGY_VERSION, SensoryPhase, WhiskeyTastingProfile

VERSION = "tasting-cost-v2"
CACHE_VERSION = "tasting-cost-shared-cache-v1"
THRESHOLD = 0.5  # Pilot screening threshold; not a calibrated acceptance rule.


def screening_questions() -> list[dict[str, Any]]:
    items = [{"family": family.value, "phase": None, "question": _question(f"family_{family.value}", instruction)}
             for family, instruction in FAMILY_INSTRUCTIONS.items()]
    items.extend({"family": family.value, "phase": phase.value,
                  "question": _question(f"phase_{family.value}_{phase.value}",
                      instruction + f" Is the evidence explicitly attributed to the {phase.value}, not another phase?")}
                 for family, instruction in FAMILY_INSTRUCTIONS.items() for phase in SensoryPhase)
    return items


def detail_questions(family_phases: set[tuple[str, str]], model: str) -> list[dict[str, Any]]:
    specs = []
    for phase in SensoryPhase:
        for cid, definition in CONCEPTS.items():
            if definition.family is not None and (definition.family.value, phase.value) not in family_phases:
                continue
            parent = CONCEPTS[definition.parent_id].label if definition.parent_id else None
            if definition.level == ConceptLevel.OTHER:
                known = [d.label for d in CONCEPTS.values() if d.level != ConceptLevel.OTHER and
                         (definition.family is None or d.family == definition.family)]
                note = f"a specific note outside {'the ' + definition.family.value + ' family taxonomy' if definition.family else 'all eight families'}; known terms: {', '.join(dict.fromkeys(known))}"
            else:
                note = definition.label + (f" ({parent})" if parent else "")
                if definition.aliases:
                    note += "; synonyms: " + ", ".join(definition.aliases)
            question = _question("q_" + digest([phase.value, cid.value])[:24],
                f"Is {note} explicitly described in the {phase.value}? Do not infer a specific child from a broad note or infer the phase.")
            specs.append({"phase": phase.value, "concept_id": cid.value, "question": question,
                          "fingerprint": digest({"question": question, "model": model})})
    # The same core axes in both approaches; choices include unsupported.
    for item in make_questions(model):
        if item.get("axis"):
            specs.append(item)
    return specs


def _record(db: Any, key: dict[str, Any], updates: dict[str, Any]) -> None:
    db.tasting_cost_comparisons.update_one(key, {"$set": updates, "$setOnInsert": {"created_at": now()}}, upsert=True)


def structured(db: Any, client: Any, run_id: str, review_id: str, text: str, model: str, *, version: str = VERSION) -> dict[str, Any]:
    key = {"run_id": run_id, "review_id": review_id, "method": "structured", "version": version}
    prior = db.tasting_cost_comparisons.find_one(key)
    if prior and (prior.get("model") != model or prior.get("source_hash") != digest(text)):
        raise ValueError("Existing run uses different model or review text")
    if prior and prior.get("finished"):
        return prior
    prompt = ("Extract only the tasting profile explicitly described in this review. Use the most specific supported "
              "ontology concept ID; do not infer a specific child from a broad note or infer a phase. "
              "Use Other only for a stated note outside the ontology, never for uncertainty. "
              "Only include supported basic tastes, body, textures, heat, astringency, finish length, balance, "
              "and complexity. Do not extract identity or infer expected flavors.\n\nReview:\n" + text)
    started = time.perf_counter()
    attempts = list((prior or {}).get("attempts", []))
    for retry in range(3):
        request_start = time.perf_counter()
        received = False
        try:
            response = client.responses.parse(model=model, input=prompt, text_format=WhiskeyTastingProfile)
            received = True
            request_elapsed = (time.perf_counter() - request_start) * 1000
            metric = _metrics(response, request_elapsed, model, "structured_outputs").model_dump(mode="json")
            attempts.append({"status": "success", **metric})
            parsed = _value(response, "output_parsed")
            elapsed = (prior or {}).get("elapsed_ms", 0) + (time.perf_counter() - started) * 1000
            if parsed is None:
                updates = {"finished": True, "status": "refused_or_incomplete", "metrics": metric, "elapsed_ms": elapsed}
            else:
                profile = WhiskeyTastingProfile.model_validate(parsed).model_dump(mode="json")
                updates = {"finished": True, "status": "complete", "profile": profile, "metrics": metric, "elapsed_ms": elapsed}
            break
        except Exception as exc:
            attempts.append({"status": "error", "requests": 0 if received else 1, "duration_ms": (time.perf_counter()-request_start)*1000,
                             "error": f"{type(exc).__name__}: {exc}", "usage_unknown": True})
            transient = getattr(exc, "status_code", None) in (408, 409, 429, 500, 502, 503, 504) or type(exc).__name__ in ("APIConnectionError", "APITimeoutError")
            updates = {"finished": False, "status": "error", "error": f"{type(exc).__name__}: {exc}",
                       "elapsed_ms": (prior or {}).get("elapsed_ms", 0) + (time.perf_counter() - started) * 1000, "usage_unknown": True}
            if not transient or retry == 2:
                break
            time.sleep(0.5 * (2 ** retry))
    updates["attempts"] = attempts
    updates.update({"model": model, "ontology_version": ONTOLOGY_VERSION, "source_hash": digest(text), "updated_at": now()})
    _record(db, key, updates)
    return db.tasting_cost_comparisons.find_one(key)


def selective(db: Any, client: Any, run_id: str, review_id: str, text: str, model: str, *, shared_context_cache: bool = False) -> dict[str, Any]:
    key = {"run_id": run_id, "review_id": review_id, "method": "selective_decisions", "version": CACHE_VERSION if shared_context_cache else VERSION}
    from .decision_cache import cache_options, compact_specs, shared_context
    options = cache_options(text, model) if shared_context_cache else None
    prior = db.tasting_cost_comparisons.find_one(key) or {}
    if prior and (prior.get("model") != model or prior.get("source_hash") != digest(text)):
        raise ValueError("Existing run uses different model or review text")
    if prior.get("finished"):
        return prior
    started = time.perf_counter()
    attempts = list(prior.get("attempts", []))
    screening = prior.get("screening")
    if screening is None:
        specs = screening_questions()
        if shared_context_cache:
            specs = compact_specs(specs)
        response, _, batch_attempts = _call(client, model, text, specs, request_options=options)
        attempts.extend([{**a, "stage": "screening", "questions": len(specs)} for a in batch_attempts])
        if response is None:
            _record(db, key, {"status": "screening_error", "finished": False, "attempts": attempts,
                              "model": model, "source_hash": digest(text), "elapsed_ms": prior.get("elapsed_ms", 0) + (time.perf_counter()-started)*1000})
            return db.tasting_cost_comparisons.find_one(key)
        answers = {_value(a, "name"): a for a in (_value(response, "answers", []) or [])}
        screening = []
        for spec in specs:
            answer = answers.get(spec["question"]["name"])
            probability = _value(answer, "probability") if answer is not None else None
            valid = isinstance(probability, (int, float)) and 0 <= probability <= 1
            screening.append({"family": spec["family"], "phase": spec["phase"], "question": spec["question"],
                              "probability": float(probability) if valid else None, "raw": _dump(answer) if answer is not None else None,
                              "status": "answered" if valid else "refused" if _value(answer, "type") == "refusal" else "missing"})
        # Save the first call before making any dependent request.
        _record(db, key, {"status": "screened", "finished": False, "screening": screening, "attempts": attempts,
                          "model": model, "source_hash": digest(text), "ontology_version": ONTOLOGY_VERSION,
                          "threshold": THRESHOLD, "elapsed_ms": prior.get("elapsed_ms", 0) + (time.perf_counter()-started)*1000})
        if shared_context_cache:
            _record(db, key, {"cache_context_hash": digest(shared_context()), "cache_options": options["extra_body"]})
        prior = db.tasting_cost_comparisons.find_one(key)
        started = time.perf_counter()
    families = {a["family"] for a in screening if a.get("phase") is None and a["probability"] is not None and a["probability"] >= THRESHOLD}
    family_phases = {(a["family"], a["phase"]) for a in screening if a.get("phase") is not None and
                     a["family"] in families and a["probability"] is not None and a["probability"] >= THRESHOLD}
    specs = detail_questions(family_phases, model)
    if shared_context_cache:
        specs = compact_specs(specs)
    existing = {a["fingerprint"]: a for a in prior.get("answers", [])}
    pending = [s for s in specs if s["fingerprint"] not in existing]
    for offset in range(0, len(pending), 350):
        chunk = pending[offset:offset + 350]
        response, _, batch_attempts = _call(client, model, text, chunk, request_options=options)
        attempts.extend([{**a, "stage": "detail", "questions": len(chunk)} for a in batch_attempts])
        if response is None:
            _record(db, key, {"status": "detail_error", "finished": False, "answers": list(existing.values()), "attempts": attempts,
                              "elapsed_ms": prior.get("elapsed_ms", 0) + (time.perf_counter()-started)*1000})
            return db.tasting_cost_comparisons.find_one(key)
        returned = {_value(a, "name"): a for a in (_value(response, "answers", []) or [])}
        for spec in chunk:
            answer = returned.get(spec["question"]["name"])
            probability = _value(answer, "probability") if answer is not None else None
            choice = _value(answer, "choice") if answer is not None else None
            valid = ((spec["question"]["type"] == "predicate" and isinstance(probability, (int, float)) and 0 <= probability <= 1) or
                     (spec["question"]["type"] == "choice" and choice in [x["value"] for x in spec["question"]["choices"]]))
            existing[spec["fingerprint"]] = {**spec, "status": "answered" if valid else "refused" if _value(answer, "type") == "refusal" else "missing",
                                             "probability": float(probability) if valid and probability is not None else None,
                                             "choice": choice if valid else None, "raw": _dump(answer) if answer is not None else None}
        _record(db, key, {"answers": list(existing.values()), "attempts": attempts, "status": "detail_partial", "finished": False,
                          "elapsed_ms": prior.get("elapsed_ms", 0) + (time.perf_counter()-started)*1000})
    complete = all(a["status"] == "answered" for a in screening) and all(a["status"] == "answered" for a in existing.values())
    _record(db, key, {"status": "complete" if complete else "partial", "finished": True, "answers": list(existing.values()),
                      "attempts": attempts, "admitted_families": sorted(families), "threshold": THRESHOLD,
                      "admitted_family_phases": sorted([list(pair) for pair in family_phases]),
                      "elapsed_ms": prior.get("elapsed_ms", 0) + (time.perf_counter()-started)*1000, "updated_at": now()})
    return db.tasting_cost_comparisons.find_one(key)


def summarize(rows: list[dict[str, Any]], sample_ids: list[str]) -> dict[str, Any]:
    by_method = {method: [r for r in rows if r.get("method") == method] for method in ("structured", "selective_decisions")}
    result: dict[str, Any] = {"sample_count": len(sample_ids), "methods": {}, "comparison": {}, "examples": [], "audit_candidates": [],
        "rate_card_per_million": {"structured_outputs": PRICE_PER_MILLION["structured_outputs"]["gpt-6-luna"], "decisions": RATES},
        "notes": ["The 0.50 family and phase thresholds are provisional; unevaluated decisions are not negative results.", "Agreement is not accuracy; human audit is required.",
                  "Costs exclude identity extraction and assume the bundled rate card; failed calls may have unknown charges.",
                  "30,000-review projections assume the observed review mix and prompt-cache hit rates."]}
    for method, data in by_method.items():
        totals = Counter()
        stages: dict[str, Counter] = {}
        times = []
        for row in data:
            metrics = row.get("attempts", []) or ([row.get("metrics", {})] if method == "structured" else [])
            for metric in metrics:
                totals["requests"] += metric.get("requests", 1)
                totals["usage_unknown_calls"] += bool(metric.get("usage_unknown"))
                for key in ("input_tokens", "cached_input_tokens", "cache_write_tokens", "output_tokens", "estimated_cost_usd"):
                    totals[key] += metric.get(key, 0) or 0
                if method == "selective_decisions":
                    stage = stages.setdefault(metric.get("stage", "unknown"), Counter())
                    stage["requests"] += 1
                    stage["questions"] += metric.get("questions", 0)
                    stage["input_tokens"] += metric.get("input_tokens", 0) or 0
                    stage["estimated_cost_usd"] += metric.get("estimated_cost_usd", 0) or 0
            if row.get("finished"):
                times.append(row.get("elapsed_ms", 0))
        times.sort()
        result["methods"][method] = {"attempted": len(data), "complete": sum(r.get("status") == "complete" for r in data),
            "partial_or_error": sum(r.get("status") != "complete" for r in data), "metrics": dict(totals),
            "cost_per_review": totals["estimated_cost_usd"] / len(data) if data else None,
            "projected_cost_30000": totals["estimated_cost_usd"] / len(data) * 30000 if data else None,
            "stage_metrics": {key: dict(value) for key, value in stages.items()},
            "mean_admitted_family_phases": statistics.mean(len(r.get("admitted_family_phases", [])) for r in data) if data and method == "selective_decisions" else None,
            "median_ms": statistics.median(times) if times else None, "p95_ms": times[math.ceil(len(times)*.95)-1] if times else None}
    left = {r["review_id"]: r for r in by_method["structured"] if r.get("status") == "complete"}
    right = {r["review_id"]: r for r in by_method["selective_decisions"] if r.get("status") == "complete"}
    paired = sorted(left.keys() & right.keys())
    counts = Counter()
    for rid in paired:
        a = specific_only((o["phase"], o["concept_id"]) for o in left[rid]["profile"]["observations"])
        b = specific_only((o["phase"], o["concept_id"]) for o in right[rid]["answers"]
                          if o.get("concept_id") and o.get("status") == "answered" and (o.get("probability") or 0) >= THRESHOLD)
        counts["structured_observations"] += len(a)
        counts["decisions_observations"] += len(b)
        counts["shared_observations"] += len(a & b)
        counts["reviews_with_disagreement"] += a != b
        admitted = {tuple(pair) for pair in right[rid].get("admitted_family_phases", [])}
        pruned = []
        for phase, cid in a:
            from .whiskey_tasting_ontology import TastingConceptId
            family = CONCEPTS[TastingConceptId(cid)].family
            if family is not None and (family.value, phase) not in admitted:
                counts["structured_observations_in_pruned_family_phases"] += 1
                pruned.append((phase, cid))
        so_axes = set()
        profile = left[rid]["profile"]
        so_axes.update(("basic_taste", value) for value in profile.get("basic_tastes", []))
        so_axes.update(("texture", value) for value in profile.get("textures", []))
        for axis in ("body", "heat", "astringency", "finish_length", "balance", "complexity"):
            if profile.get(axis) is not None:
                so_axes.add((axis, profile[axis]))
        decision_axes = set()
        for item in right[rid]["answers"]:
            if not item.get("axis") or item.get("status") != "answered":
                continue
            if item.get("axis_value") and (item.get("probability") or 0) >= THRESHOLD:
                decision_axes.add((item["axis"], item["axis_value"]))
            elif item.get("choice") not in (None, "unsupported"):
                decision_axes.add((item["axis"], item["choice"]))
        counts["structured_axes"] += len(so_axes)
        counts["decisions_axes"] += len(decision_axes)
        counts["shared_axes"] += len(so_axes & decision_axes)
        if a != b or so_axes != decision_axes:
            result["audit_candidates"].append({"review_id": rid, "structured_only": sorted(a-b),
                                               "decisions_only": sorted(b-a), "pruned_structured_observations": sorted(pruned),
                                               "structured_axes_only": sorted(so_axes-decision_axes),
                                               "decisions_axes_only": sorted(decision_axes-so_axes)})
        if len(result["examples"]) < 12:
            result["examples"].append({"review_id": rid, "screened_families": right[rid]["admitted_families"],
                                       "screened_family_phases": right[rid].get("admitted_family_phases", []),
                                       "structured_only": sorted(a-b), "decisions_only": sorted(b-a), "shared": sorted(a&b)})
    result["comparison"] = {"paired_complete": len(paired), **dict(counts)}
    return result


def markdown(report: dict[str, Any]) -> str:
    lines = ["# Tasting-only cost comparison", "", f"Sample: {report['sample_count']} reviews", "",
             "| Method | Complete | Input tokens | Output tokens | Cost | Cost / review | Projected 30,000 | Median | p95 |",
             "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for name, row in report["methods"].items():
        m = row["metrics"]
        lines.append(f"| {name} | {row['complete']} | {m.get('input_tokens', 0)} | {m.get('output_tokens', 0)} | ${m.get('estimated_cost_usd', 0):.4f} | ${row.get('cost_per_review') or 0:.5f} | ${row.get('projected_cost_30000') or 0:.2f} | {row.get('median_ms') or 0:.0f} ms | {row.get('p95_ms') or 0:.0f} ms |")
    lines += ["", f"Comparison: {report['comparison']}",
              f"Decisions request breakdown: {report['methods']['selective_decisions']['stage_metrics']}",
              "", *report["notes"], "", "## Examples", ""]
    for row in report["examples"]:
        lines.append(f"- {row['review_id']} — {row.get('title')}: family/phase pairs={row['screened_family_phases']}; structured only={row['structured_only']}; decisions only={row['decisions_only']}; shared={row['shared']}\n  Review excerpt: {row.get('review_excerpt', '')}")
    return "\n".join(lines) + "\n"
