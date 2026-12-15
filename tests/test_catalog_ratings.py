from contextlib import closing
import csv

from src.catalog.database import connect, migrate
from src.catalog.importer import import_run
from src.catalog.matching import expression_key
from src.catalog.ratings import ArchiveScore, ReviewTarget, attribute_score, materialize_ratings
from src.catalog.reviews import materialize_tastings


def test_scale_and_ambiguity_require_evidence():
    target = ReviewTarget("one", ("oak",), (), ("Rating: 4.5/5",))
    claim = attribute_score(ArchiveScore("a", "4.5", None), "Oak", [target])
    assert (claim.normalized_score, claim.scale_source) == (90, "rating_in_verified_review_section")
    claim = attribute_score(ArchiveScore("a", "0", "0-10"), "Oak",
                            [ReviewTarget("one", ("oak",), (), ())])
    assert claim.normalized_score == 0
    claim = attribute_score(ArchiveScore("a", "91", None), "Oak", [target])
    assert claim.reason == "unknown_score_scale"
    claim = attribute_score(ArchiveScore("a", "9/10", None), "Oak", [target, ReviewTarget("two", ("oak",), (), ())])
    assert claim.reason == "ambiguous_product_match" and claim.review_id is None


def test_distinct_comparison_ratings_no_guessing(comparison_store, tmp_path):
    fixture = comparison_store
    with fixture.archive.open(newline="") as handle:
        reader = csv.DictReader(handle)
        fields = reader.fieldnames
        rows = list(reader)
    for row in rows:
        row["Reviewer Rating"] += "/100"
    with fixture.archive.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(reversed(rows))
    with closing(connect(tmp_path / "stage.sqlite")) as db:
        migrate(db)
        import_run(db, fixture.store, fixture.archive, fixture.run_id)
        materialize_tastings(db, fixture.run_id)
        assert materialize_ratings(db, fixture.run_id) == {"pending": 1, "accepted": 2}
        ratings = db.execute("SELECT archive_id, normalized_score, reason FROM rating_claim ORDER BY archive_id")
        assert [tuple(row) for row in ratings] == [
            ("archive-1", None, "ambiguous_product_match"), ("archive-2", 91, None), ("archive-3", 0, None),
        ]


def test_rating_scale_survives_markdown_emphasis():
    receiver = ReviewTarget("review", ("oak 12",), (), ("*Nose*: apple. **Score**: **87.5/100**",))
    result = attribute_score(ArchiveScore("row", "87.5", None), "Oak 12", [receiver])
    assert result.status == "accepted"
    assert result.normalized_score == 87.5
    assert result.scale_source == "rating_in_verified_review_section"


def test_standalone_rating_fraction_must_repeat_the_archive_score():
    sections = ("**Nose**: honey and ash.\n\n**88/100**\n",)
    tasting = ReviewTarget("review", ("oak 12",), (), sections)
    rating = attribute_score(ArchiveScore("source", "88", None), "Oak 12", [tasting])
    assert rating.normalized_score == 88
    assert rating.scale_source == "standalone_rating_in_verified_review_section"
    mismatched = attribute_score(ArchiveScore("source", "89", None), "Oak 12", [tasting])
    assert mismatched.reason == "unknown_score_scale"


def test_rating_lines_do_not_treat_dates_or_inline_ratios_as_scores():
    candidate = ReviewTarget("review", ("oak 12",), (), ("2026/8/10\nMixed 8/10 of the bottle.\n",))
    claim = attribute_score(ArchiveScore("source", "8", None), "Oak 12", [candidate])
    assert claim.reason == "unknown_score_scale"
    conflicted = ReviewTarget("review", ("oak 12",), (), ("Rating: 8/10\n8/100\n",))
    claim = attribute_score(ArchiveScore("source", "8", None), "Oak 12", [conflicted])
    assert claim.reason == "conflicting_score_scale"


def test_explicit_archive_scale_cannot_override_conflicting_review_score():
    target = ReviewTarget("review", ("oak 12",), (), ("Rating: 80/100",))
    claim = attribute_score(ArchiveScore("source", "90/100", None), "Oak 12", [target])
    assert claim.status == "pending"
    assert claim.reason == "conflicting_rating_evidence"
    consistent = attribute_score(ArchiveScore("source", "80/100", None), "Oak 12", [target])
    assert consistent.status == "accepted"


def test_numbered_rating_match_preserves_edition_strength_and_retasting_disambiguation():
    def target(review_id, label):
        return ReviewTarget(review_id, (expression_key(label),), (), (), label)

    standard = target("standard", "Review #15: Oak 12 - 46% ABV")
    special = target("special", "Review #16: Oak 12 Special Edition - 46% ABV")
    archive = ArchiveScore("record-1", "90/100", None)
    claim = attribute_score(archive, "Oak 12 - 46,0%", [special, standard])
    assert (claim.review_id, claim.match_method, claim.status) == ("standard", "numbered_product_label", "accepted")
    claim = attribute_score(archive, "Oak 12 - 48%", [standard, special])
    assert claim.review_id is None and claim.reason == "conflicting_product_strength"
    claim = attribute_score(archive, "Oak 12", [target("retasting", "Oak 12"), standard])
    assert claim.review_id is None and claim.reason == "ambiguous_product_match"
