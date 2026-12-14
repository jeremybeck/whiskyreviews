"""Preview expression assignments corroborated by archived canonical identities."""
from collections import Counter, defaultdict
import re
import sqlite3

from bson.json_util import loads

from ..durable_identity import digest
from ..identity_rules import normalize_producer
from .matching import expression_key
from .reviews import _numbered_headings, _numbered_key, _REVIEW_PREFIX, _STRENGTH_SUFFIX

_RELEASE_FIELDS = ("bottler", "batch", "bottling_year", "vintage_year")
_CASK_IDENTIFIER = re.compile(
    r"(?:#\s*[a-z]?[0-9][a-z0-9.\-]*|\b(?:cask|barrel)\s+(?:no\.?|number|id)\s*[a-z0-9.\-]*[0-9][a-z0-9.\-]*)",
    re.IGNORECASE
)
_RELEASE_WORDS = re.compile(r"\b(?:batch\s+\w+|cask\s+[0-9]+|(?:19|20)[0-9]{2}|cask no|bottle\s+[0-9]+)\b")
_GENERIC = {"single malt", "whisky", "whiskey", "blend", "blended malt", "scotch", "bourbon", "rye"}
_OPENING_LABEL = re.compile(
    r"^.{1,170}?(?=\s+(?:(?:\d{1,2}(?:[.,]\d+)?)\s*%|\d{2,3}\s+proof)"
    r"|\s*(?:[/|,]\s*|[-–—]\s+)(?=(?:\d{1,2}(?:[.,]\d+)?)\s*%))", re.I
)


_LEADING_EMPHASIS = re.compile(r"^\s*[#>\s]*(?P<mark>\*{1,3}|_{1,3})(?P<label>.*?)(?P=mark)")
_REVIEW_INTRO = re.compile(r"\b(?:this is (?:my |a )?review of|(?:i am|i['’]m|today i(?: am|['’]m)) reviewing)\s+(?:the\s+)?", re.I)


def _product_keys(facts: dict) -> tuple[str, str] | None:
    cask = str(facts.get("cask") or "").strip()
    numbered_cask = bool(_CASK_IDENTIFIER.search(cask) or re.fullmatch(r"[0-9]+(?:[.\-][a-z0-9]+)?", cask, re.I))
    if facts.get("multiple_products") or numbered_cask or any(facts.get(field) for field in _RELEASE_FIELDS):
        return None
    producer = normalize_producer(facts.get("distillery"))
    expression = expression_key(facts.get("expression") or "")
    if not producer or not expression or expression in _GENERIC:
        return None
    key = expression if expression.startswith(producer + " ") else f"{producer} {expression}"
    return None if _RELEASE_WORDS.search(key) else (producer, key)


def _source_witness(text: str, spans: list[dict], key: str, competing_keys: set[str]) -> int | None:
    anchors = _numbered_headings(text)
    matching = [offset for offset, heading in anchors if heading == key]
    scoped = [(offset, heading) for offset, heading in anchors
              if any(span["start"] <= offset < span["end"] for span in spans)]
    if any(heading != key and heading in competing_keys for _, heading in scoped):
        return None
    if len(matching) == 1 and (matching[0], key) in scoped:
        return matching[0]
    if matching:
        # A labeled heading outside the captured spans is evidence for another
        # tasting, even if the same product is mentioned in an introduction.
        return None
    for span in spans:
        excerpt = text[span["start"]:span["end"]]
        offset = span["start"]
        for line in excerpt.splitlines(keepends=True):
            if line.strip():
                break
            offset += len(line)
        opening = text[offset:span["end"]].split("\n", 1)[0].strip()
        if not opening:
            continue
        emphasis = _LEADING_EMPHASIS.match(opening)
        label = _REVIEW_PREFIX.sub("", opening.lstrip("#*_ ").rstrip("*_ "))
        raw_candidates = [label]
        if emphasis:
            raw_candidates.append(_REVIEW_PREFIX.sub("", emphasis["label"]))
        regulated = _OPENING_LABEL.match(label)
        if regulated:
            raw_candidates.append(regulated[0])
        intro = _REVIEW_INTRO.search(opening)
        if intro:
            phrase = re.split(r"(?<=[a-zA-Z0-9])(?:[.!?](?=\s|$)|,\s+(?=\d{1,2}(?:[.,]\d+)?\s*%))",
                              opening[intro.end():], maxsplit=1)[0]
            raw_candidates.append(phrase)
        if any(expression_key(part.rstrip("*_ -–—,|")) == key for part in raw_candidates):
            return offset
    return None


def _near_key(label: str) -> tuple[str, ...]:
    return tuple(sorted(token for token in label.split() if token != "the"))


def preview_legacy_expansion(conn: sqlite3.Connection, run_id: str, legacy_records) -> dict:
    """Draft expression-only links for matching reviewed source and canonical claims."""
    if not conn.execute("SELECT 1 FROM extraction_run WHERE run_id = ?", (run_id,)).fetchone():
        raise ValueError(f"Unknown staged run {run_id!r}")
    canonical = defaultdict(list)
    identities_by_key = defaultdict(set)
    for row in legacy_records:
        if row.get("whiskey_id") and isinstance(row.get("facts"), dict):
            facts = row["facts"]
            canonical[str(row["whiskey_id"])].append(facts)
            product = _product_keys(facts)
            if product:
                producer, key = product
                identities_by_key[key].add((producer, facts.get("age"), facts.get("age_status") == "nas"))
    expressions = {}
    keys = defaultdict(set)
    near = defaultdict(set)
    for row in conn.execute("""
        SELECT e.expression_id, e.display_name AS label, e.age_years
        FROM expression e WHERE NOT EXISTS (SELECT 1 FROM expression_redirect r WHERE r.source_id = e.expression_id)
        UNION
        SELECT a.expression_id, a.alias, e.age_years FROM expression_alias a JOIN expression e USING (expression_id)
        WHERE NOT EXISTS (SELECT 1 FROM expression_redirect r WHERE r.source_id = a.expression_id)
    """):
        key = expression_key(row["label"])
        keys[key].add(row["expression_id"])
        near[_near_key(key)].add(row["expression_id"])
        expressions[row["expression_id"]] = row["age_years"]
    distillers = defaultdict(set)
    like_producers = {}
    for row in conn.execute("""
        SELECT p.producer_id, p.display_name AS name FROM producer p
        UNION SELECT producer_id, alias FROM producer_alias
    """):
        like_producers[normalize_producer(row["name"])] = row["producer_id"]
    for row in conn.execute("""
        SELECT ep.expression_id, p.display_name, a.alias FROM expression_producer ep
        JOIN producer p USING (producer_id) LEFT JOIN producer_alias a USING (producer_id)
        WHERE ep.role = 'distiller'
    """):
        distillers[row["expression_id"]].update(normalize_producer(value) for value in (row["display_name"],row["alias"]) if value)

    groups = defaultdict(list)
    pending = Counter()
    competing_by_content = {}
    for row in conn.execute("""
        SELECT r.review_id, r.content_id, r.reviewer, c.post_id, c.text, c.revision_hash, p.permalink,
               u.unit_id, u.product_label, u.sections, u.raw_claims
        FROM tasting_review r JOIN extraction_unit u ON u.unit_id = r.selected_unit_id
        JOIN source_content c USING (content_id) JOIN source_post p USING (post_id)
        LEFT JOIN review_assignment a USING (review_id)
        WHERE r.run_id = ? AND a.review_id IS NULL ORDER BY r.review_id
    """, (run_id,)):
        identity = loads(row["raw_claims"])["identities"][0]
        whiskey_id = identity.get("whiskey_id")
        candidates = canonical.get(str(whiskey_id), ())
        if identity.get("status") != "resolved" or len(candidates) != 1:
            pending["no_unique_resolved_legacy_identity"] += 1
            continue
        src, old = identity["facts"], candidates[0]
        product = _product_keys(src)
        if product is None or product != _product_keys(old):
            pending["identity_or_release_disagreement"] += 1
            continue
        producer, key = product
        age = old.get("age")
        nas = old.get("age_status") == "nas"
        if (src.get("age") != age or (src.get("age_status") == "nas") != nas
                or _numbered_key(row["product_label"]) != key or len(identities_by_key[key]) != 1):
            pending["product_name_or_age_disagreement"] += 1
            continue
        content_id = row["content_id"]
        if content_id not in competing_by_content:
            competing_by_content[content_id] = {
                _numbered_key(other["product_label"]) for other in conn.execute("""
                    SELECT DISTINCT u.product_label FROM extraction_unit u JOIN extraction e USING (extraction_id)
                    WHERE e.content_id = ?
                """, (content_id,))
            }
        offset = _source_witness(row["text"], loads(row["sections"]), key, competing_by_content[content_id])
        if offset is None:
            pending["no_verified_product_anchor"] += 1
            continue
        options = keys[key]
        if len(options) > 1:
            pending["ambiguous_active_expression"] += 1
            continue
        expression_id = next(iter(options), None)
        if expression_id and (producer not in distillers[expression_id] or expressions[expression_id] != age):
            pending["active_expression_facts_disagree"] += 1
            continue
        if not expression_id and near[_near_key(key)]:
            pending["possible_existing_alias"] += 1
            continue
        group_id = (key, producer, age, nas, expression_id)
        groups[group_id].append({
            "review_id": row["review_id"], "unit_id": row["unit_id"], "source_post_id": row["post_id"],
            "source_url": row["permalink"], "source_revision": row["revision_hash"], "source_offset": offset,
            "heading": row["text"][offset:offset+180].splitlines()[0], "legacy_id": str(whiskey_id),
            "legacy_facts_hash": digest(old), "distiller_claim": src["distillery"],
            "product_label": _STRENGTH_SUFFIX.sub("", _REVIEW_PREFIX.sub("", row["product_label"])),
        })

    result = []
    for (key, producer, age, nas, current), rows in sorted(groups.items(), key=lambda item: item[0][0]):
        new_id = current or "legacy-expression-" + digest([producer, key, age, nas])[:24]
        producer_id = like_producers.get(producer) or "producer-" + producer.replace(" ", "-")
        expression_actions = []
        if current is None:
            if producer not in like_producers:
                expression_actions.append({"kind":"add_producer", "producer_id":producer_id,
                                           "display_name":rows[0]["distiller_claim"]})
            expression_actions.extend([
                {"kind":"add_expression", "expression_id":new_id, "display_name":rows[0]["product_label"],
                 "age_status":"stated" if age is not None else "nas" if nas else "unknown", "age_years":age},
                {"kind":"add_producer_role", "expression_id":new_id, "producer_id":producer_id, "role":"distiller"},
            ])
        result.append({
            "expression_id": new_id, "normalized_label": key, "new_expression": current is None,
            "distinct_posts": len({row["source_post_id"] for row in rows}),
            "catalog_actions": expression_actions, "source_evidence": rows,
            "assignment_actions": [
                {"kind":"assign", "review_id":row["review_id"], "expression_id":new_id, "release_id":None,
                 "evidence":f"Exact product anchor in captured unit {row['unit_id']} agrees with archived canonical ID {row['legacy_id']}."}
                for row in rows
            ],
        })
    return {"run_id": run_id, "groups": result, "pending": dict(pending)}


def select_legacy_actions(report: dict, reviewed_labels: list[str]) -> list[dict]:
    """Collect independently previewable batches for an explicit set of reviewed labels."""
    groups = {group["normalized_label"]: group for group in report["groups"]}
    selected = set(reviewed_labels)
    if len(selected) != len(reviewed_labels) or not selected <= groups.keys():
        raise ValueError("Reviewed labels are duplicated or no longer present in the preview")
    producers = set()
    actions = []
    for label in sorted(selected):
        group = groups[label]
        for action in group["catalog_actions"]:
            if action["kind"] == "add_producer":
                if action["producer_id"] in producers:
                    continue
                producers.add(action["producer_id"])
            actions.append(action)
        actions.extend(group["assignment_actions"])
    return actions
