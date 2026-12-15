from contextlib import closing
from dataclasses import replace

from src.catalog.database import connect, migrate
from src.catalog.importer import import_run
from src.catalog.reviews import Candidate, materialize_tastings, resolve_tastings


def test_resolver_preserves_comments_and_retastings(comparison_store, tmp_path):
    fixture = comparison_store
    with closing(connect(tmp_path / "catalog.sqlite")) as conn:
        migrate(conn)
        import_run(conn, fixture.store, fixture.archive, fixture.run_id)
        result = materialize_tastings(conn, fixture.run_id)
        assert result == {"reviews": 4, "linked": 7}
        assert materialize_tastings(conn, fixture.run_id) == result
        counts = conn.execute("SELECT count(*) FROM unit_disposition GROUP BY review_id").fetchall()
        assert sorted(row[0] for row in counts) == [1, 2, 2, 2]


def test_conflicting_anchors_do_not_merge():
    first = Candidate("a", "content", "reviewer", "whiskey", ((1, 5),), {"batch": "A"})
    second = replace(first, unit_id="b", facts={"batch": "B"})
    third = replace(first, unit_id="c", sections=((10, 15),))
    result = resolve_tastings([first, second, third], "run")
    assert result == resolve_tastings([third, first, second], "run")
    assert [row.unit_ids for row in result.tastings] == [("c",)]
    assert result.pending == {"a": "conflicting_product_at_same_span", "b": "conflicting_product_at_same_span"}


def test_heading_recovery_requires_an_independent_explicit_anchor():
    from src.catalog.reviews import recover_heading_tastings

    text = "**Oak 12**\nNose: smoke. Finish: long.\n\n**Ash 10**\nNose: pear."
    other = text.index("**Ash 10**")
    first = Candidate("a", "content", "reviewer", "oak 12", ((0, other - 2),), {"age": 12}, text=text)
    second = replace(first, unit_id="b", label="oak 12 year old", sections=((0, other - 1),))
    # Repeated extraction boundaries disagree, but both contain the same named heading.
    # Raw label differences alone stay pending in the original resolver only
    # when they are on exactly the same span or share one identical raw label.
    second = replace(second, label=first.label)
    wrong = replace(first, unit_id="c", label="ash 10")
    baseline = resolve_tastings([first, second, wrong], "run")
    result = recover_heading_tastings([first, second, wrong], baseline, "run")
    assert [review.unit_ids for review in result.tastings] == [("a", "b")]
    assert result.pending["c"] == "overlapping_product_spans"

    split = replace(second, sections=((0, len(text)),))
    baseline = resolve_tastings([first, split, wrong], "run")
    result = recover_heading_tastings([first, split, wrong], baseline, "run")
    assert [review.unit_ids for review in result.tastings] == [("a",)]
    assert "b" in result.pending


def test_same_comment_text_from_different_reviewers_is_quarantined():
    from src.catalog.reviews import quarantine_shared_source

    text = "**Oak 12**\nNose: smoke. Palate: burnt sugar."
    row = Candidate("a", "captured-comment", "reviewer-a", "oak 12", ((0, len(text)),), {}, text=text)
    impostor = replace(row, unit_id="b", reviewer="reviewer-b")
    linked = replace(row, unit_id="c", reviewer="reviewer-b", content_id="verified-comment-b")
    candidates = [row, impostor, linked]
    result = quarantine_shared_source(candidates, resolve_tastings(candidates, "run"))
    assert [review.unit_ids for review in result.tastings] == [("c",)]
    assert result.pending == {"a": "shared_passage_distinct_reviewers", "b": "shared_passage_distinct_reviewers"}


def test_different_offsets_cannot_identify_two_authors_of_one_captured_comment():
    from src.catalog.reviews import quarantine_shared_source

    text = "**Oak 12**\nNose: smoke. Palate: burnt sugar."
    row = Candidate("a", "captured-comment", "reviewer-a", "oak 12", ((0, len(text)),), {},
                    text=text, locator="snapshot:first-comment")
    different_span = replace(row, unit_id="b", reviewer="reviewer-b", sections=((0, len(text) - 4),))
    candidates = [row, different_span]
    result = quarantine_shared_source(candidates, resolve_tastings(candidates, "run"))
    assert result.tastings == ()
    assert set(result.pending.values()) == {"shared_passage_distinct_reviewers"}


def test_numbered_headings_strip_only_heading_metadata():
    from src.catalog.reviews import NUMBERED_HEADING_VERSION, recover_heading_tastings

    text = "####**REVIEW #62: Oak 12 Cask Strength** - 55.1% ABV\nNose: smoke. Finish: long."
    a = Candidate("a", "post", "reviewer", "Oak 12 Cask Strength", ((0, len(text)),), {"age": 12}, text=text)
    b = replace(a, unit_id="b", sections=((0, len(text) - 1),))
    other = replace(a, unit_id="c", label="Oak 12")
    original = resolve_tastings([a, b, other], "run")
    assert not recover_heading_tastings([a, b, other], original, "run").tastings
    result = recover_heading_tastings([a, b, other], original, "run", numbered=True)
    assert [(row.unit_ids, row.version) for row in result.tastings] == [(("a", "b"), NUMBERED_HEADING_VERSION)]
    assert "c" in result.pending


def test_annotated_heading_recovery_respects_product_strength_and_scope():
    from src.catalog.reviews import ANNOTATED_HEADING_VERSION, recover_heading_tastings

    text = "**Oak 12 Cask Strength, 55.1% ABV, $65**\nNose: smoke. Finish: long."
    sample = Candidate("a", "post", "author", "Oak 12 Cask Strength", ((0, len(text)),),
                       {"age": 12}, text=text)
    repeat = replace(sample, unit_id="b", sections=((0, len(text) - 1),))
    competing = replace(sample, unit_id="c", label="Oak 12")

    def resolve(*rows):
        return recover_heading_tastings(list(rows), resolve_tastings(list(rows), "run"), "run", annotated=True)

    recovered, = resolve(sample, repeat, competing).tastings
    assert recovered.unit_ids == ("a", "b")
    assert recovered.version == ANNOTATED_HEADING_VERSION
    divergent = resolve(sample, replace(repeat, label="Oak 12 Cask Strength - 52% ABV"), competing)
    assert all(row.version != ANNOTATED_HEADING_VERSION for row in divergent.tastings)

    unrelated = replace(sample, unit_id="d", reviewer="other", eligible_reason="unclear_attribution")
    assert not resolve(sample, repeat, competing, unrelated).tastings

    title_only = replace(sample, sections=((0, text.index("ABV")),))
    assert not resolve(title_only, replace(title_only, unit_id="b"), replace(title_only, unit_id="c", label="Oak 12")).tastings


def test_bulleted_tasting_recovery_requires_unique_complete_heading_and_compatible_evidence():
    from src.catalog.reviews import BULLET_HEADING_VERSION, recover_heading_tastings

    text = "* **Oak 12, 46%** : smoke and fruit.\n* **Ash 10** : spice and pears."
    split = text.index("* **Ash")
    oak = Candidate("a", "post", "author", "Oak 12, 46%", ((3, split),), {"abv": 46}, text=text)
    repeat = replace(oak, unit_id="b", sections=((3, split - 1),))
    other = replace(oak, unit_id="c", label="Ash 10")

    def resolve(*rows):
        return recover_heading_tastings(list(rows), resolve_tastings(list(rows), "run"), "run", bullet=True)

    recovered, = resolve(oak, repeat, other).tastings
    assert (recovered.unit_ids, recovered.version) == (("a", "b"), BULLET_HEADING_VERSION)
    assert "c" in resolve(oak, repeat, other).pending
    crossing = replace(repeat, sections=((3, len(text)),))
    assert "b" in resolve(oak, crossing, other).pending
    # Even a heading with no extraction candidate marks another tasting.
    assert "b" in resolve(oak, crossing).pending
    conflicting = replace(repeat, facts={"abv": 50})
    assert not resolve(oak, conflicting, other).tastings
    another_author = replace(oak, unit_id="d", reviewer="someone else", eligible_reason="unclear_attribution")
    assert not resolve(oak, repeat, other, another_author).tastings
