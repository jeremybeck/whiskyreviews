"""SQLite connections, transactions and ordered catalog migrations."""
from contextlib import contextmanager
from pathlib import Path
import sqlite3
from collections.abc import Iterator

MIGRATIONS = tuple(Path(__file__).with_name(name) for name in ("schema_v1.sql", "schema_v2.sql", "schema_v3.sql", "schema_v4.sql", "schema_v5.sql", "schema_v6.sql", "schema_v7.sql", "schema_v8.sql"))


def connect(path: Path, *, read_only: bool = False) -> sqlite3.Connection:
    database = path.resolve().as_uri() + "?mode=ro" if read_only else str(path)
    connection = sqlite3.connect(database, uri=read_only, isolation_level=None)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


@contextmanager
def transaction(connection: sqlite3.Connection) -> Iterator[None]:
    connection.execute("BEGIN IMMEDIATE")
    try:
        yield
        connection.commit()
    except BaseException:
        connection.rollback()
        raise


def _statements(script: str) -> Iterator[str]:
    pending = ""
    for line in script.splitlines(keepends=True):
        pending += line
        if sqlite3.complete_statement(pending):
            yield pending
            pending = ""
    if pending.strip():
        raise ValueError("Incomplete SQL migration")


def migrate(connection: sqlite3.Connection) -> None:
    with transaction(connection):
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        if version > len(MIGRATIONS):
            raise ValueError(f"Unsupported catalog schema version {version}")
        for number, path in enumerate(MIGRATIONS[version:], version + 1):
            for statement in _statements(path.read_text(encoding="utf-8")):
                connection.execute(statement)
            connection.execute(f"PRAGMA user_version = {number}")
