"""Deterministic, source-linked app data from a read-only published catalog."""
from collections import defaultdict
from contextlib import closing
from datetime import datetime, timezone
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from statistics import mean, median
from typing import Any

from bson.json_util import loads

from ..whiskey_tasting_ontology import CONCEPTS, ONTOLOGY_VERSION
from .database import connect
from .quality import logical_hash

BUNDLE_VERSION = "whisky-app-v1"
PHASES = ("nose", "palate", "finish")
QUOTE_LIMIT = 160
JsonObject = dict[str, Any]


def json_bytes(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2,
                       allow_nan=False) + "\n").encode("utf-8")


def ontology_document() -> JsonObject:
    return {"ontology_version": ONTOLOGY_VERSION, "concepts": [
        definition.model_dump(mode="json")
        for _, definition in sorted(CONCEPTS.items(), key=lambda item: item[0].value)
    ]}


def _excerpt(text: str, sections: str) -> str:
    # Only the selected tasting's verified spans, never an entire comparison post.
    parts: list[str] = []
    for span in loads(sections):
        start, end = span["start"], span["end"]
        if not (isinstance(start, int) and isinstance(end, int) and 0 <= start < end <= len(text)):
            raise ValueError("Invalid tasting source span")
        parts.append(text[start:end])
    quote = " ".join(" ".join(parts).split())
    return quote if len(quote) <= QUOTE_LIMIT else quote[:QUOTE_LIMIT - 1].rstrip() + "…"


def _resolve(identifier: str, redirects: dict[str, str], targets: set[str]) -> str:
    seen: set[str] = set()
    while identifier in redirects:
        if identifier in seen:
            raise ValueError("Redirect cycle")
        seen.add(identifier)
        identifier = redirects[identifier]
    if identifier not in targets:
        raise ValueError(f"Redirect has no exported target: {identifier}")
    return identifier


def check_compatibility(previous: JsonObject, current: JsonObject) -> None:
    """Reject loss of any previously addressable expression or release ID."""
    for records, redirects_key, key in (("expressions", "redirects", "expression_id"),
                                        ("releases", "release_redirects", "release_id")):
        targets = {row[key] for row in current[records]}
        redirects = {row["source_id"]: row["target_id"] for row in current[redirects_key]}
        prior_ids = {row[key] for row in previous[records]}
        prior_ids.update(row["source_id"] for row in previous[redirects_key])
        for identifier in sorted(prior_ids | set(redirects)):
            _resolve(identifier, redirects, targets)


def _build(conn: sqlite3.Connection, run_id: str, generated_at: str) -> tuple[JsonObject, JsonObject]:
    if not conn.execute("SELECT 1 FROM extraction_run WHERE run_id = ?", (run_id,)).fetchone():
        raise ValueError(f"Unknown catalog run: {run_id}")
    ontology = ontology_document()
    concepts = {row["concept_id"]: row for row in ontology["concepts"]}
    reviews: dict[str, JsonObject] = {}
    for row in conn.execute("""
        SELECT r.review_id, r.reviewer, a.expression_id, a.release_id, p.permalink, c.text, u.sections
        FROM active_tasting r JOIN review_assignment a USING (review_id)
        JOIN source_content c USING (content_id) JOIN source_post p USING (post_id)
        JOIN extraction_unit u ON u.unit_id = r.selected_unit_id
        WHERE r.run_id = ? ORDER BY r.review_id
    """, (run_id,)):
        reviews[row["review_id"]] = {
            "review_id": row["review_id"], "expression_id": row["expression_id"],
            "reviewer": row["reviewer"], "permalink": row["permalink"],
            "release_id": row["release_id"], "picks": {phase: [] for phase in PHASES},
            "phases_described": [], "rating": None,
            "quote_excerpt": _excerpt(row["text"], row["sections"]),
        }
    expression_ids = {row["expression_id"] for row in reviews.values()}
    raw_redirects = {row[0]: row[1] for row in conn.execute("SELECT source_id, target_id FROM expression_redirect")}
    if expression_ids & raw_redirects.keys():
        raise ValueError("Active assignment points to a redirected expression")
    redirects = [{"source_id": source, "target_id": _resolve(source, raw_redirects, expression_ids)}
                 for source in sorted(raw_redirects)]
    aliases = [dict(row) for row in conn.execute("""
        SELECT expression_id, alias, scope_producer_id FROM expression_alias
        ORDER BY expression_id, alias_key, coalesce(scope_producer_id, ''), alias
    """) if row["expression_id"] in expression_ids or row["expression_id"] in raw_redirects]
    for alias in aliases:
        alias["expression_id"] = _resolve(alias["expression_id"], raw_redirects, expression_ids)
    producers: dict[str, list[JsonObject]] = defaultdict(list)
    for row in conn.execute("""
        SELECT ep.expression_id, p.producer_id, p.display_name, ep.role
        FROM expression_producer ep JOIN producer p USING (producer_id)
        ORDER BY ep.expression_id, ep.role, p.producer_id
    """):
        value = dict(row)
        producers[value.pop("expression_id")].append(value)
    attributes: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    for row in conn.execute("SELECT expression_id, attribute, value FROM catalog_attribute ORDER BY 1, 2, 3"):
        attributes[row[0]][row[1]].append(row[2])
    expressions = [dict(row) | {"producers": producers[row["expression_id"]],
                               "attributes": dict(attributes[row["expression_id"]]),
                               "aliases": sorted({a["alias"] for a in aliases
                                                  if a["expression_id"] == row["expression_id"]})}
                   for row in conn.execute("SELECT * FROM expression ORDER BY expression_id")
                   if row["expression_id"] in expression_ids]
    releases = [dict(row) for row in conn.execute("SELECT * FROM whiskey_release ORDER BY release_id")
                if row["expression_id"] in expression_ids]

    phase_reviews: dict[tuple[str, str], set[str]] = defaultdict(set)
    direct: dict[tuple[str, str, str], set[str]] = defaultdict(set)
    rolled: dict[tuple[str, str, str], set[str]] = defaultdict(set)
    for row in conn.execute("""
        SELECT p.review_id, p.phase, s.ontology_version FROM sensory_phase p
        JOIN sensory_record s USING (review_id) ORDER BY p.review_id, p.phase
    """):
        review = reviews.get(row["review_id"])
        if review is None:
            continue
        if row["ontology_version"] != ONTOLOGY_VERSION:
            raise ValueError("Unsupported sensory ontology version")
        review["phases_described"].append(row["phase"])
        phase_reviews[review["expression_id"], row["phase"]].add(row["review_id"])
    for row in conn.execute("SELECT * FROM sensory_observation ORDER BY review_id, observation_index"):
        review = reviews.get(row["review_id"])
        if review is None:
            continue
        concept = row["concept_id"]
        if row["ontology_version"] != ONTOLOGY_VERSION or concept not in concepts:
            raise ValueError(f"Unknown exported sensory concept: {concept}")
        if row["polarity"] not in (None, "positive"):
            continue
        phase = row["phase"]
        if phase not in review["phases_described"]:
            raise ValueError("Observation has no described phase")
        review["picks"][phase].append(concept)
        direct[review["expression_id"], phase, concept].add(row["review_id"])
        while concept:
            rolled[review["expression_id"], phase, concept].add(row["review_id"])
            concept = concepts[concept]["parent_id"]
    for review in reviews.values():
        review["picks"] = {phase: sorted(set(ids)) for phase, ids in review["picks"].items()}

    ratings: dict[tuple[str, Decimal, Decimal], list[float]] = defaultdict(list)
    for row in conn.execute("SELECT * FROM rating_claim WHERE status = 'accepted' AND run_id = ? ORDER BY archive_id", (run_id,)):
        review = reviews.get(row["review_id"])
        if review is None:
            continue
        low, high = Decimal(row["scale_min"]), Decimal(row["scale_max"])
        if not low.is_finite() or not high.is_finite() or high <= low:
            raise ValueError("Invalid accepted rating scale")
        # Preserve the stated scale; normalized_score is never pooled across scales.
        score = float(low + Decimal(str(row["normalized_score"])) * (high - low) / 100)
        if review["rating"] is not None:
            raise ValueError("Multiple accepted ratings for one tasting")
        review["rating"] = {"score": score, "raw_score": row["raw_score"],
                            "scale_min": float(low), "scale_max": float(high),
                            "scale_source": row["scale_source"]}
        ratings[review["expression_id"], low, high].append(score)
    rating_summaries = [{"expression_id": expression, "scale_min": float(low), "scale_max": float(high),
                         "scale_label": f"{low.normalize():f}–{high.normalize():f}",
                         "n": len(scores), "mean": mean(scores), "median": median(scores)}
                        for (expression, low, high), scores in sorted(ratings.items())]
    fingerprints = []
    families = sorted(key for key, value in concepts.items() if value["level"] == "family")
    rolled_concepts: dict[tuple[str, str], set[str]] = defaultdict(set)
    for expression, phase, concept in rolled:
        rolled_concepts[expression, phase].add(concept)
    for expression in sorted(expression_ids):
        for phase in PHASES:
            ids = set(families) | rolled_concepts[expression, phase]
            fingerprints.append({"expression_id": expression, "phase": phase,
                                 "phase_review_count": len(phase_reviews[expression, phase]),
                                 "concept_counts": [{"concept_id": concept, "level": concepts[concept]["level"],
                                                     "count": len(rolled.get((expression, phase, concept), ())),
                                                     "direct_count": len(direct.get((expression, phase, concept), ()))}
                                                    for concept in sorted(ids)]})
    total = conn.execute("SELECT count(*) FROM active_tasting WHERE run_id = ?", (run_id,)).fetchone()[0]
    pending_units = conn.execute("SELECT count(*) FROM unit_disposition WHERE run_id = ? AND disposition = 'pending'", (run_id,)).fetchone()[0]
    bundle: JsonObject = {
        "expressions": expressions, "aliases": aliases, "redirects": redirects, "releases": releases,
        "release_redirects": [], "fingerprints": fingerprints, "ratings": rating_summaries,
        "reviews": list(reviews.values()),
        "meta": {"bundle_version": BUNDLE_VERSION, "ontology_version": ONTOLOGY_VERSION,
                 "run_id": run_id, "catalog_logical_hash": logical_hash(conn), "generated_at": generated_at,
                 "counts": {"expressions_exported": len(expressions),
                            "expressions_total": conn.execute("SELECT count(*) FROM expression").fetchone()[0],
                            "tastings_assigned": len(reviews), "tastings_total": total,
                            "tastings_unassigned": total - len(reviews), "pending_units": pending_units,
                            "releases": len(releases), "accepted_ratings": sum(len(v) for v in ratings.values())}},
    }
    bundle["meta"]["bundle_hash"] = bundle_hash(bundle, ontology)
    return bundle, ontology


def bundle_hash(bundle: JsonObject, ontology: JsonObject) -> str:
    meta = {key: value for key, value in bundle["meta"].items() if key not in ("generated_at", "bundle_hash")}
    return sha256(json_bytes({"bundle": bundle | {"meta": meta}, "ontology": ontology})).hexdigest()


def export_app_bundle(database: Path, output: Path, *, run_id: str = "whiskey-full-multi-v2",
                      generated_at: str | None = None, previous: Path | None = None) -> JsonObject:
    """Write a new bundle directory only after all validation succeeds.

    Inject generated_at for byte-for-byte replay. The content hash always excludes
    that timestamp. Existing outputs are refused, so failed checks preserve them.
    """
    if output.exists():
        raise ValueError(f"Output already exists: {output}")
    with closing(connect(database, read_only=True)) as conn:
        conn.execute("BEGIN")  # One consistent read snapshot, including the logical hash.
        bundle, ontology = _build(conn, run_id, generated_at if generated_at is not None else
                                  datetime.now(timezone.utc).isoformat())
    if previous is not None:
        check_compatibility(json.loads((previous / "bundle.json").read_text(encoding="utf-8")), bundle)
    output.mkdir(parents=True)
    (output / "bundle.json").write_bytes(json_bytes(bundle))
    (output / "ontology.json").write_bytes(json_bytes(ontology))
    return bundle["meta"]
