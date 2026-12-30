"""Propose batch links only when the captured review explicitly names them."""
from collections import defaultdict
import re
import sqlite3

from bson.json_util import loads

from ..durable_identity import digest
from ..identity_rules import normalize_producer
from .legacy_curation import _CASK_IDENTIFIER, _source_witness
from .matching import expression_key
from .reviews import _annotated_key, _annotated_strength, _numbered_key, heading_witness

_BATCH_CODE = r"[a-z]?[0-9][0-9a-z]{0,7}"
_BATCH_LABEL = re.compile(rf"^(?P<product>.+) batch (?:no |number )?(?P<batch>{_BATCH_CODE})$")
_BATCH_CLAIM = re.compile(rf"^(?:batch )?(?:no |number )?(?P<batch>{_BATCH_CODE})$")
_BATCH_DECLARATION = re.compile(
    rf"^(?:bottled\s+[0-9]{{1,2}}/[0-9]{{2,4}}\s+)?batch\s*(?:no\.?\s*|number\s*)?#?\s*:?\s*"
    rf"(?P<batch>{_BATCH_CODE})(?=\s*(?:$|[,;]|abv\b))", re.IGNORECASE
)


def _section_batches(text, spans):
    batches = set()
    for span in spans:
        for line in text[span["start"]:span["end"]].splitlines():
            declaration = _BATCH_DECLARATION.match(re.sub(r"[*_]+", "", line).lstrip(" >-\t"))
            if declaration:
                batches.add(declaration["batch"].lower())
    return batches


def propose_batch_releases(conn: sqlite3.Connection, run_id: str) -> dict:
    """Return source-linked draft actions for exact batches of approved expressions."""
    if not conn.execute("SELECT 1 FROM extraction_run WHERE run_id = ?", (run_id,)).fetchone():
        raise ValueError(f"Unknown staged run {run_id!r}")
    products = defaultdict(set)
    ages = {row["expression_id"]: row["age_years"] for row in conn.execute("SELECT expression_id, age_years FROM expression")}
    for row in conn.execute("""
        SELECT e.expression_id, e.display_name AS label FROM expression e
        WHERE NOT EXISTS (SELECT 1 FROM expression_redirect r WHERE r.source_id = e.expression_id)
        UNION SELECT expression_id, alias FROM expression_alias
    """):
        products[expression_key(row["label"])].add(row["expression_id"])
    distillers = defaultdict(set)
    for row in conn.execute("""
        SELECT ep.expression_id, p.display_name, a.alias FROM expression_producer ep
        JOIN producer p USING (producer_id) LEFT JOIN producer_alias a USING (producer_id)
        WHERE ep.role = 'distiller'
    """):
        distillers[row["expression_id"]].update(
            normalize_producer(value) for value in (row["display_name"], row["alias"]) if value
        )
    groups = defaultdict(list)
    content_labels = {}
    for row in conn.execute("""
        SELECT r.review_id, u.unit_id, u.product_label, u.raw_claims, u.sections,
               p.permalink, c.content_id, c.text, c.revision_hash, a.expression_id
        FROM active_tasting r JOIN extraction_unit u ON r.selected_unit_id = u.unit_id
        JOIN source_content c USING (content_id) JOIN source_post p USING (post_id)
        LEFT JOIN review_assignment a USING (review_id)
        WHERE r.run_id = ? AND a.release_id IS NULL
          AND json_type(u.raw_claims, '$.identities[0].facts.batch') = 'text'
        ORDER BY r.review_id
    """, (run_id,)):
        key = _annotated_key(row["product_label"])
        labeled = _BATCH_LABEL.fullmatch(key)
        options = products[labeled["product"] if labeled else key]
        if len(options) != 1:
            continue
        expression_id = next(iter(options))
        if row["expression_id"] not in (None, expression_id):
            continue
        facts = loads(row["raw_claims"])["identities"][0]["facts"]
        batch = _BATCH_CLAIM.fullmatch(expression_key(facts.get("batch") or ""))
        if batch is None or (labeled is not None and batch["batch"] != labeled["batch"]):
            continue
        producer = normalize_producer(facts.get("distillery"))
        claim = expression_key(facts.get("expression") or "")
        if (producer not in distillers[expression_id] or facts.get("bottler") or facts.get("multiple_products")
                or (ages[expression_id] is not None and facts.get("age") != ages[expression_id])
                or (claim and not re.search(r"(?<!\w)" + re.escape(claim) + r"(?!\w)", key))):
            continue
        spans = loads(row["sections"])
        declared = _section_batches(row["text"], spans)
        cask = str(facts.get("cask") or "").strip()
        if (facts.get("vintage_year") or cask[:1].isdigit() or _CASK_IDENTIFIER.search(cask)
                or re.search(r"\b(?:cask|barrel)\s+[0-9]", cask, re.IGNORECASE)
                or declared - {batch["batch"]}):
            continue
        content_id = row["content_id"]
        if content_id not in content_labels:
            labels = {key for product in conn.execute("""
                SELECT DISTINCT u.product_label FROM extraction_unit u
                JOIN extraction e USING (extraction_id) WHERE e.content_id = ?
            """, (content_id,)) for key in (_numbered_key(product["product_label"]),
                                           _annotated_key(product["product_label"]))}
            content_labels[content_id] = labels
        labels = content_labels[content_id]
        method = "verified_product_heading"
        if not labeled and declared != {batch["batch"]}:
            continue
        offset = _source_witness(row["text"], spans, key, labels)
        if offset is None:
            witness = heading_witness(row["text"], spans, key, labels)
            if witness is None:
                continue
            offset, method = witness
        heading_strength = _annotated_strength(row["text"][offset:].splitlines()[0])
        claimed_strength = facts.get("abv")
        if heading_strength is not None and claimed_strength is not None and float(heading_strength) != claimed_strength:
            continue
        groups[expression_id, batch["batch"]].append({
            "review_id": row["review_id"], "unit_id": row["unit_id"], "source_url": row["permalink"],
            "source_revision": row["revision_hash"], "heading_offset": offset, "heading_method": method,
            "claimed_abv": claimed_strength,
        })
    linked_strengths = defaultdict(set)
    for row in conn.execute("""
        SELECT a.release_id, u.raw_claims FROM review_assignment a
        JOIN active_tasting r USING (review_id) JOIN extraction_unit u ON u.unit_id = r.selected_unit_id
        WHERE r.run_id = ? AND a.release_id IS NOT NULL
    """, (run_id,)):
        claims, = loads(row["raw_claims"])["identities"]
        strength = claims["facts"].get("abv")
        if strength is not None:
            linked_strengths[row["release_id"]].add(strength)
    verified, conflicts = [], []
    for (expression_id, batch), reviews in sorted(groups.items()):
        existing = list(conn.execute("""
            SELECT release_id, abv FROM whiskey_release
            WHERE expression_id = ? AND lower(batch) = ?
        """, (expression_id, batch)))
        abvs = {review["claimed_abv"] for review in reviews if review["claimed_abv"] is not None}
        abvs.update(row["abv"] for row in existing if row["abv"] is not None)
        for row in existing:
            abvs.update(linked_strengths[row["release_id"]])
        if len(abvs) > 1 or len(existing) > 1:
            conflicts.append({"expression_id": expression_id, "batch": batch, "reviews": reviews,
                              "reason": "conflicting_batch_evidence"})
            continue
        release_id = existing[0]["release_id"] if existing else "batch-" + digest([expression_id, batch])[:24]
        actions = [] if existing else [{"kind": "add_release", "release_id": release_id,
                                       "expression_id": expression_id, "display_name": f"Batch {batch}", "batch": batch}]
        actions.extend({"kind": "assign", "review_id": review["review_id"], "expression_id": expression_id,
                        "release_id": release_id,
                        "evidence": f"Captured product heading and explicit batch {batch} in unit {review['unit_id']}."}
                       for review in reviews)
        verified.append({"expression_id": expression_id, "batch": batch, "reviews": reviews, "actions": actions})
    return {"run_id": run_id, "proposals": verified, "pending": conflicts}
