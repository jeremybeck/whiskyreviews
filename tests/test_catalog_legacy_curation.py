from contextlib import closing

from src.catalog.database import connect, migrate
from src.catalog.decisions import preview_decisions
from src.catalog.importer import import_run
from src.catalog.legacy_curation import preview_legacy_expansion, select_legacy_actions
from src.catalog.lookup import lookup_provisional
from src.catalog.products import Assignment, Expression, ProductCatalog
from src.catalog.reviews import materialize_tastings


def test_legacy_expansion_requires_canonical_and_source_agreement(comparison_store, tmp_path):
    fixture = comparison_store
    with closing(connect(tmp_path / "stage.sqlite")) as db:
        migrate(db)
        import_run(db, fixture.store, fixture.archive, fixture.run_id)
        materialize_tastings(db, fixture.run_id)
        review = db.execute("""
            SELECT r.content_id, r.selected_unit_id FROM tasting_review r
            JOIN extraction_unit u ON u.unit_id = r.selected_unit_id WHERE u.product_label = 'Ash Reserve'
        """).fetchone()
        db.execute("UPDATE source_content SET text = '**Ash Reserve**\nNose: pear' WHERE content_id = ?",
                   (review["content_id"],))
        db.execute("""
            UPDATE extraction_unit SET sections = '[{"start":0,"end":24}]',
               raw_claims = json_set(raw_claims, '$.identities[0].status', 'resolved',
               '$.identities[0].whiskey_id', 'legacy-ash', '$.identities[0].facts.distillery', 'Ash',
               '$.identities[0].facts.expression', 'Reserve')
            WHERE unit_id = ?
        """, (review["selected_unit_id"],))
        facts = {"distillery": "Ash", "expression": "Reserve"}
        legacy = [{"whiskey_id": "legacy-ash", "facts": facts}]
        preview = preview_legacy_expansion(db, fixture.run_id, legacy)
        assert preview["groups"][0]["normalized_label"] == "ash reserve"
        actions = select_legacy_actions(preview, ["ash reserve"])
        assert preview_decisions(db, actions)["review_hashes"]
        wrong = [{"whiskey_id": "legacy-ash", "facts": {**facts, "batch": "2"}}]
        assert not preview_legacy_expansion(db, fixture.run_id, wrong)["groups"]
        db.execute("UPDATE source_content SET text = 'Not as good as Ash Reserve' WHERE content_id = ?",
                   (review["content_id"],))
        assert not preview_legacy_expansion(db, fixture.run_id, legacy)["groups"]


def test_provisional_lookup_excludes_approved_reviews(comparison_store, tmp_path):
    fixture = comparison_store
    with closing(connect(tmp_path / "stage.sqlite")) as db:
        migrate(db)
        import_run(db, fixture.store, fixture.archive, fixture.run_id)
        materialize_tastings(db, fixture.run_id)
        result = lookup_provisional(db, fixture.run_id, "ash reserve")
        assert result["status"] == "provisional"
        review = result["reviews"][0]
        assert review["extracted_identity"]["facts"]["whiskey_name"] == "Ash Reserve"
        catalog = ProductCatalog(db)
        catalog.add_expression(Expression("ash-reserve", "Ash Reserve"))
        catalog.assign(Assignment(review["review_id"], "ash-reserve", None, "fixture"))
        assert lookup_provisional(db, fixture.run_id, "ash reserve")["reviews"] == []


def test_ordinary_maturation_descriptions_are_not_cask_identifiers():
    from src.catalog.legacy_curation import _product_keys

    identity = {"distillery": "Oak", "expression": "12", "age": 12}
    assert _product_keys({**identity, "cask": "first-fill ex-bourbon hogshead"}) == ("oak", "oak 12")
    assert _product_keys({**identity, "cask": "refill hogshead #3129"}) is None
    assert _product_keys({**identity, "cask": "Cask No. 3129"}) is None
    assert _product_keys({**identity, "cask": "3129"}) is None
    assert _product_keys({**identity, "bottling_year": 2016}) is None
