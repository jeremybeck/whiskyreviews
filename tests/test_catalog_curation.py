from contextlib import closing

from src.catalog.curation import CoreExpression, propose_core_actions
from src.catalog.database import connect, migrate
from src.catalog.importer import import_run
from src.catalog.reviews import materialize_tastings


def test_core_assignment_requires_claim_and_source_agreement(comparison_store, tmp_path):
    fixture = comparison_store
    with closing(connect(tmp_path / "stage.sqlite")) as db:
        migrate(db)
        import_run(db, fixture.store, fixture.archive, fixture.run_id)
        materialize_tastings(db, fixture.run_id)
        rules = [CoreExpression("oak-12", "Oak", "Oak 12", "12", 12)]
        report = propose_core_actions(db, fixture.run_id, rules)
        assert [action["kind"] for action in report["catalog_actions"]] == [
            "add_producer", "add_expression", "add_producer_role",
        ]
        # The fixture labels are not backed by extracted distiller and age.
        assert report["assignment_actions"] == []
        db.execute("""
            UPDATE extraction_unit SET raw_claims = json_set(raw_claims,
                '$.identities[0].facts.distillery', 'Oak',
                '$.identities[0].facts.expression', '12',
                '$.identities[0].facts.age', 12)
            WHERE product_label = 'Oak 12'
        """)
        approved = propose_core_actions(db, fixture.run_id, rules)["assignment_actions"]
        assert len(approved) == 3
        assert all(action["release_id"] is None and "review span" in action["evidence"] for action in approved)
        assert not db.execute("SELECT * FROM expression").fetchall()


def test_legacy_crosswalk_requires_multiple_distinct_consistent_assignments(comparison_store, tmp_path):
    from src.catalog.curation import preview_legacy_crosswalk
    from src.catalog.products import Assignment, Expression, ProductCatalog

    fixture = comparison_store
    with closing(connect(tmp_path / "stage.sqlite")) as db:
        migrate(db)
        import_run(db, fixture.store, fixture.archive, fixture.run_id)
        materialize_tastings(db, fixture.run_id)
        catalog = ProductCatalog(db)
        catalog.add_expression(Expression("oak", "Oak 12", "stated", 12))
        catalog.add_expression(Expression("ash", "Ash Reserve"))
        db.execute("""
            UPDATE extraction_unit SET raw_claims = json_set(raw_claims, '$.identities[0].status', 'resolved',
                '$.identities[0].whiskey_id', product_label)
        """)
        rows = db.execute("""
            SELECT r.review_id, u.product_label
            FROM tasting_review r JOIN extraction_unit u ON u.unit_id = r.selected_unit_id
            ORDER BY r.review_id
        """).fetchall()
        for row in rows:
            catalog.assign(Assignment(row["review_id"], "oak" if row["product_label"] == "Oak 12" else "ash",
                                      None, "fixture"))
        result = preview_legacy_crosswalk(db, fixture.run_id)
        assert [p["action"]["expression_id"] for p in result["proposals"]] == ["oak"]
        assert [p["reason"] for p in result["pending"]] == ["single_review_support"]
        oak_review = next(row["review_id"] for row in rows if row["product_label"] == "Oak 12")
        catalog.assign(Assignment(oak_review, "ash", None, "conflicting assignment fixture"))
        result = preview_legacy_crosswalk(db, fixture.run_id)
        assert not result["proposals"]
        assert {p["reason"] for p in result["pending"]} == {
            "single_review_support", "conflicting_expression_assignments",
        }


def test_legacy_verification_checks_archived_identity_and_leaves_release_unset(comparison_store, tmp_path):
    from src.catalog.curation import verify_legacy_crosswalk
    from src.catalog.products import Assignment, Expression, ProductCatalog

    fixture = comparison_store
    with closing(connect(tmp_path / "stage.sqlite")) as db:
        migrate(db)
        import_run(db, fixture.store, fixture.archive, fixture.run_id)
        materialize_tastings(db, fixture.run_id)
        catalog = ProductCatalog(db)
        catalog.add_producer("oak", "Oak")
        catalog.add_expression(Expression("oak-12", "Oak 12", "stated", 12))
        catalog.add_producer_role("oak-12", "oak", "distiller")
        db.execute("""
            UPDATE extraction_unit SET raw_claims = json_set(raw_claims, '$.identities[0].status', 'resolved',
                '$.identities[0].whiskey_id', 'legacy-oak')
            WHERE product_label = 'Oak 12'
        """)
        for row in db.execute("""
            SELECT r.review_id FROM tasting_review r
            JOIN extraction_unit u ON u.unit_id = r.selected_unit_id WHERE u.product_label = 'Oak 12'
        """):
            catalog.assign(Assignment(row["review_id"], "oak-12", None, "source review fixture"))
        facts = {"whiskey_name": "Oak", "distillery": "Oak", "expression": "12 years", "age": 12, "cask": "123"}
        result = verify_legacy_crosswalk(db, fixture.run_id, [{"whiskey_id": "legacy-oak", "facts": facts}])
        assert result["verified"][0]["action"] == {
            "kind": "link_legacy", "whiskey_id": "legacy-oak", "expression_id": "oak-12", "release_id": None,
        }
        result = verify_legacy_crosswalk(db, fixture.run_id,
                                        [{"whiskey_id": "legacy-oak", "facts": {**facts, "distillery": "Other"}}])
        assert result["verified"] == []
        assert result["pending"][0]["reason"] == "legacy_catalog_facts_conflict"


def test_unknown_distiller_requires_direct_source_and_does_not_invent_producer(comparison_store, tmp_path):
    fixture = comparison_store
    with closing(connect(tmp_path / "stage.sqlite")) as db:
        migrate(db)
        import_run(db, fixture.store, fixture.archive, fixture.run_id)
        materialize_tastings(db, fixture.run_id)
        db.execute("""
            UPDATE extraction_unit SET raw_claims = json_set(raw_claims, '$.identities[0].facts.expression', '12',
                '$.identities[0].facts.age', 12) WHERE product_label = 'Oak 12'
        """)
        report = propose_core_actions(db, fixture.run_id, [CoreExpression("oak-12", None, "Oak 12", "12", 12)])
        assert [a["kind"] for a in report["catalog_actions"]] == ["add_expression"]
        assert all("review span" in row["evidence"] for row in report["assignment_actions"])
        assert len(report["assignment_actions"]) == 3


def test_exact_heading_is_required_to_assign_an_existing_expression(comparison_store, tmp_path):
    from src.catalog.curation import discover_heading_expressions, propose_heading_assignments
    from src.catalog.products import Expression, ProductCatalog

    fixture = comparison_store
    with closing(connect(tmp_path / "stage.sqlite")) as db:
        migrate(db)
        import_run(db, fixture.store, fixture.archive, fixture.run_id)
        materialize_tastings(db, fixture.run_id)
        row = db.execute("""
            SELECT r.content_id, r.selected_unit_id, r.review_id
            FROM tasting_review r JOIN extraction_unit u ON u.unit_id = r.selected_unit_id
            WHERE u.product_label = 'Ash Reserve'
        """).fetchone()
        db.execute("UPDATE source_content SET text = '**Ash Reserve**\nNose: pear' WHERE content_id = ?",
                   (row["content_id"],))
        db.execute("""
            UPDATE extraction_unit
            SET sections = '[{"start":0,"end":25}]',
                raw_claims = json_set(raw_claims, '$.identities[0].facts.distillery', 'Ash',
                    '$.identities[0].facts.expression', 'Reserve')
            WHERE unit_id = ?
        """, (row["selected_unit_id"],))
        discovery = discover_heading_expressions(db, fixture.run_id)
        assert discovery["groups"][0]["normalized_label"] == "ash reserve"
        assert discovery["groups"][0]["distinct_posts"] == 1
        catalog = ProductCatalog(db)
        catalog.add_producer("ash", "Ash")
        catalog.add_expression(Expression("ash-reserve", "Ash Reserve"))
        catalog.add_producer_role("ash-reserve", "ash", "distiller")
        report = propose_heading_assignments(db, fixture.run_id)
        assert [proposal["action"]["review_id"] for proposal in report["proposals"]] == [row["review_id"]]
        db.execute("UPDATE source_content SET text = 'This reminds me of Ash Reserve' WHERE content_id = ?",
                   (row["content_id"],))
        report = propose_heading_assignments(db, fixture.run_id)
        assert not report["proposals"]
        assert report["pending"][0]["reason"] == "no_unique_product_heading"
