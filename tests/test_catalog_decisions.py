from contextlib import closing
import json
import sqlite3

import pytest

from src.catalog import decisions
from src.catalog.database import connect, migrate


def _record(conn, path, actions, operation_id):
    plan = decisions.preview_decisions(conn, actions)
    return decisions.apply_decisions(conn, path, plan, operation_id=operation_id,
                                     reviewer="Fixture", reason="Reviewed source")


def test_catalog_decisions_survive_rebuild_and_merge_rollback(tmp_path):
    history = tmp_path / "journal.json"
    with closing(connect(tmp_path / "first.sqlite")) as db, closing(connect(tmp_path / "second.sqlite")) as rebuilt:
        migrate(db)
        migrate(rebuilt)
        report = _record(db, history, [
            {"kind": "add_expression", "expression_id": "a", "display_name": "Reserve"},
            {"kind": "add_expression", "expression_id": "b", "display_name": "Oak Reserve"},
            {"kind": "add_release", "release_id": "r", "expression_id": "a", "batch": "11"},
            {"kind": "link_legacy", "whiskey_id": "legacy", "expression_id": "a", "release_id": "r"},
        ], "seed")
        assert decisions.apply_decisions(db, history, report["plan"], operation_id="seed",
                                         reviewer="Fixture", reason="Reviewed source") == report
        _record(db, history, [{"kind": "merge", "source_id": "a", "target_id": "b"}], "merge")
        assert db.execute("SELECT expression_id FROM whiskey_release").fetchone()[0] == "b"
        assert db.execute("SELECT expression_id FROM legacy_whiskey_crosswalk").fetchone()[0] == "b"
        assert decisions.replay_decisions(rebuilt, history) == 2
        assert decisions.replay_decisions(rebuilt, history) == 0
        with pytest.raises(ValueError, match="Reverse later"):
            decisions.reverse_decision(db, history, "seed", operation_id="invalid", reviewer="Fixture", reason="Test")
        decisions.reverse_decision(db, history, "merge", operation_id="undo", reviewer="Fixture", reason="Test")
        assert decisions.replay_decisions(rebuilt, history) == 1
        assert db.execute("SELECT expression_id FROM whiskey_release").fetchone()[0] == "a"
        assert rebuilt.execute("SELECT expression_id FROM whiskey_release").fetchone()[0] == "a"
        assert not db.execute("SELECT * FROM expression_redirect").fetchall()
        assert list(db.iterdump()) == list(rebuilt.iterdump())


def test_declines_stale_preview_and_invalid_transaction(tmp_path):
    history = tmp_path / "journal.json"
    with closing(connect(tmp_path / "test.sqlite")) as db:
        migrate(db)
        actions = [{"kind": "add_expression", "expression_id": "a", "display_name": "Reserve"}]
        preview = decisions.preview_decisions(db, actions)
        with pytest.raises(sqlite3.IntegrityError):
            decisions.preview_decisions(db, actions + actions)
        assert not db.execute("SELECT * FROM expression").fetchall()
        _record(db, history, [{"kind": "add_expression", "expression_id": "b", "display_name": "Oak"}], "other")
        with pytest.raises(ValueError, match="stale"):
            decisions.apply_decisions(db, history, preview, operation_id="old", reviewer="Fixture", reason="Test")
        assert len(json.loads(history.read_text())["entries"]) == 1


def test_replay_recovers_when_db_commit_did_not_happen(tmp_path, monkeypatch):
    history = tmp_path / "journal.json"
    with closing(connect(tmp_path / "test.sqlite")) as db:
        migrate(db)
        persist = decisions._persist

        def simulate_interruption(path, entries):
            persist(path, entries)
            raise RuntimeError("interrupted before SQLite commit")

        monkeypatch.setattr(decisions, "_persist", simulate_interruption)
        with pytest.raises(RuntimeError, match="interrupted"):
            _record(db, history, [{"kind": "add_expression", "expression_id": "a", "display_name": "Reserve"}], "one")
        assert not db.execute("SELECT * FROM expression").fetchall()
        assert decisions.replay_decisions(db, history) == 1
        assert db.execute("SELECT expression_id FROM expression").fetchone()[0] == "a"


def test_merge_rejects_conflicting_release_facts(tmp_path):
    history = tmp_path / "journal.json"
    with closing(connect(tmp_path / "test.sqlite")) as db:
        migrate(db)
        _record(db, history, [
            {"kind": "add_expression", "expression_id": "a", "display_name": "Reserve"},
            {"kind": "add_expression", "expression_id": "b", "display_name": "Oak Reserve"},
            {"kind": "add_release", "release_id": "r1", "expression_id": "a", "batch": "11", "abv": 45},
            {"kind": "add_release", "release_id": "r2", "expression_id": "b", "batch": "11", "abv": 49},
        ], "seed")
        with pytest.raises(ValueError, match="conflicting facts"):
            decisions.preview_decisions(db, [{"kind": "merge", "source_id": "a", "target_id": "b"}])
        assert db.execute("SELECT count(*) FROM expression_redirect").fetchone()[0] == 0
        assert [tuple(row) for row in db.execute(
            "SELECT release_id, expression_id FROM whiskey_release ORDER BY release_id"
        )] == [("r1", "a"), ("r2", "b")]
