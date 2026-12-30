from contextlib import closing
import sqlite3

import pytest

from src.catalog import database


def test_catalog_migrations_and_provenance(tmp_path):
    path = tmp_path / "collection.sqlite"
    with closing(database.connect(path)) as conn:
        database.migrate(conn)
        conn.execute("INSERT INTO source_post VALUES ('p', 'reddit', 'post', NULL, NULL)")
        for content_id, locator, revision in [("a", "body", "1"), ("b", "body", "2"), ("c", "comment/1", "1")]:
            conn.execute("INSERT INTO source_content VALUES (?, 'p', ?, ?, NULL, NULL, 'text')",
                         (content_id, locator, revision))
        for archive_id in ("row1", "row2"):
            conn.execute("INSERT INTO archive_record (archive_id, content_id, raw_record) VALUES (?, 'a', '{}')",
                         (archive_id,))
        database.migrate(conn)
        assert conn.execute("SELECT count(*) FROM source_content").fetchone()[0] == 3
        assert conn.execute("SELECT count(*) FROM archive_record").fetchone()[0] == 2
        assert not conn.execute("PRAGMA foreign_key_check").fetchall()
    with closing(database.connect(path)) as conn:
        with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
            conn.execute("INSERT INTO source_post VALUES ('q', 'reddit', 'post', NULL, NULL)")
        with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
            conn.execute("INSERT INTO extraction_unit VALUES ('u', 'missing', 0, 'A', 'clear', '[]', '{}')")


def test_schema_version_rolls_back_with_ddl(tmp_path, monkeypatch):
    broken = tmp_path / "broken.sql"
    broken.write_text("CREATE TABLE extra (id TEXT);\nINVALID SQL;\n")
    with closing(database.connect(tmp_path / "database.sqlite")) as conn:
        monkeypatch.setattr(database, "MIGRATIONS", (*database.MIGRATIONS, broken))
        with pytest.raises(sqlite3.OperationalError):
            database.migrate(conn)
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 0
        assert not conn.execute("SELECT name FROM sqlite_master").fetchall()
        conn.execute("PRAGMA user_version = 99")
        with pytest.raises(ValueError, match="Unsupported catalog schema"):
            database.migrate(conn)
