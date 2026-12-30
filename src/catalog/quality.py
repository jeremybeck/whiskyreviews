"""Structural validation and deterministic review-identity audit samples."""
from collections import Counter
from hashlib import sha256
import json
from math import sqrt
import sqlite3

from .lookup import pending_counts
from .profiles import _collect
from ..durable_identity import digest


def logical_hash(conn: sqlite3.Connection) -> str:
    """Hash the logical catalog independently of SQLite page layout."""
    hasher = sha256()
    for name, sql in conn.execute("""
        SELECT name, sql FROM sqlite_schema WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name
    """):
        identifier = '"' + name.replace('"', '""') + '"'
        columns = list(conn.execute(f"PRAGMA table_info({identifier})"))
        position = ", ".join(str(i + 1) for i in range(len(columns)))
        hasher.update(json.dumps([name, sql], separators=(",", ":")).encode() + b"\n")
        for row in conn.execute(f"SELECT * FROM {identifier} ORDER BY {position}"):
            hasher.update(json.dumps(tuple(row), ensure_ascii=False, separators=(",", ":")).encode() + b"\n")
    return hasher.hexdigest()


def _find_problems(conn, run_id):
    problems = Counter()
    for row in conn.execute("PRAGMA integrity_check"):
        if row[0] != "ok":
            problems["sqlite_integrity"] += 1
    problems["foreign_key_errors"] = sum(1 for _ in conn.execute("PRAGMA foreign_key_check"))
    queries = {
        "missing_unit_disposition": """
            SELECT count(DISTINCT u.unit_id) FROM run_item i
            JOIN extraction_unit u USING (extraction_id)
            LEFT JOIN unit_disposition d ON d.run_id = i.run_id AND d.unit_id = u.unit_id
            WHERE i.run_id = ? AND d.unit_id IS NULL
        """,
        "missing_selected_unit_link": """
            SELECT count(*) FROM tasting_review r LEFT JOIN unit_disposition d
              ON d.review_id = r.review_id AND d.unit_id = r.selected_unit_id AND d.disposition = 'linked'
            WHERE r.run_id = ? AND d.unit_id IS NULL
        """,
        "unit_source_mismatch": """
            SELECT count(*) FROM unit_disposition d
            JOIN extraction_unit u ON u.unit_id = d.unit_id
            JOIN extraction e ON e.extraction_id = u.extraction_id
            JOIN tasting_review r ON r.run_id = d.run_id AND r.review_id = d.review_id
            WHERE d.run_id = ? AND d.disposition = 'linked'
              AND (e.content_id <> r.content_id OR lower(trim(e.reviewer)) <> r.reviewer
                   OR e.reviewer IS NULL)
        """,
        "rating_source_mismatch": """
            SELECT count(*) FROM rating_claim q JOIN tasting_review r USING (review_id)
            JOIN archive_record a USING (archive_id)
            WHERE q.run_id = ? AND q.status = 'accepted'
              AND (a.content_id IS NOT r.content_id OR a.original_link IS NULL OR a.original_link = ''
                   OR lower(trim(a.reviewer)) IS NOT lower(trim(r.reviewer)))
        """,
        "sensory_source_mismatch": """
            SELECT count(*) FROM sensory_record s JOIN tasting_review r USING (review_id)
            JOIN staged_evidence e USING (evidence_id)
            WHERE r.run_id = ? AND e.unit_id <> r.selected_unit_id
        """,
        "retired_assignments": """
            SELECT count(*) FROM review_assignment a JOIN tasting_review r USING (review_id)
            JOIN expression_redirect e ON e.source_id = a.expression_id WHERE r.run_id = ?
        """,
        "invalid_tasting_redirect": """
            SELECT count(*) FROM review_redirect d
            JOIN tasting_review s ON s.review_id = d.source_id
            JOIN tasting_review t ON t.review_id = d.target_id
            WHERE s.run_id = ? AND (s.run_id <> t.run_id OR s.content_id <> t.content_id
                OR s.reviewer <> t.reviewer
                OR EXISTS (SELECT 1 FROM review_redirect WHERE source_id = d.target_id)
                OR EXISTS (SELECT 1 FROM review_assignment WHERE review_id = d.source_id)
                OR EXISTS (SELECT 1 FROM rating_claim WHERE review_id = d.source_id)
                OR EXISTS (SELECT 1 FROM sensory_record WHERE review_id = d.source_id))
        """,
        "duplicate_physical_tasting": """
            SELECT count(*) FROM (
                SELECT r.content_id, r.reviewer, u.sections
                FROM active_tasting r JOIN extraction_unit u ON u.unit_id = r.selected_unit_id
                WHERE r.run_id = ? GROUP BY r.content_id, r.reviewer, u.sections HAVING count(*) > 1
            )
        """,
    }
    for name, query in queries.items():
        problems[name] = conn.execute(query, (run_id,)).fetchone()[0]
    expected = {key: profile.export() for key, profile in _collect(conn, run_id).items()}
    actual = {r[0]: json.loads(r[1]) for r in conn.execute(
        "SELECT expression_id, profile_json FROM expression_profile WHERE run_id = ?", (run_id,)
    )}
    problems["profile_mismatch"] = sum(expected.get(key) != actual.get(key) for key in expected.keys() | actual.keys())
    return {name: count for name, count in problems.items() if count}


def _sample(conn, run_id, seed, limit):
    rows = [dict(row) for row in conn.execute("""
        SELECT r.review_id, a.expression_id, e.display_name, p.permalink, u.product_label, u.sections,
               r.content_id, a.evidence
        FROM review_assignment a JOIN active_tasting r USING (review_id)
        JOIN expression e USING (expression_id)
        JOIN source_content c ON c.content_id = r.content_id JOIN source_post p USING (post_id)
        JOIN extraction_unit u ON u.unit_id = r.selected_unit_id
        WHERE r.run_id = ?
    """, (run_id,))]
    return sorted(rows, key=lambda row: digest([seed, row["review_id"]]))[:limit]


def _precision(sample, labels):
    independent = False
    reviewer = None
    sample_hash = digest(sample)
    if "labels" in labels:
        independent = labels.get("independent", False)
        reviewer = labels.get("reviewer")
        if type(independent) is not bool or (independent and (not isinstance(reviewer, str) or not reviewer.strip())):
            raise ValueError("An independent precision audit requires a named reviewer")
        if independent and labels.get("sample_hash") != sample_hash:
            raise ValueError("Independent precision audit sample hash does not match current evidence")
        labels = labels["labels"]
        if not isinstance(labels, dict):
            raise ValueError("Precision audit labels must be a mapping")
    ids = {row["review_id"] for row in sample}
    if not set(labels) <= ids or any(type(value) is not bool for value in labels.values()):
        raise ValueError("Precision labels must be booleans keyed by review IDs from the seeded sample")
    count = len(labels)
    correct = sum(labels.values())
    interval = None
    point = correct / count if count else None
    if count:
        z = 1.96
        divisor = 1 + z * z / count
        midpoint = (point + z * z / (2 * count)) / divisor
        margin = z * sqrt(point * (1 - point) / count + z * z / (4 * count * count)) / divisor
        interval = [max(0, midpoint - margin), min(1, midpoint + margin)]
    return {"sample_size": len(sample), "labeled": count, "correct": correct, "errors": count - correct,
            "independent": independent, "reviewer": reviewer,
            "sample_hash": sample_hash,
            "point_estimate": point, "wilson_95": interval, "target": .98,
            "target_met": (point >= .98) if independent and count and count == len(sample) else None}


def validate_catalog(conn: sqlite3.Connection, run_id: str, *, seed: str = "whiskey-catalog-v1",
                     labels: dict[str, bool] | None = None, include_logical_hash: bool = True) -> dict:
    if not conn.execute("SELECT 1 FROM extraction_run WHERE run_id = ?", (run_id,)).fetchone():
        raise ValueError(f"Unknown staged run {run_id!r}")
    reviews = conn.execute("SELECT count(*) FROM active_tasting WHERE run_id = ?", (run_id,)).fetchone()[0]
    assigned = conn.execute("""
        SELECT count(*) FROM review_assignment a JOIN active_tasting r USING (review_id) WHERE r.run_id = ?
    """, (run_id,)).fetchone()[0]
    unresolved_clear_units = conn.execute("""
        SELECT count(*) FROM unit_disposition d JOIN extraction_unit u USING (unit_id)
        WHERE run_id = ? AND d.disposition <> 'linked' AND u.attribution = 'clear'
    """, (run_id,)).fetchone()[0]
    sample = _sample(conn, run_id, seed, 200)
    problems = _find_problems(conn, run_id)
    return {
        "run_id": run_id, "structural_checks_passed": not problems, "problems": problems,
        "logical_hash": logical_hash(conn) if include_logical_hash else None,
        "coverage": {
            "assigned_reviews": assigned, "resolved_tastings": reviews,
            "unresolved_clear_units": unresolved_clear_units,
            "upper_bound": assigned / reviews if reviews else None,
            "lower_bound": assigned / (reviews + unresolved_clear_units) if reviews + unresolved_clear_units else None,
            "target": .9, "target_met": bool(reviews and assigned / (reviews + unresolved_clear_units) >= .9),
        },
        "precision": _precision(sample, labels or {}), "precision_sample_seed": seed,
        "precision_sample": sample, "pending": pending_counts(conn, run_id),
    }
