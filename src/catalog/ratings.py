"""Attach archival rating claims to distinct, evidence-backed tastings."""
from collections import Counter, defaultdict
from dataclasses import astuple, dataclass, replace
from decimal import Decimal
import re
import sqlite3

from bson.json_util import loads

from .database import transaction
from .matching import expression_key
from .reviews import normalize_label

RATING_RULE_VERSION = "archive-rating-v2"
_NUMBER = r"(?:[0-9]+(?:\.[0-9]+)?)"
_SCORE = re.compile(rf"(?P<value>{_NUMBER})(?:\s*/\s*(?P<maximum>{_NUMBER}))?")
_RANGE = re.compile(rf"(?P<minimum>{_NUMBER})\s*[-–]\s*(?P<maximum>{_NUMBER})")
_LABELED_SCORE = re.compile(
    rf"\b(?:rating|score|grade|overall)\s*[:=]\s*({_NUMBER})\s*/\s*({_NUMBER})(?![\d./])", re.I
)
_EXPLICIT_RATING_LINE = re.compile(
    rf"^[ \t]*(?:[-+>•][ \t]*)?(?:"
    rf"(?:overall|final|total)(?:[ \t]+(?:score|rating|grade))?[ \t]*[:=–—-]?[ \t]*)?"
    rf"({_NUMBER})[ \t]*/[ \t]*(10|20|50|100)[ \t]*[.!]?[ \t]*$", re.I | re.M
)


def _source_scales(sections: tuple[str, ...], score: Decimal) -> tuple[set[Decimal], str]:
    # A bare fraction qualifies only as an entire line inside the verified
    # tasting excerpt and only when its numerator repeats the archived score.
    explicit = set()
    lines = set()
    for section in sections:
        cleaned = re.sub(r"[*_]+", "", section)
        explicit.update(Decimal(high) for points, high in _LABELED_SCORE.findall(cleaned)
                        if Decimal(points) == score)
        lines.update(Decimal(high) for points, high in _EXPLICIT_RATING_LINE.findall(cleaned)
                     if Decimal(points) == score)
    kind = "rating_in_verified_review_section" if explicit else "standalone_rating_in_verified_review_section"
    return explicit | lines, kind


@dataclass(frozen=True)
class ArchiveScore:
    archive_id: str
    raw: str | None
    scale: str | None


@dataclass(frozen=True)
class ReviewTarget:
    review_id: str
    labels: tuple[str, ...]
    aliases: tuple[str, ...]
    sections: tuple[str, ...]


@dataclass(frozen=True)
class RatingClaim:
    archive_id: str
    review_id: str | None
    raw_score: str | None
    scale_min: str | None = None
    scale_max: str | None = None
    normalized_score: float | None = None
    scale_source: str | None = None
    match_method: str | None = None
    status: str = "pending"
    reason: str | None = None


def attribute_score(score: ArchiveScore, product: str, candidates: list[ReviewTarget]) -> RatingClaim:
    key = expression_key(product or "")
    matches = [target for target in candidates if key and key in (*target.labels, *target.aliases)]
    claim = RatingClaim(score.archive_id, None, score.raw)
    if not matches:
        return replace(claim, reason="no_verified_product_match")
    if len(matches) > 1:
        return replace(claim, reason="ambiguous_product_match")
    target = matches[0]
    method = "product_label" if key in target.labels else "approved_expression_alias"
    claim = replace(claim, review_id=target.review_id, match_method=method)
    if not score.raw or not score.raw.strip():
        return replace(claim, status="excluded", reason="missing_score")
    parsed = _SCORE.fullmatch(score.raw.strip())
    if parsed is None:
        return replace(claim, reason="invalid_score")
    value = Decimal(parsed["value"])
    minimum = Decimal(0)
    maximum = Decimal(parsed["maximum"]) if parsed["maximum"] else None
    scale_source = "archive_explicit_denominator" if maximum is not None else None
    if score.scale:
        declared = _RANGE.fullmatch(score.scale.strip())
        if declared is None:
            return replace(claim, reason="invalid_declared_scale")
        minimum = Decimal(declared["minimum"])
        declared_max = Decimal(declared["maximum"])
        if maximum is not None and maximum != declared_max:
            return replace(claim, reason="conflicting_score_scale")
        maximum = declared_max
        scale_source = "archive_declared_scale"
    if maximum is None:
        denominators, source_kind = _source_scales(target.sections, value)
        if len(denominators) == 1:
            maximum = denominators.pop()
            scale_source = source_kind
        elif denominators:
            return replace(claim, reason="conflicting_score_scale")
        else:
            return replace(claim, reason="unknown_score_scale")
    claim = replace(claim, scale_min=str(minimum), scale_max=str(maximum), scale_source=scale_source)
    if maximum <= minimum or not minimum <= value <= maximum:
        return replace(claim, reason="out_of_range_score")
    return replace(claim, normalized_score=float(100 * (value - minimum) / (maximum - minimum)), status="accepted")


def _reconcile(claims):
    by_review = defaultdict(list)
    for claim in claims:
        if claim.review_id and claim.status != "excluded":
            by_review[claim.review_id].append(claim)
    replacements = {}
    for group in by_review.values():
        accepted = sorted((claim for claim in group if claim.status == "accepted"), key=lambda claim: claim.archive_id)
        if not accepted:
            continue
        if len({claim.normalized_score for claim in accepted}) > 1 or len(accepted) != len(group):
            for claim in accepted:
                replacements[claim.archive_id] = replace(claim, status="pending", reason="conflicting_rating_claims")
        else:
            for claim in accepted[1:]:
                replacements[claim.archive_id] = replace(claim, status="excluded", reason="duplicate_rating_claim")
    return [replacements.get(claim.archive_id, claim) for claim in claims]


def materialize_ratings(conn: sqlite3.Connection, run_id: str) -> dict[str, int]:
    """Replace this run's ratings from current assignments and archive evidence."""
    with transaction(conn):
        if not conn.execute("SELECT 1 FROM extraction_run WHERE run_id = ?", (run_id,)).fetchone():
            raise ValueError(f"Unknown staged run {run_id!r}")
        alternatives = defaultdict(list)
        for row in conn.execute("SELECT expression_id, alias FROM expression_alias"):
            alternatives[row["expression_id"]].append(expression_key(row["alias"]))
        targets = defaultdict(list)
        for row in conn.execute("""
            SELECT r.review_id, r.content_id, r.reviewer, a.expression_id,
                   e.display_name, a.release_id, u.product_label, u.sections, c.text
            FROM tasting_review r JOIN extraction_unit u ON u.unit_id = r.selected_unit_id
            JOIN source_content c USING (content_id)
            LEFT JOIN review_assignment a USING (review_id)
            LEFT JOIN expression e ON e.expression_id = a.expression_id
            WHERE r.run_id = ?
        """, (run_id,)):
            aliases = tuple(alternatives[row["expression_id"]])
            if row["display_name"]:
                aliases += (expression_key(row["display_name"]),)
            sections = tuple(row["text"][span["start"]:span["end"]] for span in loads(row["sections"]))
            targets[row["content_id"], normalize_label(row["reviewer"])].append(
                ReviewTarget(row["review_id"], (expression_key(row["product_label"]),), aliases, sections)
            )
        claims = []
        for row in conn.execute("SELECT * FROM archive_record ORDER BY archive_id"):
            raw = loads(row["raw_record"])
            score = ArchiveScore(row["archive_id"], row["raw_score"], raw.get("Rating Scale"))
            if not row["content_id"] or not row["reviewer"]:
                claims.append(RatingClaim(score.archive_id, None, score.raw, reason="unverified_review_source"))
                continue
            matches = targets[row["content_id"], normalize_label(row["reviewer"])]
            claims.append(attribute_score(score, row["product_label"], matches))
        reconciled = _reconcile(claims)
        conn.execute("DELETE FROM rating_claim WHERE run_id = ?", (run_id,))
        conn.executemany("INSERT INTO rating_claim VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                         [(run_id, *astuple(claim)) for claim in reconciled])
        return dict(Counter(claim.status for claim in reconciled))
