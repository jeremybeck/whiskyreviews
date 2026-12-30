from contextlib import closing

import pytest

from src.catalog.database import connect, migrate
from src.catalog.importer import import_run


def test_catalog_import_preserves_comparison_inputs(comparison_store, tmp_path):
    fixture = comparison_store
    with closing(connect(tmp_path / "catalog.sqlite")) as conn:
        migrate(conn)
        first = import_run(conn, fixture.store, fixture.archive, fixture.run_id)
        assert first.counts == {"items": 3, "extractions": 3, "units": 7, "evidence": 7, "archive_rows": 3}
        assert first.rejects == {"incompatible_evidence": 1}
        assert conn.execute("SELECT count(*) FROM source_content").fetchone()[0] == 2
        assert [row[0] for row in conn.execute("SELECT raw_score FROM archive_record ORDER BY archive_id")] == [
            "87.5", "91", "0",
        ]
        snapshot = list(conn.iterdump())
        assert import_run(conn, fixture.store, fixture.archive, fixture.run_id) == first
        assert list(conn.iterdump()) == snapshot
        assert list(conn.execute("PRAGMA foreign_key_check")) == []


def test_catalog_import_rolls_back_conflicting_archive_uuid(comparison_store, tmp_path):
    fixture = comparison_store
    original = fixture.archive.read_text()
    fixture.archive.write_text(original + original.splitlines()[1].replace("87.5", "99") + "\n")
    with closing(connect(tmp_path / "catalog.sqlite")) as conn:
        migrate(conn)
        with pytest.raises(ValueError, match="Conflicting immutable record"):
            import_run(conn, fixture.store, fixture.archive, fixture.run_id)
        assert conn.execute("SELECT count(*) FROM extraction_run").fetchone()[0] == 0


def test_archive_crosswalk_survives_different_uuid_namespaces(comparison_store, tmp_path):
    fixture = comparison_store
    original = fixture.archive.read_text()
    fixture.archive.write_text(original.replace("archive-2", "historical-2"))
    with closing(connect(tmp_path / "catalog.sqlite")) as conn:
        migrate(conn)
        import_run(conn, fixture.store, fixture.archive, fixture.run_id)
        match = conn.execute("""
            SELECT source_record_id, link_method, content_id FROM archive_record
            WHERE archive_id = 'historical-2'
        """).fetchone()
        assert tuple(match)[:2] == ("archive-2", "unique_post_reviewer_product")
        assert match["content_id"] is not None


def test_first_comment_snapshot_keeps_unverified_external_comment_separate(comparison_store, tmp_path):
    fixture = comparison_store
    submission = fixture.store.get("submissions", "archive-3")
    fixture.store.put("submissions", {**submission, "permalink": submission["permalink"].removesuffix("comment1/")})
    with closing(connect(tmp_path / "catalog.sqlite")) as conn:
        migrate(conn)
        result = import_run(conn, fixture.store, fixture.archive, fixture.run_id)
        assert result.rejects["missing_external_comment_id"] == 1
        assert result.rejects["ambiguous_comment"] == 1
        assert conn.execute("SELECT count(*) FROM source_content WHERE locator = 'snapshot:first-comment'").fetchone()[0] == 1
        row = conn.execute("SELECT content_id, source_record_id FROM archive_record WHERE archive_id = 'archive-3'").fetchone()
        assert tuple(row) == (None, "archive-3")
