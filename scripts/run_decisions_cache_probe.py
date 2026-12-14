#!/usr/bin/env python3
"""Replay a small saved question set with shared context, with caching on/off."""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.run_whiskey_pipeline import database, openai_client
from src.decision_cache import cache_options, compact_specs, shared_context
from src.durable_identity import digest, now
from src.durable_sensory import _call, _dump, _value
from src.shadow_pipeline import source_from_submission
from src.tasting_cost_comparison import screening_questions


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline-run", default="tasting-cost-comparison-v2")
    parser.add_argument("--run-id", default="decisions-cache-probe-v1")
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument("--report-only", action="store_true")
    args = parser.parse_args()
    if not 1 <= args.limit <= 20:
        parser.error("probe limit must be between 1 and 20")
    db = database()
    sample = db.tasting_cost_comparison_runs.find_one({"run_id": args.baseline_run})
    if not sample:
        raise ValueError("Baseline run not found")
    ids = sample["review_ids"][:args.limit]
    context_hash = digest(shared_context())
    existing_run = db.decisions_cache_probe_runs.find_one({"run_id": args.run_id})
    config = {"review_ids": ids, "baseline_run": args.baseline_run, "context_hash": context_hash, "model": sample["model"]}
    if existing_run and any(existing_run.get(k) != v for k, v in config.items()):
        raise ValueError("Probe configuration changed; use a new run ID")
    if not existing_run and args.report_only:
        raise ValueError("Probe not found")
    if not args.report_only:
        db.decisions_cache_probe_runs.update_one({"run_id": args.run_id}, {"$setOnInsert": {**config, "context": shared_context(), "created_at": now()}}, upsert=True)
    client = None
    baseline = []
    for rid in ids:
        prior = db.tasting_cost_comparisons.find_one({"run_id": args.baseline_run, "review_id": rid, "method": "selective_decisions"})
        source_doc = db.submissions.find_one({"_id": rid})
        source = source_from_submission(source_doc) if source_doc else None
        if not prior or not source or digest(source.review_text) != prior["source_hash"]:
            raise ValueError(f"Baseline/source unavailable or changed: {rid}")
        baseline.append(prior)
        for variant in ("shared_uncached", "shared_cached"):
            key = {"run_id": args.run_id, "review_id": rid, "variant": variant}
            saved = db.decisions_cache_probes.find_one(key) or {}
            if args.report_only or saved.get("finished"):
                continue
            if client is None:
                client = openai_client()
            # Freeze original candidate sets to isolate token/cache effects from gating changes.
            stages = [("screening", compact_specs(screening_questions()))]
            details = compact_specs([{k: v for k, v in a.items() if k in ("phase", "concept_id", "axis", "axis_value", "question", "fingerprint")} for a in prior["answers"]])
            stages += [(f"detail_{i//350}", details[i:i+350]) for i in range(0, len(details), 350)]
            attempts = list(saved.get("attempts", []))
            answers = dict(saved.get("stage_answers", {}))
            for name, specs in stages:
                if name in answers:
                    continue
                response, _, metrics = _call(client, sample["model"], source.review_text, specs,
                    request_options=cache_options(source.review_text, sample["model"], enabled=variant == "shared_cached"))
                attempts.extend([{**m, "stage": name, "questions": len(specs)} for m in metrics])
                if response is not None:
                    answers[name] = [_dump(a) for a in (_value(response, "answers", []) or [])]
                db.decisions_cache_probes.update_one(key, {"$set": {"attempts": attempts, "stage_answers": answers,
                    "source_hash": digest(source.review_text), "context_hash": context_hash,
                    "finished": len(answers) == len(stages), "updated_at": now()}}, upsert=True)
                if response is None:
                    break
            print(f"{rid}: {variant}, {len(answers)}/{len(stages)} stages", flush=True)
    report = {"run_id": args.run_id, "reviews": len(ids), "context_hash": context_hash, "variants": {}}
    records = list(db.decisions_cache_probes.find({"run_id": args.run_id}))
    groups = {"original": baseline, **{variant: [r for r in records if r["variant"] == variant] for variant in ("shared_uncached", "shared_cached")}}
    for name, rows in groups.items():
        totals = Counter()
        latencies = []
        per_review = []
        for row in rows:
            metrics = row.get("attempts", [])
            for m in metrics:
                totals["requests"] += 1
                totals["unknown_usage_calls"] += bool(m.get("usage_unknown"))
                totals["requests_with_cache_reads"] += bool(m.get("cached_input_tokens"))
                totals["requests_with_cache_writes"] += bool(m.get("cache_write_tokens"))
                for field in ("input_tokens", "cached_input_tokens", "cache_write_tokens", "estimated_cost_usd"):
                    totals[field] += m.get(field, 0) or 0
            latencies.append(sum(m.get("duration_ms", 0) for m in metrics))
            per_review.append({"review_id": row["review_id"], "cost": sum(m.get("estimated_cost_usd", 0) or 0 for m in metrics),
                               "cached_tokens": sum(m.get("cached_input_tokens", 0) for m in metrics)})
        report["variants"][name] = {"reviews": len(rows), "metrics": dict(totals), "per_review": per_review,
            "finished_reviews": sum(bool(row.get("finished")) for row in rows),
            "cache_read_fraction": totals["cached_input_tokens"] / totals["input_tokens"] if totals["input_tokens"] else None,
            "median_summed_request_ms": statistics.median(latencies) if latencies else None,
            "cost_per_review": totals["estimated_cost_usd"] / len(rows) if rows else None}
    def probabilities(row):
        if "stage_answers" in row:
            answers = [answer for group in row["stage_answers"].values() for answer in group]
        else:
            answers = [a.get("raw") for a in row.get("answers", [])] + [a.get("raw") for a in row.get("screening", [])]
        return {a["name"]: a["probability"] for a in answers if a and isinstance(a.get("probability"), (int, float))}
    report["answer_checks"] = []
    report["cache_control_answer_checks"] = []
    for rid in ids:
        original = next((r for r in baseline if r["review_id"] == rid), None)
        for variant in ("shared_uncached", "shared_cached"):
            row = next((r for r in records if r["review_id"] == rid and r["variant"] == variant), None)
            if row and original:
                left, right = probabilities(original), probabilities(row)
                common = left.keys() & right.keys()
                report["answer_checks"].append({"review_id": rid, "variant": variant, "paired_predicates": len(common),
                    "mean_absolute_probability_change": statistics.mean(abs(left[k]-right[k]) for k in common) if common else None,
                    "threshold_flips_at_0_5": sum((left[k] >= .5) != (right[k] >= .5) for k in common)})
        off = next((r for r in records if r["review_id"] == rid and r["variant"] == "shared_uncached"), None)
        on = next((r for r in records if r["review_id"] == rid and r["variant"] == "shared_cached"), None)
        if off and on:
            left, right = probabilities(off), probabilities(on)
            common = left.keys() & right.keys()
            report["cache_control_answer_checks"].append({"review_id": rid, "paired_predicates": len(common),
                "changed_probabilities": sum(left[k] != right[k] for k in common)})
    report["notes"] = ["Small probe, not a corpus-wide forecast. Original question sets are frozen for all variants.",
        "Shared uncached/cached use identical context and compact questions; only cache controls differ.",
        "The cached sample includes cold writes. Question answers can change after prompt refactoring; accuracy is not established."]
    path = ROOT / "data" / f"{args.run_id}.json"
    path.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
