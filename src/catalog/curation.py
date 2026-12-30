"""Prepare reviewable assignment batches from an explicitly named product list."""
from collections import defaultdict
from dataclasses import dataclass
import re
import sqlite3

from bson.json_util import loads

from ..identity_rules import normalize_producer
from .matching import expression_key


@dataclass(frozen=True)
class CoreExpression:
    id: str
    producer: str | None
    name: str
    expression: str
    age: int | None = None
    aliases: tuple[str, ...] = ()
    producer_aliases: tuple[str, ...] = ()
    claim_variants: tuple[str, ...] = ()


def _mentions(value: str, key: str) -> bool:
    text = expression_key(value)
    return bool(re.search(r"(?<!\w)" + re.escape(key) + r"(?!\w)", text))


def propose_core_actions(conn: sqlite3.Connection, run_id: str, products: list[CoreExpression]) -> dict:
    """Require exact identity claims and a source mention before proposing assignments."""
    index = {}
    identifiers = set()
    for product in products:
        keys = {expression_key(label) for label in (product.name, *product.aliases)}
        if product.id in identifiers or not all(keys) or any(key in index for key in keys):
            raise ValueError("Core expressions contain duplicate identities or labels")
        index.update({key: product for key in keys})
        identifiers.add(product.id)
    producers = {normalize_producer(row["display_name"]): row["producer_id"] for row in conn.execute(
        "SELECT producer_id, display_name FROM producer"
    )}
    present = {row["expression_id"]: row for row in conn.execute("""
        SELECT e.expression_id, e.display_name, e.age_years, p.display_name AS producer_name
        FROM expression e LEFT JOIN expression_producer ep
          ON ep.expression_id = e.expression_id AND ep.role = 'distiller'
        LEFT JOIN producer p USING (producer_id)
    """)}
    created = []
    for product in sorted(products, key=lambda entry: entry.id):
        key = expression_key(product.name)
        producer_key = normalize_producer(product.producer)
        if producer_key and producer_key not in producers:
            producers[producer_key] = "producer-" + producer_key.replace(" ", "-")
            created.append({"kind": "add_producer", "producer_id": producers[producer_key], "display_name": product.producer})
        previous = present.get(product.id)
        if previous and (expression_key(previous["display_name"]) != key or previous["age_years"] != product.age
                         or normalize_producer(previous["producer_name"]) != producer_key):
            raise ValueError(f"Core expression {product.id!r} conflicts with an existing identity")
        if previous is None:
            created.append({"kind": "add_expression", "expression_id": product.id, "display_name": product.name,
                            "age_status": "stated" if product.age is not None else "unknown", "age_years": product.age})
            if producer_key:
                created.append({"kind": "add_producer_role", "expression_id": product.id,
                                "producer_id": producers[producer_key], "role": "distiller"})
            for alias in product.aliases:
                created.append({"kind": "add_alias", "expression_id": product.id, "alias": alias,
                                "producer_id": producers.get(producer_key)})
    approvals = []
    for row in conn.execute("""
        SELECT r.review_id, u.unit_id, u.product_label, u.raw_claims, u.sections, c.title, c.text, c.locator
        FROM active_tasting r JOIN source_content c USING (content_id)
        JOIN extraction_unit u ON u.unit_id = r.selected_unit_id
        LEFT JOIN review_assignment a USING (review_id)
        WHERE r.run_id = ? AND a.review_id IS NULL ORDER BY r.review_id
    """, (run_id,)):
        key = expression_key(row["product_label"])
        product = index.get(key)
        if product is None:
            continue
        raw = loads(row["raw_claims"])["identities"][0]["facts"]
        producer_names = {normalize_producer(name) for name in (product.producer, *product.producer_aliases) if name}
        distillery = normalize_producer(raw.get("distillery"))
        bottler = normalize_producer(raw.get("bottler"), "bottler")
        claim = expression_key(raw.get("expression") or "")
        claim_variants = {expression_key(label) for label in (product.expression, *product.claim_variants)}
        if not product.producer and not all((key, claim, len(key.split()) >= 2)):
            continue
        if (raw.get("multiple_products")
                or (producer_names and (distillery not in producer_names or (bottler and bottler not in producer_names)))
                or (not producer_names and (distillery or bottler))
                or claim not in {*claim_variants, key}
                or (product.age is not None and raw.get("age") != product.age)):
            continue
        sections = [row["text"][span["start"]:span["end"]] for span in loads(row["sections"])]
        evidence = "review span" if any(_mentions(section, key) for section in sections) else None
        # A parent title alone cannot identify the bottle in an anonymous reply.
        if evidence is None and product.producer and row["locator"] == "body" and _mentions(row["title"] or "", key):
            count = conn.execute("""
                SELECT count(*) FROM extraction_unit linked
                WHERE linked.extraction_id = (SELECT extraction_id FROM extraction_unit WHERE unit_id = ?)
            """, (row["unit_id"],)).fetchone()[0]
            if count == 1:
                evidence = "single-tasting post title"
        if evidence:
            approvals.append({
                "kind": "assign", "review_id": row["review_id"], "expression_id": product.id,
                "release_id": None, "evidence": f"Exact product name in {evidence}. Matching extracted product claims in unit {row['unit_id']}.",
            })
    return {"catalog_actions": created, "assignment_actions": approvals}


def preview_legacy_crosswalk(conn: sqlite3.Connection, run_id: str) -> dict:
    """Propose expression-level links from repeated, consistent legacy IDs."""
    evidence = defaultdict(lambda: defaultdict(set))
    for row in conn.execute("""
        SELECT r.review_id, a.expression_id, u.raw_claims
        FROM active_tasting r JOIN review_assignment a USING (review_id)
        JOIN extraction_unit u ON u.unit_id = r.selected_unit_id
        WHERE r.run_id = ?
    """, (run_id,)):
        facts = loads(row["raw_claims"])["identities"][0]
        if facts.get("status") == "resolved" and facts.get("whiskey_id"):
            evidence[str(facts["whiskey_id"])][row["expression_id"]].add(row["review_id"])
    existing = {row["whiskey_id"]: row["expression_id"] for row in conn.execute(
        "SELECT whiskey_id, expression_id FROM legacy_whiskey_crosswalk"
    )}
    proposals = []
    pending = []
    for whiskey_id, assignments in sorted(evidence.items()):
        reviewed = {expression_id: sorted(review_ids) for expression_id, review_ids in sorted(assignments.items())}
        reason = None
        if len(reviewed) != 1:
            reason = "conflicting_expression_assignments"
        else:
            expression_id, review_ids = next(iter(reviewed.items()))
            if whiskey_id in existing:
                if existing[whiskey_id] == expression_id:
                    continue
                reason = "existing_crosswalk_conflict"
            elif len(review_ids) < 2:
                reason = "single_review_support"
            else:
                proposals.append({
                    "action": {"kind": "link_legacy", "whiskey_id": whiskey_id,
                               "expression_id": expression_id, "release_id": None},
                    "review_ids": review_ids,
                })
        if reason:
            pending.append({"whiskey_id": whiskey_id, "review_ids_by_expression": reviewed, "reason": reason})
    return {"run_id": run_id, "proposals": proposals, "pending": pending}


def verify_legacy_crosswalk(conn: sqlite3.Connection, run_id: str, legacy_records) -> dict:
    """Check repeated review evidence against the preserved legacy catalog."""
    from ..durable_identity import digest

    candidates = preview_legacy_crosswalk(conn, run_id)
    wanted = {proposal["action"]["whiskey_id"] for proposal in candidates["proposals"]}
    legacy = defaultdict(list)
    for row in legacy_records:
        whiskey_id = str(row.get("whiskey_id"))
        if whiskey_id in wanted:
            legacy[whiskey_id].append(row["facts"])
    verified = []
    pending = list(candidates["pending"])
    for proposal in candidates["proposals"]:
        action = proposal["action"]
        rows = legacy[action["whiskey_id"]]
        expression_id = action["expression_id"]
        expression = conn.execute("SELECT display_name, age_years FROM expression WHERE expression_id = ?",
                                  (expression_id,)).fetchone()
        keys = {expression_key(expression["display_name"])}
        keys.update(expression_key(row["alias"]) for row in conn.execute(
            "SELECT alias FROM expression_alias WHERE expression_id = ?", (expression_id,)
        ))
        producers = {normalize_producer(row["display_name"]) for row in conn.execute("""
            SELECT p.display_name FROM expression_producer ep JOIN producer p USING (producer_id)
            WHERE ep.expression_id = ? AND ep.role = 'distiller'
        """, (expression_id,))}
        reason = None
        if len(rows) != 1:
            reason = "missing_or_duplicate_legacy_catalog_record"
        else:
            facts = rows[0]
            name = facts.get("whiskey_name") or ""
            identity = facts.get("expression") or ""
            distillery = facts.get("distillery") or ""
            names = {expression_key(value) for value in (name, f"{name} {identity}", f"{distillery} {identity}")}
            mismatch = (
                not keys.intersection(names) or facts.get("multiple_products")
                or (producers and normalize_producer(distillery) not in producers)
                or (expression["age_years"] is not None and facts.get("age") != expression["age_years"])
                or (facts.get("bottler") and normalize_producer(facts["bottler"], "bottler") not in producers)
            )
            if mismatch:
                reason = "legacy_catalog_facts_conflict"
        if reason:
            pending.append({**proposal, "reason": reason})
        else:
            verified.append({**proposal, "legacy_facts_hash": digest(facts)})
    return {"run_id": run_id, "verified": verified, "pending": pending}


def propose_heading_assignments(conn: sqlite3.Connection, run_id: str) -> dict:
    """Find existing expressions explicitly named in a captured tasting heading."""
    from .matching import preview_catalog
    from .reviews import _numbered_headings, _numbered_key

    preview = preview_catalog(conn, run_id)
    candidates = [
        (group["supported_candidate_ids"][0], group["expression_key"], review)
        for group in preview["groups"] if group["action"] == "propose_expression_assignment"
        for review in group["reviews"]
    ]
    producers_by_expression = defaultdict(set)
    for row in conn.execute("""
        SELECT ep.expression_id, p.display_name, a.alias
        FROM expression_producer ep JOIN producer p USING(producer_id)
        LEFT JOIN producer_alias a USING(producer_id)
    """):
        producers_by_expression[row["expression_id"]].update(
            normalize_producer(item, "bottler") for item in (row["display_name"], row["alias"]) if item
        )
    approved = []
    unresolved = []
    known_by_content = {}
    for expression_id, key, review in candidates:
        unit = conn.execute("""
            SELECT u.sections, c.text, c.revision_hash, c.content_id FROM extraction_unit u
            JOIN extraction e USING (extraction_id)
            JOIN source_content c USING (content_id) WHERE u.unit_id = ?
        """, (review["unit_id"],)).fetchone()
        if unit is None:
            raise ValueError(f"Missing source unit {review['unit_id']!r}")
        facts = review["facts"]
        bottler = normalize_producer(facts["bottler"], "bottler")
        claim = expression_key(facts["expression"] or "")
        reason = None
        if bottler and bottler not in producers_by_expression[expression_id]:
            reason = "conflicting_bottler"
        elif claim and not re.search(r"(?<!\w)" + re.escape(claim) + r"(?!\w)", key):
            reason = "expression_claim_differs"
        else:
            spans = loads(unit["sections"])
            headings = _numbered_headings(unit["text"])
            in_span = [(offset, label) for offset, label in headings
                       if any(span["start"] <= offset < span["end"] for span in spans)]
            witnesses = [offset for offset, label in in_span if label == key]
            content_id = unit["content_id"]
            if content_id not in known_by_content:
                known_by_content[content_id] = {
                    _numbered_key(row["product_label"]) for row in conn.execute("""
                    SELECT DISTINCT u.product_label FROM extraction_unit u JOIN extraction e USING (extraction_id)
                    WHERE e.content_id = ?
                    """, (content_id,))
                }
            competitors = {label for _, label in in_span if label != key and label in known_by_content[content_id]}
            if len(witnesses) != 1 or sum(label == key for _, label in headings) != 1:
                reason = "no_unique_product_heading"
            elif competitors:
                reason = "competing_product_heading"
        record = {
            "review_id": review["review_id"], "expression_id": expression_id, "unit_id": review["unit_id"],
            "source_url": review["source_url"], "source_revision": unit["revision_hash"],
            "input_hash": review["input_hash"],
        }
        if reason:
            unresolved.append({**record, "reason": reason})
        else:
            approved.append({
                **record, "heading_offset": witnesses[0],
                "action": {"kind": "assign", "review_id": review["review_id"], "expression_id": expression_id,
                           "release_id": None,
                           "evidence": f"Unique exact product heading at offset {witnesses[0]} in captured unit {review['unit_id']}."},
            })
    return {"run_id": run_id, "catalog_hash": preview["catalog_hash"],
            "proposals": approved, "pending": unresolved}


def discover_heading_expressions(conn: sqlite3.Connection, run_id: str, *, limit: int = 100) -> dict:
    """Rank potential new definitions by distinct source posts and reviewers."""
    from .reviews import _numbered_headings, _numbered_key

    if limit < 1:
        raise ValueError("Limit must be positive")
    if conn.execute("SELECT 1 FROM extraction_run WHERE run_id = ?", (run_id,)).fetchone() is None:
        raise ValueError(f"Unknown staged run {run_id!r}")
    curated = {expression_key(row[0]) for row in conn.execute("""
        SELECT display_name FROM expression UNION SELECT alias FROM expression_alias
    """)}
    evidence = defaultdict(list)
    producer_claims = defaultdict(set)
    for row in conn.execute("""
        SELECT r.review_id, r.reviewer, c.post_id, p.permalink, c.text, c.revision_hash,
               u.unit_id, u.product_label, u.sections, u.raw_claims
        FROM active_tasting r JOIN source_content c USING (content_id) JOIN source_post p USING (post_id)
        JOIN extraction_unit u ON u.unit_id = r.selected_unit_id
        LEFT JOIN review_assignment a USING (review_id)
        WHERE r.run_id = ? AND a.review_id IS NULL ORDER BY r.review_id
    """, (run_id,)):
        key = _numbered_key(row["product_label"])
        if not key or key in curated:
            continue
        facts = loads(row["raw_claims"])["identities"][0]["facts"]
        distillery = facts.get("distillery")
        expression = facts.get("expression")
        if not distillery or not expression or facts.get("bottler") or facts.get("multiple_products"):
            continue
        compound = expression_key(f"{distillery} {expression}")
        if compound != key:
            continue
        age = facts.get("age")
        claim = (key, normalize_producer(distillery), age)
        producer_claims[key].add(claim)
        headings = _numbered_headings(row["text"])
        matches = [offset for offset, label in headings if label == key]
        if len(matches) != 1:
            continue
        spans = loads(row["sections"])
        offset = matches[0]
        if not any(span["start"] <= offset < span["end"] for span in spans):
            continue
        evidence[claim].append({
            "review_id": row["review_id"], "reviewer": row["reviewer"], "source_post_id": row["post_id"],
            "source_url": row["permalink"], "source_revision": row["revision_hash"], "unit_id": row["unit_id"],
            "product_label": row["product_label"], "distiller_claim": distillery, "expression_claim": expression,
            "heading": row["text"][offset:offset + 180].splitlines()[0],
        })
    groups = []
    for claim, rows in evidence.items():
        key, producer, age = claim
        if len(producer_claims[key]) != 1:
            continue
        groups.append({
            "normalized_label": key, "normalized_distiller": producer, "age": age,
            "distinct_posts": len({row["source_post_id"] for row in rows}),
            "distinct_reviewers": len({row["reviewer"] for row in rows}),
            "tasting_count": len(rows), "tastings": rows,
        })
    groups.sort(key=lambda group: (-group["distinct_posts"], -group["distinct_reviewers"], group["normalized_label"]))
    return {"run_id": run_id, "group_count": len(groups),
            "tasting_count": sum(group["tasting_count"] for group in groups), "groups": groups[:limit]}
