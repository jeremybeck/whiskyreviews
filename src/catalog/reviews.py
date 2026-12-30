"""Resolve repeated extraction units to tastings using verified source spans."""
from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from decimal import Decimal
from bson.json_util import loads
import re
import sqlite3
import unicodedata

from ..durable_identity import digest
from .database import transaction
from .matching import expression_key

MATCHING_VERSION = "source-span-v1"
HEADING_MATCHING_VERSION = "source-heading-v1"
NUMBERED_HEADING_VERSION = "source-heading-numbered-v1"
ANNOTATED_HEADING_VERSION = "source-heading-annotated-v1"
BULLET_HEADING_VERSION = "source-heading-bullet-v1"
_REVIEW_PREFIX = re.compile(r"^review\s*#?\s*\d+\s*:\s*", re.IGNORECASE)
_STRENGTH_SUFFIX = re.compile(r"\s+[-–—]\s+(?P<abv>\d{1,2}(?:[.,]\d+)?)\s*%(?:\s*ABV)?\s*$", re.IGNORECASE)
_HASH_PREFIX = re.compile(r"^\s*#{1,6}\s*")
_EMPHASIS = re.compile(r"^(?P<mark>\*{1,3}|_{1,3})(?P<name>.+?)(?P=mark)$")
_MARKDOWN_HEADING = re.compile(r"^\s*(?:(?:#{1,6}\s+)(?P<heading>[^#]+?)\s*#*|(?P<mark>\*{1,3}|_{1,3})(?P<emphasis>.+?)(?P=mark))\s*$")
_HEADING_EMPHASIS = re.compile(r"^(?P<mark>\*{1,3}|_{1,3})(?P<name>.+?)(?P=mark)(?P<rest>.*)$")
_BULLET_HEADING = re.compile(r"^\s*[*+-]\s+\*\*(?P<name>[^*\r\n]+)\*\*\s*:\s*\S")
_HEADING_METADATA = re.compile(
    r"(?:\s*[,|;]\s*|\s+[-–—]\s+|\s+)"
    r"(?:[~≈]?\s*(?P<abv>\d{1,2}(?:[.,]\d+)?)\s*%(?=\s*(?:ABV\b|[,);|*/]|$))|[$£€]\s*\d)", re.I
)
_TASTING_LINE = re.compile(
    r"^[*_\s]*(?:(?:nose|palate|appearance|body)\b|\d{1,2}(?:[.,]\d+)?\s*%)", re.I
)
_DISCRIMINATORS = ("distillery", "bottler", "expression", "age", "age_status",
                   "batch", "vintage_year", "bottling_year", "cask", "abv")


def normalize_label(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


@dataclass(frozen=True)
class Candidate:
    unit_id: str
    content_id: str
    reviewer: str
    label: str
    sections: tuple[tuple[int, int], ...]
    facts: dict
    eligible_reason: str | None = None
    text: str = ""
    locator: str = ""


@dataclass(frozen=True)
class Tasting:
    review_id: str
    content_id: str
    reviewer: str
    unit_ids: tuple[str, ...]
    version: str = MATCHING_VERSION
    heading_offset: int | None = None


@dataclass(frozen=True)
class Resolution:
    tastings: tuple[Tasting, ...]
    pending: dict[str, str]


def _conflicts(candidates: list[Candidate], *, normalize_expression: bool = False) -> bool:
    for field in _DISCRIMINATORS:
        values = set()
        for candidate in candidates:
            value = candidate.facts.get(field)
            if value is not None and value != "unknown":
                values.add(expression_key(str(value)) if normalize_expression and field == "expression" else normalize_label(str(value)))
        if len(values) > 1:
            return True
    return False


def resolve_tastings(candidates: list[Candidate], run_id: str) -> Resolution:
    """Group identical verified anchors. Quarantine disagreements without transitive merges."""
    pending = {}
    by_content = defaultdict(list)
    for row in candidates:
        if row.eligible_reason:
            pending[row.unit_id] = row.eligible_reason
        else:
            by_content[row.content_id, row.reviewer].append(row)
    tastings = []
    for (content_id, reviewer), rows in sorted(by_content.items()):
        anchors = defaultdict(list)
        for row in rows:
            anchors[row.sections].append(row)
        ambiguous = set()
        keys = sorted(anchors)
        for index, sections in enumerate(keys):
            for other in keys[index + 1:]:
                # Same product with intersecting but different anchors may be a
                # repeat extraction or a re-tasting. Leave both for inspection.
                if (any(a < d and c < b for a, b in sections for c, d in other)
                        and {u.label for u in anchors[sections]} & {u.label for u in anchors[other]}):
                    ambiguous.update((sections, other))
        for sections, units in sorted(anchors.items()):
            if sections in ambiguous:
                reason = "overlapping_product_spans"
            elif len({unit.label for unit in units}) > 1 or _conflicts(units):
                reason = "conflicting_product_at_same_span"
            else:
                review_id = digest([MATCHING_VERSION, run_id, content_id, reviewer, sections])
                tastings.append(Tasting(review_id, content_id, reviewer, tuple(sorted(u.unit_id for u in units))))
                continue
            pending.update((u.unit_id, reason) for u in units)
    return Resolution(tuple(tastings), pending)


def _headings(text: str) -> list[tuple[int, str]]:
    offset = 0
    results = []
    for line in text.splitlines(keepends=True):
        match = _MARKDOWN_HEADING.fullmatch(line.rstrip("\r\n"))
        if match:
            name = match["heading"] or match["emphasis"]
            results.append((offset, expression_key(name)))
        offset += len(line)
    return results


def _numbered_key(label: str) -> str:
    without_prefix = _REVIEW_PREFIX.sub("", label.strip())
    return expression_key(_STRENGTH_SUFFIX.sub("", without_prefix))


def declared_strength(label: str) -> Decimal | None:
    match = _STRENGTH_SUFFIX.search(label)
    return Decimal(match["abv"].replace(",", ".")) if match else None


def _numbered_headings(text: str) -> list[tuple[int, str]]:
    offset = 0
    results = []
    for line in text.splitlines(keepends=True):
        without_strength = _STRENGTH_SUFFIX.sub("", line.strip())
        title = _HASH_PREFIX.sub("", without_strength, count=1)
        emphasis = _EMPHASIS.fullmatch(title)
        if emphasis or title != without_strength:
            body = emphasis["name"] if emphasis else title
            product = _REVIEW_PREFIX.sub("", body.strip())
            key = _numbered_key(body)
            if key:
                results.append((offset + line.index(product), key))
        offset += len(line)
    return results


def _annotated_key(label: str) -> str:
    prefix = _HEADING_METADATA.split(label, maxsplit=1)[0]
    return _numbered_key(prefix.rstrip())


def _annotated_strength(label: str) -> Decimal | None:
    metadata = _HEADING_METADATA.search(label)
    if metadata and metadata["abv"]:
        return Decimal(metadata["abv"].replace(",", "."))
    return None


def _annotated_headings(text: str) -> list[tuple[int, str]]:
    """Find exact section labels with adjacent strength or price notation."""
    result = []
    offsets = 0
    lines = text.splitlines(keepends=True)
    for index, line in enumerate(lines):
        raw = line.strip()
        title = _HASH_PREFIX.sub("", raw, count=1)
        emphasis = _HEADING_EMPHASIS.fullmatch(title)
        if emphasis:
            name, after = emphasis["name"], emphasis["rest"]
            # A bold mention in prose can refer to another bottling.
            if after.strip() and not _HEADING_METADATA.match(after):
                offsets += len(line)
                continue
        elif (raw != title or _REVIEW_PREFIX.match(title)
              or (index + 2 < len(lines) and not lines[index + 1].strip()
                  and _TASTING_LINE.match(lines[index + 2]))):
            name = title
        else:
            offsets += len(line)
            continue
        key = _annotated_key(name)
        if key:
            result.append((offsets + line.index(name), key))
        offsets += len(line)
    return result


def _bullet_headings(text: str) -> list[tuple[int, str]]:
    """Find bold product labels at the start of bulleted tasting notes."""
    result = []
    offset = 0
    for line in text.splitlines(keepends=True):
        match = _BULLET_HEADING.match(line)
        if match:
            key = _annotated_key(match["name"])
            if key:
                result.append((offset + match.start("name"), key))
        offset += len(line)
    return result


_METADATA_LINE = re.compile(
    r"^(?:(?:abv|strength|proof|age|price|cost|region|country|origin|type|source|sample|colour|color)"
    r"\s*[:=–—-]\s*\S.{0,100}|\d{1,2}(?:[.,]\d+)?\s*%\s*(?:ABV)?|"
    r"nose|palate|taste|finish|appearance|[-–—=]{3,}|&nbsp;)$", re.I
)
_STRIP_MARKUP = str.maketrans("", "", "*_")


def heading_witness(text: str, spans: list[dict], key: str, labels: set[str]) -> tuple[int, str] | None:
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


def validate_duplicate_tasting(conn: sqlite3.Connection, source_id: str, target_id: str) -> None:
    """Check a reviewed duplicate against both immutable physical tastings."""
    rows = conn.execute("""
        SELECT r.content_id, r.run_id, r.reviewer, u.unit_id, u.product_label, u.sections, u.raw_claims
        FROM active_tasting r JOIN extraction_unit u ON u.unit_id = r.selected_unit_id
        WHERE r.review_id IN (?, ?)
    """, (source_id, target_id)).fetchall()
    if len(rows) != 2:
        raise ValueError("A duplicate decision requires two distinct active tastings")
    if len({(row["run_id"], row["content_id"], row["reviewer"]) for row in rows}) != 1:
        raise ValueError("Duplicate tastings must share the run, source revision and reviewer")
    candidates = []
    for row in rows:
        identity, = loads(row["raw_claims"])["identities"]
        spans = tuple((span["start"], span["end"]) for span in loads(row["sections"]))
        candidates.append(Candidate(row["unit_id"], row["content_id"], row["reviewer"],
                                    _numbered_key(row["product_label"]), spans, identity["facts"]))
    first, second = candidates
    if not first.label or first.label != second.label or _conflicts(candidates, normalize_expression=True):
        raise ValueError("Duplicate tastings have incompatible product evidence")
    strengths = {strength for row in rows if (strength := declared_strength(row["product_label"])) is not None}
    if len(strengths) > 1:
        raise ValueError("Duplicate tastings declare different strengths")
    if not any(all(any(low <= start and end <= high for low, high in outer.sections)
                   for start, end in inner.sections)
               for inner, outer in ((first, second), (second, first))):
        raise ValueError("A duplicate tasting's verified spans must be contained in the other tasting")


def recover_heading_tastings(candidates: list[Candidate], result: Resolution, run_id: str, *,
                             numbered: bool = False, annotated: bool = False, bullet: bool = False) -> Resolution:
    """Resolve only pending units with a unique, source-written product heading."""
    recoverable = {"overlapping_product_spans", "conflicting_product_at_same_span"}
    if bullet:
        normalize_heading, find_headings, version = _annotated_key, _bullet_headings, BULLET_HEADING_VERSION
    elif annotated:
        normalize_heading, find_headings, version = _annotated_key, _annotated_headings, ANNOTATED_HEADING_VERSION
    elif numbered:
        normalize_heading, find_headings, version = _numbered_key, _numbered_headings, NUMBERED_HEADING_VERSION
    else:
        normalize_heading, find_headings, version = expression_key, _headings, HEADING_MATCHING_VERSION
    by_content = defaultdict(list)
    reviewers = defaultdict(set)
    for row in candidates:
        by_content[row.content_id, row.reviewer].append(row)
        if row.reviewer:
            reviewers[row.content_id].add(row.reviewer)
    pending = dict(result.pending)
    tastings = list(result.tastings)
    for (content_id, reviewer), rows in sorted(by_content.items()):
        if (annotated or bullet) and len(reviewers[content_id]) != 1:
            continue
        if not any(pending.get(row.unit_id) in recoverable for row in rows):
            continue
        by_key = defaultdict(list)
        for row in rows:
            key = normalize_heading(row.label)
            if key:
                by_key[key].append(row)
        # A bulleted section can cross a product that has no extraction unit;
        # that heading must still prevent the span from being attributed here.
        headings = [(offset, key) for offset, key in find_headings(rows[0].text) if bullet or key in by_key]
        counts = Counter(key for _, key in headings)
        accepted_spans = [span for row in rows if row.unit_id not in result.pending for span in row.sections]
        proposed = []
        for offset, key in headings:
            if key not in by_key or counts[key] != 1:
                continue
            matching = []
            # A preexisting accepted tasting for this product takes precedence.
            if any(row.unit_id not in pending for row in by_key[key]):
                continue
            for row in by_key[key]:
                if pending.get(row.unit_id) not in recoverable:
                    continue
                in_scope = [(point, name) for point, name in headings
                            if any(start <= point < end for start, end in row.sections)]
                if in_scope == [(offset, key)] and not any(
                    a < d and c < b for a, b in row.sections for c, d in accepted_spans
                ):
                    matching.append(row)
            if not matching or _conflicts(matching, normalize_expression=True):
                continue
            if annotated or bullet:
                source_line = rows[0].text[offset:].splitlines()[0]
                if bullet:
                    source_line = source_line.split("**", 1)[0]
                end = offset + len(source_line.rstrip())
                strengths = {
                    strength for label in (source_line, *(row.label for row in matching))
                    if (strength := _annotated_strength(label)) is not None
                }
                strengths.update(Decimal(str(row.facts["abv"])) for row in matching if row.facts.get("abv") is not None)
                if len(strengths) > 1 or not all(any(start <= offset < end <= high for start, high in row.sections)
                                                for row in matching):
                    continue
            review_id = digest([version, run_id, content_id, reviewer, offset, key])
            ids = tuple(sorted(row.unit_id for row in matching))
            proposed.append((Tasting(review_id, content_id, reviewer, ids, version, offset),
                             [span for row in matching for span in row.sections]))
        for index, (tasting, spans) in enumerate(proposed):
            if (annotated or bullet) and any(a < d and c < b for other, (_, other_spans) in enumerate(proposed)
                                 if other != index for a, b in spans for c, d in other_spans):
                continue
            tastings.append(tasting)
            for unit_id in tasting.unit_ids:
                del pending[unit_id]
    return replace(result, tastings=tuple(tastings), pending=pending)


def quarantine_shared_source(candidates: list[Candidate], result: Resolution) -> Resolution:
    """Quarantine identical captured passages assigned to different reviewers."""
    by_id = {row.unit_id: row for row in candidates}
    groups = defaultdict(list)
    snapshot_reviewers = defaultdict(set)
    for candidate in candidates:
        if candidate.locator == "snapshot:first-comment" and candidate.reviewer:
            snapshot_reviewers[candidate.content_id].add(candidate.reviewer)
    for review in result.tastings:
        row = by_id[review.unit_ids[0]]
        content = tuple(normalize_label(row.text[start:end]) for start, end in row.sections)
        if content and all(content):
            groups[review.content_id, "text", content].append(review)
        if review.heading_offset is not None:
            groups[review.content_id, "heading", review.heading_offset].append(review)
    disputed = {
        review.review_id for group in groups.values() if len({review.reviewer for review in group}) > 1
        for review in group
    }
    disputed.update(
        review.review_id for review in result.tastings if len(snapshot_reviewers[review.content_id]) > 1
    )
    pending = dict(result.pending)
    for review in result.tastings:
        if review.review_id in disputed:
            pending.update((unit_id, "shared_passage_distinct_reviewers") for unit_id in review.unit_ids)
    return Resolution(tuple(review for review in result.tastings if review.review_id not in disputed), pending)


def _candidate(row: sqlite3.Row) -> Candidate:
    reviewer = normalize_label(row["reviewer"] or "")
    label = normalize_label(row["product_label"])
    sections = tuple(sorted({(s["start"], s["end"]) for s in loads(row["sections"])}))
    identities = loads(row["raw_claims"])["identities"]
    has_compatible_identity = (len(identities) == 1
                               and identities[0].get("source_post_id") == row["source_record_id"])
    reason = None
    if row["attribution"] != "clear":
        reason = "unclear_attribution"
    elif not reviewer or not label:
        reason = "missing_reviewer_or_product"
    elif not sections or any(not 0 <= a < b <= len(row["text"]) for a, b in sections):
        reason = "unverified_sections"
    elif not has_compatible_identity:
        reason = "ambiguous_identity_evidence"
    return Candidate(row["unit_id"], row["content_id"], reviewer, label, sections,
                     identities[0].get("facts", {}) if has_compatible_identity else {}, reason, row["text"], row["locator"])


def materialize_tastings(conn: sqlite3.Connection, run_id: str, *, recover_headings: bool = True) -> dict[str, int]:
    """Create tasting and disposition rows in a staging database before catalog assignment."""
    with transaction(conn):
        if not conn.execute("SELECT 1 FROM extraction_run WHERE run_id = ?", (run_id,)).fetchone():
            raise ValueError(f"Unknown staged run {run_id!r}")
        rows = conn.execute("""
            SELECT DISTINCT u.*, e.content_id, e.reviewer, e.source_record_id, s.text, s.locator
            FROM extraction_unit u
            JOIN extraction e ON u.extraction_id = e.extraction_id
            JOIN source_content s ON e.content_id = s.content_id
            JOIN run_item i ON e.extraction_id = i.extraction_id
            WHERE i.run_id = ?
        """, (run_id,))
        candidates = [_candidate(row) for row in rows]
        result = resolve_tastings(candidates, run_id)
        if recover_headings:
            result = recover_heading_tastings(candidates, result, run_id)
            result = recover_heading_tastings(candidates, result, run_id, numbered=True)
        result = quarantine_shared_source(candidates, result)
        if recover_headings:
            result = recover_heading_tastings(candidates, result, run_id, annotated=True)
            result = recover_heading_tastings(candidates, result, run_id, bullet=True)
        existing = {tuple(row) for row in conn.execute(
            "SELECT unit_id, review_id, disposition, reason FROM unit_disposition WHERE run_id = ?", (run_id,)
        )}
        dispositions = [
            (unit_id, review.review_id, "linked", "verified_product_heading" if review.version in {
                HEADING_MATCHING_VERSION, NUMBERED_HEADING_VERSION, ANNOTATED_HEADING_VERSION, BULLET_HEADING_VERSION}
             else "verified_source_span")
            for review in result.tastings for unit_id in review.unit_ids
        ] + [(unit_id, None, "pending", reason) for unit_id, reason in sorted(result.pending.items())]
        if existing and existing != set(dispositions):
            raise ValueError("Staged tasting assignments changed. Rebuild in a fresh database before replaying decisions.")
        if not existing:
            conn.executemany("INSERT INTO tasting_review VALUES (?, ?, ?, ?, ?, ?)", [
                (r.review_id, run_id, r.content_id, r.reviewer, r.unit_ids[0], r.version)
                for r in result.tastings
            ])
            conn.executemany("INSERT INTO unit_disposition VALUES (?, ?, ?, ?, ?)",
                             [(run_id, *row) for row in dispositions])
        return {"reviews": len(result.tastings), **Counter(row[2] for row in dispositions)}
