from contextlib import closing

from src.catalog.database import connect, migrate
from src.catalog.decisions import apply_decisions, preview_decisions
from src.catalog.importer import import_run
from src.catalog.lookup import lookup_expression
from src.catalog.products import Expression, ProductCatalog
from src.catalog.releases import propose_batch_releases
from src.catalog.reviews import materialize_tastings


def test_batch_proposal_requires_source_heading_and_matching_batch_claim(comparison_store, tmp_path):
    fixture = comparison_store
    with closing(connect(tmp_path / "stage.sqlite")) as db:
        migrate(db)
        import_run(db, fixture.store, fixture.archive, fixture.run_id)
        materialize_tastings(db, fixture.run_id)
        review = db.execute("""
            SELECT review_id, content_id, selected_unit_id FROM tasting_review r
            JOIN extraction_unit u ON r.selected_unit_id = u.unit_id WHERE u.product_label = 'Ash Reserve'
        """).fetchone()
        catalog = ProductCatalog(db)
        catalog.add_producer("ash", "Ash")
        catalog.add_expression(Expression("ash-reserve", "Ash Reserve"))
        catalog.add_producer_role("ash-reserve", "ash", "distiller")
        db.execute("UPDATE source_content SET text = '**Ash Reserve Batch #7**\nNose: pear' WHERE content_id = ?",
                   (review["content_id"],))
        db.execute("""
            UPDATE extraction_unit SET product_label = 'Ash Reserve Batch 7',
                sections = '[{"start":0,"end":34}]', raw_claims = json_set(raw_claims,
                '$.identities[0].facts.distillery', 'Ash', '$.identities[0].facts.expression', 'Reserve',
                '$.identities[0].facts.batch', 'Batch #7')
            WHERE unit_id = ?
        """, (review["selected_unit_id"],))
        result = propose_batch_releases(db, fixture.run_id)
        assert len(result["proposals"]) == 1
        proposal = result["proposals"][0]
        assert (proposal["expression_id"], proposal["batch"]) == ("ash-reserve", "7")
        plan = preview_decisions(db, proposal["actions"])
        assert plan["review_hashes"].keys() == {review["review_id"]}
        assert plan["changes"]
        db.execute("UPDATE source_content SET text = '**Ash Reserve Batch #8**\nNose: pear' WHERE content_id=?",
                   (review["content_id"],))
        assert propose_batch_releases(db, fixture.run_id)["proposals"] == []
        db.execute("UPDATE source_content SET text = '**Ash Reserve Batch #7**\nNose: pear' WHERE content_id=?",
                   (review["content_id"],))
        apply_decisions(db, tmp_path / "journal.json", plan, operation_id="reviewed", reviewer="Fixture",
                        reason="The source labels batch seven")
        result = lookup_expression(db, fixture.run_id, "Ash Reserve")
        assert result["reviews"][0]["release"]["batch"] == "7"
        assert result["reviews"][0]["release"]["abv"] is None
