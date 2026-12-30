"""Read-only expression resolution and review-level evidence views."""
from collections import defaultdict
import json
import sqlite3

from bson.json_util import loads

from .matching import expression_key


def resolve_expression(conn: sqlite3.Connection, name_or_id: str) -> str:
    exact = conn.execute("""
        SELECT coalesce(r.target_id, e.expression_id) FROM expression e
        LEFT JOIN expression_redirect r ON r.source_id = e.expression_id
        WHERE e.expression_id = ?
    """, (name_or_id,)).fetchone()
    if exact:
        return exact[0]
    key = expression_key(name_or_id)
    matches = {
        row[0] for row in conn.execute("""
            SELECT coalesce(r.target_id, e.expression_id), e.display_name
            FROM expression e LEFT JOIN expression_redirect r ON r.source_id = e.expression_id
            UNION
            SELECT coalesce(r.target_id, a.expression_id), a.alias FROM expression_alias a
            LEFT JOIN expression_redirect r ON r.source_id = a.expression_id
        """) if key and expression_key(row[1]) == key
    }
    if not matches:
        raise ValueError(f"No expression matched {name_or_id!r}")
    if len(matches) != 1:
        raise ValueError(f"Ambiguous expression {name_or_id!r}. Use one ID from {sorted(matches)}")
    return matches.pop()


def lookup_expression(conn: sqlite3.Connection, run_id: str, name_or_id: str) -> dict:
    if not conn.execute("SELECT 1 FROM extraction_run WHERE run_id = ?", (run_id,)).fetchone():
        raise ValueError(f"Unknown staged run {run_id!r}")
    expression_id = resolve_expression(conn, name_or_id)
    name = conn.execute("SELECT display_name FROM expression WHERE expression_id = ?", (expression_id,)).fetchone()[0]
    releases = {row["release_id"]: dict(row) for row in conn.execute("""
        SELECT release_id, display_name, batch, vintage_year, bottling_year, cask, abv
        FROM whiskey_release WHERE expression_id = ?
    """, (expression_id,))}
    reviews = {}
    for row in conn.execute("""
        SELECT r.review_id, r.reviewer, p.permalink, r.content_id, c.locator, c.revision_hash,
               a.release_id, u.sections, u.product_label, u.unit_id, e.source_record_id
        FROM active_tasting r JOIN review_assignment a USING (review_id)
        JOIN source_content c ON c.content_id = r.content_id
        JOIN source_post p ON p.post_id = c.post_id
        JOIN extraction_unit u ON u.unit_id = r.selected_unit_id
        JOIN extraction e ON e.extraction_id = u.extraction_id
        WHERE r.run_id = ? AND a.expression_id = ? ORDER BY r.review_id
    """, (run_id, expression_id)):
        review = dict(row)
        review["sections"] = loads(review["sections"])
        review.update(release=releases.get(row["release_id"]), ratings=[], observations=[], supporting_unit_ids=[])
        reviews[row["review_id"]] = review
    for row in conn.execute("""
        SELECT d.review_id, d.unit_id FROM tasting_unit_disposition d
        JOIN review_assignment a USING (review_id)
        WHERE d.run_id = ? AND a.expression_id = ? ORDER BY d.unit_id
    """, (run_id, expression_id)):
        reviews[row["review_id"]]["supporting_unit_ids"].append(row["unit_id"])
    for row in conn.execute("""
        SELECT q.review_id, q.raw_score, q.normalized_score, q.scale_min, q.scale_max, q.scale_source,
               q.match_method, a.archive_id, a.original_link, a.review_date
        FROM rating_claim q JOIN archive_record a USING (archive_id)
        JOIN review_assignment x USING (review_id)
        WHERE q.run_id = ? AND x.expression_id = ? AND q.status = 'accepted' ORDER BY q.archive_id
    """, (run_id, expression_id)):
        reviews[row["review_id"]]["ratings"].append(dict(row))
    for row in conn.execute("""
        SELECT o.*, s.evidence_id, c.label FROM sensory_observation o
        JOIN sensory_record s USING (review_id)
        JOIN active_tasting r USING (review_id)
        JOIN review_assignment a USING (review_id)
        JOIN sensory_concept c ON c.ontology_version = o.ontology_version AND c.concept_id = o.concept_id
        WHERE r.run_id = ? AND a.expression_id = ? ORDER BY o.review_id, o.observation_index
    """, (run_id, expression_id)):
        reviews[row["review_id"]]["observations"].append(dict(row))
    profile = conn.execute("""
        SELECT profile_json FROM expression_profile
        WHERE run_id = ? AND expression_id = ?
        AND NOT EXISTS (SELECT 1 FROM dirty_expression d WHERE d.expression_id = expression_profile.expression_id)
    """, (run_id, expression_id)).fetchone()
    return {"expression_id": expression_id, "display_name": name, "run_id": run_id,
            "profile": json.loads(profile[0]) if profile else None, "reviews": list(reviews.values())}


def pending_counts(conn: sqlite3.Connection, run_id: str) -> dict:
    grouped = defaultdict(dict)
    for table in ("unit_disposition", "rating_claim"):
        state = "disposition" if table == "unit_disposition" else "status"
        for row in conn.execute(
            f"SELECT reason, count(*) AS count FROM {table} WHERE run_id = ? AND {state} = 'pending' GROUP BY reason",
            (run_id,),
        ):
            grouped[table][row["reason"]] = row["count"]
    return dict(grouped)


def lookup_provisional(conn: sqlite3.Connection, run_id: str, label: str) -> dict:
    """Find source-backed tastings whose expression has not received approval."""
    if not label.strip():
        raise ValueError("An exact extracted product label is required")
    if not conn.execute("SELECT 1 FROM extraction_run WHERE run_id = ?", (run_id,)).fetchone():
        raise ValueError(f"Unknown staged run {run_id!r}")
    reviews = []
    for row in conn.execute("""
        SELECT * FROM provisional_tasting WHERE run_id = ? AND product_label = ? COLLATE NOCASE
        ORDER BY review_id
    """, (run_id, label.strip())):
        review = dict(row)
        review["sections"] = loads(review["sections"])
        identity = loads(review.pop("raw_claims"))["identities"][0]
        review["extracted_identity"] = {
            "status": identity.get("status"), "facts": identity.get("facts", {}),
            "legacy_id": str(identity["whiskey_id"]) if identity.get("whiskey_id") else None,
        }
        reviews.append(review)
    return {"run_id": run_id, "requested_label": label, "status": "provisional", "reviews": reviews}
