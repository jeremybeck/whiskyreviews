from contextlib import closing
import json

from src.catalog.archive_curation import preview_archive_assignments
from src.catalog.database import connect, migrate
from src.catalog.importer import import_run
from src.catalog.products import Expression, ProductCatalog
from src.catalog.ratings import materialize_ratings
from src.catalog.reviews import materialize_tastings


def test_archive_curation_requires_local_product_anchor_and_matching_record(comparison_store, tmp_path):
    fixture = comparison_store
    with closing(connect(tmp_path / "catalog.sqlite")) as db:
        migrate(db)
        import_run(db, fixture.store, fixture.archive, fixture.run_id)
        materialize_tastings(db, fixture.run_id)
        materialize_ratings(db, fixture.run_id)
        ash = db.execute("""
            SELECT r.content_id, r.selected_unit_id FROM tasting_review r
            JOIN extraction_unit u ON u.unit_id = r.selected_unit_id WHERE u.product_label = 'Ash Reserve'
        """).fetchone()
        text = "\n\n**Ash Reserve**\nNose: pear."
        db.execute("UPDATE source_content SET text = ? WHERE content_id = ?", (text, ash["content_id"]))
        db.execute("UPDATE extraction_unit SET sections = ? WHERE unit_id = ?",
                   (json.dumps([{"start": 0, "end": len(text)}]), ash["selected_unit_id"]))

        draft = preview_archive_assignments(db, fixture.run_id)
        assert draft["assignments"] == []
        assert draft["discovery"][0]["normalized_label"] == "ash reserve"
        catalog = ProductCatalog(db)
        catalog.add_expression(Expression("ash-reserve", "Ash Reserve"))
        proposal = preview_archive_assignments(db, fixture.run_id)["assignments"][0]["reviews"][0]
        assert proposal["action"]["expression_id"] == "ash-reserve"
        assert proposal["action"]["release_id"] is None
        assert proposal["archive_id"] == "archive-2"
        assert proposal["source_offset"] == text.index("Ash Reserve")
        assert db.execute("SELECT count(*) FROM review_assignment").fetchone()[0] == 0

        labelled = "**Ash Reserve, 46% ABV**\n\n**Price:** $63\n\n**Nose:** pear."
        for intervening, accepted in (("", True), ("**Oak 12**\n\n", False),
                                     ("The other sample was rather bitter.\n\n", False)):
            excerpt = labelled.replace("**Nose:**", intervening + "**Nose:**")
            db.execute("UPDATE source_content SET text = ? WHERE content_id = ?", (excerpt, ash["content_id"]))
            db.execute("UPDATE extraction_unit SET sections = ? WHERE unit_id = ?", (
                json.dumps([{"start": excerpt.index("**Nose:**"), "end": len(excerpt)}]), ash["selected_unit_id"],
            ))
            proposals = preview_archive_assignments(db, fixture.run_id)["assignments"]
            assert bool(proposals) is accepted
            if accepted:
                assert proposals[0]["reviews"][0]["anchor_method"] == "adjacent_heading"

        db.execute("UPDATE source_content SET text = ? WHERE content_id = ?", (labelled, ash["content_id"]))
        db.execute("""
            UPDATE extraction_unit SET sections = ?, raw_claims = json_set(raw_claims, '$.identities[0].facts.abv', 52)
            WHERE unit_id = ?
        """, (json.dumps([{"start": labelled.index("**Nose:**"), "end": len(labelled)}]), ash["selected_unit_id"]))
        assert not preview_archive_assignments(db, fixture.run_id)["assignments"]
        db.execute("UPDATE extraction_unit SET raw_claims = json_remove(raw_claims, '$.identities[0].facts.abv') WHERE unit_id = ?",
                   (ash["selected_unit_id"],))

        db.execute("UPDATE source_content SET text = 'Nose: pear. Better than Ash Reserve.' WHERE content_id = ?",
                   (ash["content_id"],))
        db.execute("UPDATE extraction_unit SET sections = ? WHERE unit_id = ?",
                   (json.dumps([{"start": 0, "end": len(text)}]), ash["selected_unit_id"]))
        assert not preview_archive_assignments(db, fixture.run_id)["assignments"]
        db.execute("UPDATE source_content SET text = ? WHERE content_id = ?", (text, ash["content_id"]))
        db.execute("UPDATE archive_record SET reviewer = 'other' WHERE archive_id = 'archive-2'")
        assert not preview_archive_assignments(db, fixture.run_id)["assignments"]
        db.execute("UPDATE archive_record SET reviewer = 'fixture-reviewer' WHERE archive_id = 'archive-2'")
        db.execute("""
            UPDATE extraction_unit SET raw_claims = json_set(raw_claims, '$.identities[0].facts.batch', '42')
            WHERE unit_id = ?
        """, (ash["selected_unit_id"],))
        assert not preview_archive_assignments(db, fixture.run_id)["assignments"]
        report = preview_archive_assignments(db, fixture.run_id, include_batch_leads=True)
        assert not report["assignments"]
        lead, = report["batch_leads"][0]["reviews"]
        assert lead["candidate_expression_id"] == "ash-reserve"
        assert lead["identity_facts"]["batch"] == "42"
        assert "action" not in lead
        db.execute("""
            UPDATE extraction_unit SET raw_claims = json_set(raw_claims, '$.identities[0].facts.bottler', 'Other')
            WHERE unit_id = ?
        """, (ash["selected_unit_id"],))
        assert not preview_archive_assignments(db, fixture.run_id, include_batch_leads=True)["batch_leads"]
