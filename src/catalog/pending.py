"""Prepare ranked, source-linked tasting resolution work for local review."""
from collections import Counter, defaultdict
import sqlite3

from bson.json_util import loads

from ..durable_identity import digest
from .reviews import normalize_label


def pending_tastings(conn: sqlite3.Connection, run_id: str, *, limit: int = 100) -> dict:
    if limit <= 0:
        raise ValueError("The pending queue limit must be positive")
    if not conn.execute("SELECT 1 FROM extraction_run WHERE run_id = ?", (run_id,)).fetchone():
        raise ValueError(f"Unknown staged run {run_id!r}")
    groups = defaultdict(list)
    reasons = Counter()
    sources = {}
    for row in conn.execute("""
        SELECT d.unit_id, d.reason, u.attribution, u.product_label, u.sections,
               e.content_id, e.extraction_id, e.reviewer, e.source_record_id,
               c.revision_hash, c.title, c.locator, c.text, p.permalink
        FROM unit_disposition d JOIN extraction_unit u USING (unit_id)
        JOIN extraction e USING (extraction_id)
        JOIN source_content c USING (content_id)
        JOIN source_post p USING (post_id)
        WHERE d.run_id = ? AND d.disposition = 'pending' ORDER BY d.unit_id
    """, (run_id,)):
        # Different reviewers of the same unverified text are one dispute.
        disputed_author = row["reason"] == "shared_passage_distinct_reviewers"
        key = (row["content_id"], "" if disputed_author else normalize_label(row["reviewer"] or ""))
        sections = loads(row["sections"])
        groups[key].append({
            "unit_id": row["unit_id"], "reason": row["reason"], "attribution": row["attribution"],
            "product_label": row["product_label"], "sections": sections, "reviewer": row["reviewer"],
            "extraction_id": row["extraction_id"], "source_record_id": row["source_record_id"],
        })
        sources[key] = (row["revision_hash"], row["title"], row["locator"], row["text"], row["permalink"])
        reasons[row["reason"]] += 1
    ordered = sorted(groups, key=lambda key: (-sum(row["attribution"] == "clear" for row in groups[key]),
                                              -len(groups[key]), key))
    result = []
    for key in ordered[:limit]:
        revision, title, locator, text, permalink = sources[key]
        rows = groups[key]
        for row in rows:
            row["section_previews"] = [text[span["start"]:min(span["end"], span["start"] + 220)]
                                       for span in row["sections"]]
        result.append({
            "group_id": digest([run_id, key, revision]), "content_id": key[0], "title": title,
            "source_url": permalink, "locator": locator, "revision_hash": revision,
            "pending_units": rows, "clear_unit_count": sum(row["attribution"] == "clear" for row in rows),
        })
    return {"run_id": run_id, "group_count": len(groups), "reason_counts": dict(reasons), "groups": result}
