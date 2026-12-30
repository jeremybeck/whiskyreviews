from contextlib import closing

from src.catalog.database import connect, migrate
from src.catalog.importer import import_run
from src.catalog.pending import pending_tastings
from src.catalog.reviews import materialize_tastings


def test_pending_queue_preserves_evidence_without_changing_resolution(comparison_store, tmp_path):
    fixture = comparison_store
    path = tmp_path / "stage.sqlite"
    with closing(connect(path)) as db:
        migrate(db)
        import_run(db, fixture.store, fixture.archive, fixture.run_id)
        db.execute("UPDATE extraction_unit SET attribution = 'needs_review' WHERE unit_id = 'extraction-3-0'")
        materialize_tastings(db, fixture.run_id)
    before = path.read_bytes()
    with closing(connect(path, read_only=True)) as db:
        report = pending_tastings(db, fixture.run_id)
    assert report["group_count"] == 1
    assert report["reason_counts"] == {"unclear_attribution": 1}
    unit = report["groups"][0]["pending_units"][0]
    assert unit["unit_id"] == "extraction-3-0"
    assert unit["section_previews"] == ["Oak 12: mint."]
    assert path.read_bytes() == before
