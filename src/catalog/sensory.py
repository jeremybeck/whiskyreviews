"""Version tasting concepts and materialize provenance-linked observations."""
from collections import Counter
from dataclasses import dataclass
import json
import sqlite3

from bson.json_util import loads

from ..whiskey_tasting_ontology import CONCEPTS, ONTOLOGY_VERSION, SensoryPhase
from .database import transaction

_PHASES = {phase.value for phase in SensoryPhase}


@dataclass(frozen=True)
class Concept:
    concept_id: str
    label: str
    parent_id: str | None
    aliases: tuple[str, ...] = ()
    definition: dict | None = None


def _ordered(concepts: list[Concept]) -> list[Concept]:
    pending = {concept.concept_id: concept for concept in concepts}
    if len(pending) != len(concepts):
        raise ValueError("Duplicate tasting concept ID")
    missing = {concept.parent_id for concept in concepts if concept.parent_id and concept.parent_id not in pending}
    if missing:
        raise ValueError(f"Missing sensory parents {sorted(missing)}")
    ordered = []
    while pending:
        roots = [name for name, concept in sorted(pending.items()) if concept.parent_id not in pending]
        if not roots:
            raise ValueError("Sensory concept hierarchy contains a cycle")
        ordered.extend(pending.pop(name) for name in roots)
    return ordered


def register_concepts(conn: sqlite3.Connection, version: str, concepts: list[Concept]) -> None:
    rows = [
        (version, concept.concept_id, concept.label, concept.parent_id,
         json.dumps(concept.aliases), json.dumps(concept.definition or {}, sort_keys=True))
        for concept in _ordered(concepts)
    ]
    existing = [tuple(row) for row in conn.execute(
        "SELECT * FROM sensory_concept WHERE ontology_version = ?", (version,)
    )]
    if existing and sorted(existing) != sorted(rows):
        raise ValueError("Existing ontology version has a different definition")
    if not existing:
        conn.executemany("INSERT INTO sensory_concept VALUES (?, ?, ?, ?, ?, ?)", rows)


def register_mapping(conn: sqlite3.Connection, source_version: str, source_id: str,
                     target_version: str, target_id: str) -> None:
    if source_version == target_version:
        raise ValueError("Sensory migrations require distinct versions")
    match = conn.execute("""
        SELECT target_concept_id FROM sensory_mapping
        WHERE source_version = ? AND source_concept_id = ? AND target_version = ?
    """, (source_version, source_id, target_version)).fetchone()
    if match and match[0] != target_id:
        raise ValueError("Conflicting sensory migration")
    if match is None:
        conn.execute("INSERT INTO sensory_mapping VALUES (?, ?, ?, ?)",
                     (source_version, source_id, target_version, target_id))


def _observation(row, index, claim, concept_map, known_concepts, target_version, phases, spans):
    phase = claim.get("phase")
    original_id = claim.get("concept_id")
    source_version = row["ontology_version"]
    if phase not in phases:
        raise ValueError("observation_phase_not_described")
    concept_id = original_id if source_version == target_version else concept_map.get((source_version, original_id))
    if concept_id not in known_concepts:
        raise ValueError("unmapped_sensory_concept")
    polarity = claim.get("polarity")
    if polarity not in (None, "positive", "negative", "uncertain"):
        raise ValueError("unknown_sensory_polarity")
    start, end = claim.get("phrase_start"), claim.get("phrase_end")
    if (start is not None or end is not None) and (
        type(start) is not int or type(end) is not int
        or not any(span["start"] <= start < end <= span["end"] for span in spans)
    ):
        raise ValueError("unverified_phrase_span")
    return (row["review_id"], index, phase, source_version, original_id, target_version,
            concept_id, polarity, claim.get("intensity"), start, end)


def materialize_sensory(conn: sqlite3.Connection, run_id: str, *, target_version: str = ONTOLOGY_VERSION) -> dict:
    counts = Counter()
    with transaction(conn):
        if not conn.execute("SELECT 1 FROM extraction_run WHERE run_id = ?", (run_id,)).fetchone():
            raise ValueError(f"Unknown staged run {run_id!r}")
        if target_version == ONTOLOGY_VERSION:
            register_concepts(conn, ONTOLOGY_VERSION, [
                Concept(c.concept_id.value, c.label, c.parent_id.value if c.parent_id else None,
                        c.aliases, c.model_dump(mode="json")) for c in CONCEPTS.values()
            ])
        known_concepts = {row[0] for row in conn.execute(
            "SELECT concept_id FROM sensory_concept WHERE ontology_version = ?", (target_version,)
        )}
        if not known_concepts:
            raise ValueError(f"Unknown sensory ontology {target_version!r}")
        migrations = {(r[0], r[1]): r[2] for r in conn.execute("""
            SELECT source_version, source_concept_id, target_concept_id
            FROM sensory_mapping WHERE target_version = ?
        """, (target_version,))}
        for table in ("sensory_rejection", "sensory_record"):
            conn.execute(f"DELETE FROM {table} WHERE review_id IN (SELECT review_id FROM tasting_review WHERE run_id = ?)",
                         (run_id,))
        evidence = conn.execute("""
            SELECT r.review_id, s.evidence_id, s.ontology_version, s.raw_evidence, u.sections
            FROM active_tasting r JOIN extraction_unit u ON u.unit_id = r.selected_unit_id
            LEFT JOIN staged_evidence s ON s.unit_id = u.unit_id
            WHERE r.run_id = ? ORDER BY r.review_id, s.evidence_id
        """, (run_id,))
        from itertools import groupby
        for review_id, group in groupby(evidence, key=lambda row: row["review_id"]):
            records = list(group)
            row = records[0]
            if len(records) != 1 or row["evidence_id"] is None:
                reason = "multiple_evidence_records" if len(records) != 1 else "missing_evidence"
                conn.execute("INSERT INTO sensory_rejection VALUES (?, NULL, -1, ?)", (review_id, reason))
                counts[reason] += 1
                continue
            raw = loads(row["raw_evidence"])
            phases = set(raw.get("phases_described", []))
            if not phases <= _PHASES:
                conn.execute("INSERT INTO sensory_rejection VALUES (?, ?, -1, 'unknown_sensory_phase')",
                             (review_id, row["evidence_id"]))
                counts["unknown_sensory_phase"] += 1
                continue
            conn.execute("INSERT INTO sensory_record VALUES (?, ?, ?, ?)",
                         (review_id, row["evidence_id"], target_version, json.dumps(raw.get("core_axes", {}), sort_keys=True)))
            conn.executemany("INSERT INTO sensory_phase VALUES (?, ?)", [(review_id, phase) for phase in sorted(phases)])
            spans = loads(row["sections"])
            counts["records"] += 1
            for index, claim in enumerate(raw.get("observations", [])):
                try:
                    values = _observation(row, index, claim, migrations, known_concepts, target_version, phases, spans)
                except ValueError as exc:
                    conn.execute("INSERT INTO sensory_rejection VALUES (?, ?, ?, ?)",
                                 (review_id, row["evidence_id"], index, str(exc)))
                    counts[str(exc)] += 1
                    continue
                conn.execute("INSERT INTO sensory_observation VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", values)
                counts["observations"] += 1
        conn.execute("""
            INSERT OR IGNORE INTO dirty_expression
            SELECT DISTINCT a.expression_id FROM review_assignment a
            JOIN active_tasting r USING (review_id) WHERE r.run_id = ?
        """, (run_id,))
    return dict(counts)
