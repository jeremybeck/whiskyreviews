from contextlib import closing
import sqlite3

import pytest

from src.catalog.database import connect, migrate
from src.catalog.importer import import_run
from src.catalog.products import Assignment, Expression, ProductCatalog, Release
from src.catalog.reviews import materialize_tastings


def test_product_ids_and_release_constraints(comparison_store, tmp_path):
    fixture = comparison_store
    with closing(connect(tmp_path / "catalog.sqlite")) as conn:
        migrate(conn)
        import_run(conn, fixture.store, fixture.archive, fixture.run_id)
        materialize_tastings(conn, fixture.run_id)
        review_id = conn.execute("SELECT review_id FROM tasting_review ORDER BY review_id LIMIT 1").fetchone()[0]
        catalog = ProductCatalog(conn)
        catalog.add_producer("p1", "Example Distillery")
        catalog.add_producer("p2", "Other Distillery")
        catalog.add_expression(Expression("e1", "Reserve", "nas", is_blend=False))
        catalog.add_expression(Expression("e2", "Reserve", "stated", 12))
        catalog.add_alias("e1", "The Reserve", "p1")
        catalog.add_alias("e2", "The Reserve", "p2")
        catalog.add_producer_role("e1", "p1", "distiller")
        catalog.add_producer_role("e1", "p1", "bottler")
        assert catalog.lookup_alias("The Reserve") == ("e1", "e2")
        assert catalog.lookup_alias(" THE   RESERVE ", "p2") == ("e2",)
        catalog.add_release(Release("r1", "e1", batch="AB", abv=42.5))
        catalog.add_attribute("e1", "country", "Canada", "fixture producer record")
        catalog.add_attribute("e1", "grain", "Rye", "fixture label")
        catalog.add_attribute("e1", "grain", "Corn", "fixture label")
        catalog.assign(Assignment(review_id, "e1", None, "fixture"))
        assert catalog.get_expression("e1").is_blend is False
        with pytest.raises(sqlite3.IntegrityError):
            catalog.assign(Assignment(review_id, "e2", "r1", "incompatible release"))
        with pytest.raises(sqlite3.IntegrityError):
            catalog.add_expression(Expression("invalid", "Conflicted", "nas", 12))
        with pytest.raises(sqlite3.IntegrityError):
            catalog.add_release(Release("invalid", "e1", abv=100.1))
        assert conn.execute("SELECT expression_id FROM review_assignment").fetchone()[0] == "e1"
