"""Offline reporting for the durable tasting pilot."""
from __future__ import annotations

import statistics
import math
from collections import Counter
from typing import Any
from .whiskey_tasting_ontology import CONCEPTS, TastingConceptId


def specific_only(observations):
    observations = set(observations)
    ancestors = set()
    for phase, cid in observations:
        try:
            parent = CONCEPTS[TastingConceptId(cid)].parent_id
        except (KeyError, ValueError):
            continue
        while parent:
            ancestors.add((phase, parent.value))
            parent = CONCEPTS[parent].parent_id
    return observations - ancestors


def report_run(db: Any, run_id: str) -> dict[str, Any]:
    run = db.extraction_runs.find_one({"run_id": run_id})
    if not run:
        raise ValueError(f"Unknown run: {run_id}")
    rows = list(db.review_sensory_evidence.find({"review_id": {"$in": run["review_ids"]}, "model": run["model"], "question_set": run["question_set"]}))
    identities = list(db.review_identities.find({"review_id": {"$in": run["review_ids"]}}))
    samples, totals, prior_totals, phase_counts, concepts, levels, statuses, audit = [], Counter(), Counter(), Counter(), Counter(), Counter(), Counter(), []
    matrix_counts, other_counts = Counter(), Counter()
    comparisons = Counter()
    identity_metrics = Counter()
    for identity in identities:
        for provenance in identity.get("provenance", []):
            if provenance.get("metrics"):
                for key, value in provenance["metrics"].items():
                    if isinstance(value, (int, float)):
                        identity_metrics[key] += value
    agreement_audit = []
    for row in rows:
        answers = row.get("answers", [])
        statuses.update(a.get("status", "missing") for a in answers)
        matrix_counts.update(a.get("status", "missing") for a in answers if a.get("concept_id"))
        flags = [(a.get("phase"), a.get("concept_id")) for a in answers if a.get("status") == "answered" and a.get("concept_id") and (a.get("probability") or 0) >= 0.5]
        for phase, concept in flags:
            phase_counts[phase] += 1
            definition = CONCEPTS[TastingConceptId(concept)]
            concepts[definition.family.value if definition.family else "unknown"] += 1
            levels[definition.level.value] += 1
            if concept.startswith("other."):
                other_counts["global" if concept == "other.unknown" else "family"] += 1
        prior = db.parsed_reviews_tasting_structured_shadow.find_one({"run_id": "tasting-100-pilot-1", "source.uuid": row["review_id"]})
        comparison = None
        if prior:
            observations = prior.get("metadata", {}).get("tasting_profile", {}).get("observations", [])
            old = specific_only((x.get("phase"), x.get("concept_id")) for x in observations)
            new = specific_only(flags)
            comparison = {"old_only": sorted(old - new), "new_only": sorted(new - old), "shared": len(old & new)}
            comparisons["matched"] += 1
            comparisons["disagreements"] += bool(old != new)
            comparisons["legacy_observations"] += len(old)
            comparisons["decisions_observations"] += len(new)
            comparisons["shared_observations"] += len(old & new)
        other = any(cid.startswith("other.") for _, cid in flags)
        borderline = sum(1 for a in answers if a.get("concept_id") and a.get("probability") is not None and 0.5 <= a["probability"] < 0.7)
        item = {"review_id": row["review_id"], "other": other, "borderline_count": borderline, "comparison": comparison}
        if other or borderline or (comparison and (comparison["old_only"] or comparison["new_only"])):
            audit.append(item)
        elif comparison:
            agreement_audit.append(item)
        if len(samples) < 12:
            source = db.submissions.find_one({"_id": row["review_id"]}) or {}
            samples.append({"review_id": row["review_id"], "title": source.get("title"),
                            "review_excerpt": str(source.get("selftext") or source.get("first_comment") or "")[:500],
                            "selected_concepts": flags[:20], "comparison": comparison})
        for attempt in row.get("attempts", []):
            totals["requests"] += 1
            for key in ("input_tokens", "cached_input_tokens", "cache_write_tokens", "output_tokens", "estimated_cost_usd"):
                totals[key] += attempt.get(key, 0) or 0
        submitted = sum(a.get("question_count", 0) for a in row.get("attempts", []) if a.get("status") == "success")
        if submitted < len(answers):
            previous = db.review_sensory_evidence.find_one({"review_id": row["review_id"], "source_hash": row["source_hash"],
                                                           "model": row["model"], "question_set": {"$ne": row["question_set"]}})
            if previous:
                prior_totals["reviews"] += 1
                for attempt in previous.get("attempts", []):
                    prior_totals["requests"] += 1
                    for key in ("input_tokens", "cached_input_tokens", "cache_write_tokens", "output_tokens", "estimated_cost_usd"):
                        prior_totals[key] += attempt.get(key, 0) or 0
    elapsed = sorted(float(r.get("elapsed_ms", 0)) for r in rows if r.get("status") == "complete")
    fresh_elapsed = sorted(float(r.get("elapsed_ms", 0)) for r in rows if r.get("status") == "complete" and
                           sum(a.get("question_count", 0) for a in r.get("attempts", []) if a.get("status") == "success") >= 450)
    request_latencies = sorted(a["duration_ms"] for r in rows for a in r.get("attempts", [])
                               if a.get("status") == "success" and a.get("duration_ms") is not None)
    profiles = list(db.whiskey_sensory_profiles.find({"model": run["model"], "question_set": run["question_set"], "stale": False}))
    return {"run_id": run_id, "sample_count": len(run["review_ids"]), "evidence_count": len(rows),
            "complete_count": sum(r.get("status") == "complete" for r in rows),
            "partial_count": sum(r.get("status") != "complete" for r in rows),
            "identity_status": dict(Counter(i.get("status") for i in identities)),
            "profile_count": len(profiles), "phase_selected_counts": dict(phase_counts),
            "family_selected_counts": dict(concepts), "specificity_counts": dict(levels), "answer_status": dict(statuses),
            "matrix_answer_status": dict(matrix_counts), "other_selected_counts": dict(other_counts),
            "matrix_probability_coverage": matrix_counts["answered"] / (len(run["review_ids"]) * 432) if run["review_ids"] else None,
            "comparison": dict(comparisons), "metrics": dict(totals), "identity_metrics": dict(identity_metrics),
            "profile_rebuild_ms": run.get("profile_rebuild_ms"), "prior_reused_evidence_metrics": dict(prior_totals),
            "median_elapsed_ms": statistics.median(elapsed) if elapsed else None,
            "p95_elapsed_ms": elapsed[math.ceil(len(elapsed) * .95) - 1] if elapsed else None,
            "fresh_review_latency": {"count": len(fresh_elapsed), "median_ms": statistics.median(fresh_elapsed) if fresh_elapsed else None,
                                     "p95_ms": fresh_elapsed[math.ceil(len(fresh_elapsed) * .95) - 1] if fresh_elapsed else None},
            "request_latency": {"count": len(request_latencies), "median_ms": statistics.median(request_latencies) if request_latencies else None,
                                "p95_ms": request_latencies[math.ceil(len(request_latencies) * .95) - 1] if request_latencies else None},
            "hierarchy_inconsistencies": sum(p.get("hierarchy_inconsistencies", 0) for p in profiles),
            "audit_queue": audit + agreement_audit[:10], "examples": samples,
            "notes": ["Probabilities estimate review evidence, not flavor intensity.", "Agreement is not accuracy.",
                      "The 0.50 reporting threshold is provisional and requires audit."]}


def markdown(report: dict[str, Any]) -> str:
    coverage = report["matrix_probability_coverage"]
    coverage_text = f"{coverage:.1%}" if coverage is not None else "unavailable"
    lines = [f"# Durable whiskey sensory pilot: {report['run_id']}", "",
             f"Reviews: {report['complete_count']} complete / {report['sample_count']} sampled; {report['partial_count']} partial.",
             f"Identity status: {report['identity_status']}", f"Profiles: {report['profile_count']}",
             f"Median elapsed: {report['median_elapsed_ms']} ms; p95: {report['p95_elapsed_ms']} ms.",
             f"Fresh full-matrix reviews (excluding reused smoke evidence): {report['fresh_review_latency']}",
             f"Individual Decisions request latency: {report['request_latency']}",
             f"Usage: {report['metrics']}", f"Phase selections: {report['phase_selected_counts']}",
             f"Identity usage: {report['identity_metrics']}; profile rebuild: {report['profile_rebuild_ms']} ms.",
             f"Prior evidence costs for reused answers: {report['prior_reused_evidence_metrics']}",
             f"Answer status: {report['answer_status']}; specificity: {report['specificity_counts']}",
             f"Matrix probability coverage: {coverage_text}; Other selections: {report['other_selected_counts']}",
             f"Family selections: {report['family_selected_counts']}", f"Baseline comparisons: {report['comparison']}",
             f"Hierarchy inconsistencies: {report['hierarchy_inconsistencies']}",
             f"Audit queue: {len(report['audit_queue'])} reviews.", "", "## Examples", ""]
    for sample in report["examples"]:
        lines.extend([f"- {sample['review_id']} — {sample['title']}: {sample['selected_concepts']}",
                      f"  Review excerpt: {sample['review_excerpt']}"])
    lines.extend(["", *report["notes"], ""])
    return "\n".join(lines)
