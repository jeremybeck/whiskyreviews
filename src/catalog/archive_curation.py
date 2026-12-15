"""Review proposed expression links using preserved archival and captured text."""
from collections import Counter, defaultdict
from decimal import Decimal
import re
import sqlite3

from bson.json_util import loads

from ..identity_rules import normalize_producer
from .legacy_curation import _CASK_IDENTIFIER, _source_witness
from .matching import CatalogProduct, catalog_products
from .reviews import (_annotated_headings, _annotated_key, _annotated_strength, _numbered_headings,
                      _numbered_key, normalize_label)

_METADATA_LINE = re.compile(
    r"^(?:(?:abv|strength|proof|age|price|cost|region|country|origin|type|source|sample|colour|color)"
    r"\s*[:=–—-]\s*\S.{0,100}|\d{1,2}(?:[.,]\d+)?\s*%\s*(?:ABV)?|"
    r"nose|palate|taste|finish|appearance|[-–—=]{3,}|&nbsp;)$", re.I
)
_STRIP_MARKUP = str.maketrans("", "", "*_")


def _heading_bridge(text: str, spans: list[dict], key: str, labels: set[str]) -> tuple[int, str] | None:
    """Bind a uniquely named heading across formatting or labelled metadata."""
    headings = set()
    for offset, label in (*_numbered_headings(text), *_annotated_headings(text)):
        if label in labels or label == key:
            line_start = text.rfind("\n", 0, offset) + 1
            headings.add((line_start, label))
    matches = [offset for offset, label in headings if label == key]
    if len(matches) != 1:
        return None
    anchor, = matches
    line_end = text.find("\n", anchor)
    end = len(text) if line_end == -1 else line_end
    if any(label != key and any(span["start"] <= offset < span["end"] for span in spans)
           for offset, label in headings):
        return None
    if any(span["start"] <= anchor < end <= span["end"] for span in spans):
        return anchor, "annotated_heading"
    start = min(span["start"] for span in spans)
    if not 0 <= start - end <= 320 or any(anchor <= offset < start and label != key
                                          for offset, label in headings):
        return None
    # The bridge must not contain tasting notes whose attribution is uncertain.
    lines = [line.translate(_STRIP_MARKUP).strip(" \t>:") for line in text[end:start].splitlines()]
    if all(not line or _METADATA_LINE.fullmatch(line) for line in lines):
        return anchor, "adjacent_heading"
    return None


def _contradicts(product: CatalogProduct, facts: dict, crosswalk: str | None) -> bool:
    stated_age = facts.get("age_status")
    if product.age_status != "unknown" and stated_age not in (None, "unknown"):
        if (product.age_status, product.age_years) != (stated_age, facts.get("age")):
            return True
    if crosswalk and crosswalk != product.expression_id:
        return True
    # A scoped alias needs its producer claim. The product name and archive
    # row alone cannot select an alias whose meaning depends on the producer.
    producer = normalize_producer(facts.get("distillery"))
    distillers = {(name, producer_id) for role, name, producer_id in product.producers if role == "distiller"}
    matching = {producer_id for name, producer_id in distillers if name == producer}
    return (bool(producer and distillers and not matching)
            or (product.scope_producer_id is not None
                and product.scope_producer_id not in matching))


def preview_archive_assignments(conn: sqlite3.Connection, run_id: str) -> dict:
    """Return read-only proposals for uniquely supported product labels.

    A rating claim here locates the archive row previously matched by source,
    reviewer and exact product. Its numerical value and status are immaterial.
    An archive label can corroborate a source anchor but cannot replace it.
    """
    if not conn.execute("SELECT 1 FROM extraction_run WHERE run_id = ?", (run_id,)).fetchone():
        raise ValueError(f"Unknown staged run {run_id!r}")
    options = defaultdict(list)
    for product in catalog_products(conn):
        options[_numbered_key(product.alias)].append(product)
    crosswalk = dict(conn.execute("SELECT whiskey_id, expression_id FROM legacy_whiskey_crosswalk"))
    archived = defaultdict(list)
    for row in conn.execute("""
        SELECT q.review_id, a.archive_id, a.content_id, a.product_label, a.reviewer, a.original_link
        FROM rating_claim q JOIN archive_record a USING (archive_id)
        WHERE q.run_id = ? AND q.match_method IN ('product_label', 'numbered_product_label')
          AND a.content_id IS NOT NULL
        ORDER BY a.archive_id
    """, (run_id,)):
        archived[row["review_id"]].append(row)
    labels_by_content = defaultdict(set)
    for row in conn.execute("""
        SELECT DISTINCT e.content_id, u.product_label FROM extraction_unit u JOIN extraction e USING (extraction_id)
    """):
        labels_by_content[row["content_id"]].add(_numbered_key(row["product_label"]))
        labels_by_content[row["content_id"]].add(_annotated_key(row["product_label"]))
    distinct_tastings = Counter(
        (row["content_id"], _annotated_key(row["product_label"])) for row in conn.execute("""
            SELECT r.content_id, u.product_label FROM active_tasting r
            JOIN extraction_unit u ON u.unit_id = r.selected_unit_id WHERE r.run_id = ?
        """, (run_id,))
    )

    pending = Counter()
    assignments = defaultdict(list)
    discovery = defaultdict(list)
    for row in conn.execute("""
        SELECT r.review_id, r.reviewer, r.content_id, c.revision_hash, c.text, p.permalink,
               u.product_label, u.unit_id, u.sections, u.raw_claims
        FROM active_tasting r JOIN extraction_unit u ON u.unit_id = r.selected_unit_id
        JOIN source_content c USING (content_id) JOIN source_post p USING (post_id)
        LEFT JOIN review_assignment a USING (review_id)
        WHERE r.run_id = ? AND a.review_id IS NULL ORDER BY r.review_id
    """, (run_id,)):
        claims = archived.get(row["review_id"], ())
        key = _numbered_key(row["product_label"])
        if (len(claims) != 1 or not key
                or claims[0]["content_id"] != row["content_id"]
                or not claims[0]["reviewer"]
                or normalize_label(claims[0]["reviewer"]) != normalize_label(row["reviewer"])
                or _numbered_key(claims[0]["product_label"] or "") != key):
            pending["no_unique_matching_archive_record"] += 1
            continue
        identity = loads(row["raw_claims"])["identities"][0]
        facts = identity["facts"]
        cask = str(facts.get("cask") or "").strip()
        if (facts.get("multiple_products") or any(facts.get(field) for field in
                ("bottler", "batch", "bottling_year", "vintage_year"))
                or cask[:1].isdigit() or _CASK_IDENTIFIER.search(cask)):
            pending["release_or_multiple_product_claim"] += 1
            continue
        spans = loads(row["sections"])
        labels = labels_by_content[row["content_id"]]
        offset = _source_witness(row["text"], spans, key, labels)
        witness = (offset, "verified_product_anchor") if offset is not None else _heading_bridge(
            row["text"], spans, _annotated_key(row["product_label"]), labels)
        if witness is None:
            pending["no_verified_product_anchor"] += 1
            continue
        offset, anchor_method = witness
        archive, = claims
        heading = row["text"][offset:].splitlines()[0]
        if anchor_method != "verified_product_anchor":
            strengths = {strength for label in (heading, row["product_label"], archive["product_label"])
                         if (strength := _annotated_strength(label)) is not None}
            if facts.get("abv") is not None:
                strengths.add(Decimal(str(facts["abv"])))
            if len(strengths) > 1 or distinct_tastings[row["content_id"], _annotated_key(row["product_label"])] != 1:
                pending["ambiguous_heading_link"] += 1
                continue
        evidence = {
            "review_id": row["review_id"], "unit_id": row["unit_id"], "content_id": row["content_id"],
            "source_revision": row["revision_hash"], "source_url": row["permalink"], "source_offset": offset,
            "anchor_method": anchor_method,
            "heading": heading[:180],
            "archive_id": archive["archive_id"], "archive_url": archive["original_link"],
            "archived_label": archive["product_label"], "identity_facts": facts,
        }
        products = options.get(key, ())
        if not products:
            discovery[key].append(evidence)
            continue
        if len({product.expression_id for product in products}) != 1:
            pending["ambiguous_active_expression"] += 1
            continue
        supported = [product for product in products
                     if not _contradicts(product, facts, crosswalk.get(str(identity.get("whiskey_id"))))]
        if not supported:
            pending["conflicting_product_facts"] += 1
            continue
        expression_id = supported[0].expression_id
        assignments[key].append({
            **evidence,
            "action": {
                "kind": "assign", "review_id": row["review_id"], "expression_id": expression_id,
                "release_id": None, "evidence": (
                    f"Product heading at offset {offset} for captured unit {row['unit_id']} agrees "
                    f"with archive record {archive['archive_id']} and the curated expression."
                ),
            },
        })

    def ranked(groups):
        return [{"normalized_label": key, "reviews": rows}
                for key, rows in sorted(groups.items(), key=lambda item: (-len(item[1]), item[0]))]

    return {"run_id": run_id, "assignments": ranked(assignments), "discovery": ranked(discovery),
            "pending": dict(pending)}
