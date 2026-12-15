from contextlib import closing
from hashlib import sha256

import pytest

from src.catalog.build import build_catalog
from src.catalog.database import connect
from src.catalog.decisions import apply_decisions, preview_decisions, reverse_decision
from src.catalog.lookup import lookup_expression, lookup_provisional
from src.catalog.quality import validate_catalog


def test_full_rebuild_is_reproducible_and_preserves_previous(comparison_store, tmp_path):
    fixture = comparison_store
    output = tmp_path / "catalog.sqlite"
    args = (fixture.store, fixture.archive, fixture.run_id, output)
    first = build_catalog(*args)
    assert first["structural_checks_passed"]
    assert first["tastings"] == {"reviews": 4, "linked": 7}
    with closing(connect(output, read_only=True)) as db:
        assert validate_catalog(db, fixture.run_id)["logical_hash"] == first["logical_hash"]
    checksum = sha256(output.read_bytes()).hexdigest()
    with pytest.raises(ValueError, match="logical hash differs"):
        build_catalog(*args, baseline={"logical_hash": "invalid"})
    assert sha256(output.read_bytes()).hexdigest() == checksum
    second = build_catalog(*args, baseline=first)
    assert first == second
    assert sha256(output.with_suffix(".sqlite.previous").read_bytes()).hexdigest() == checksum


def test_interrupted_stage_does_not_publish(comparison_store, tmp_path, monkeypatch):
    fixture = comparison_store
    output = tmp_path / "catalog.sqlite"
    args = (fixture.store, fixture.archive, fixture.run_id, output)
    build_catalog(*args)
    original = output.read_bytes()

    def fail(*args, **kwargs):
        raise RuntimeError("interrupted")

    monkeypatch.setattr("src.catalog.build.materialize_sensory", fail)
    with pytest.raises(RuntimeError, match="interrupted"):
        build_catalog(*args)
    assert output.read_bytes() == original


def test_validator_rejects_unit_linked_to_another_source(comparison_store, tmp_path):
    fixture = comparison_store
    output = tmp_path / "catalog.sqlite"
    build_catalog(fixture.store, fixture.archive, fixture.run_id, output)
    with closing(connect(output)) as db:
        unit, review = db.execute("""
            SELECT d.unit_id, other.review_id
            FROM unit_disposition d
            JOIN extraction_unit u ON u.unit_id = d.unit_id
            JOIN extraction e ON e.extraction_id = u.extraction_id
            JOIN tasting_review other ON other.content_id <> e.content_id
            WHERE d.disposition = 'linked' LIMIT 1
        """).fetchone()
        db.execute("UPDATE unit_disposition SET review_id = ? WHERE run_id = ? AND unit_id = ?",
                   (review, fixture.run_id, unit))
        result = validate_catalog(db, fixture.run_id)
        assert not result["structural_checks_passed"]
        assert result["problems"]["unit_source_mismatch"] == 1


def test_concurrent_build_and_changed_archive_keep_publication(comparison_store, tmp_path, monkeypatch):
    import fcntl
    from src.catalog import build

    fixture = comparison_store
    output = tmp_path / "catalog.sqlite"
    args = (fixture.store, fixture.archive, fixture.run_id, output)
    build_catalog(*args)
    original = output.read_bytes()
    with output.with_name(output.name + ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with pytest.raises(ValueError, match="Another catalog build"):
            build_catalog(*args)
    materialize = build.materialize_sensory

    def edit_archive(conn, run_id):
        result = materialize(conn, run_id)
        with fixture.archive.open("a") as archive:
            archive.write("\n")
        return result

    monkeypatch.setattr(build, "materialize_sensory", edit_archive)
    with pytest.raises(ValueError, match="inputs changed"):
        build_catalog(*args)
    assert output.read_bytes() == original


def test_dry_run_reports_validation_without_replacing_live_database(comparison_store, tmp_path):
    fixture = comparison_store
    output = tmp_path / "catalog.sqlite"
    args = (fixture.store, fixture.archive, fixture.run_id, output)
    baseline = build_catalog(*args)
    old_stat = output.stat()
    preview = build_catalog(*args, baseline=baseline, publish=False)
    assert preview["logical_hash"] == baseline["logical_hash"]
    assert preview["structural_checks_passed"] and preview["published"] is False
    assert output.stat().st_ino == old_stat.st_ino
    assert not output.with_suffix(".sqlite.previous").exists()


def test_reviewed_tasting_duplicate_survives_rebuild_and_reversal(comparison_store, tmp_path):
    fixture = comparison_store
    duplicate = fixture.store.get("review_units", "extraction-2-1")
    duplicate["product_label"] = "Review #2: Ash Reserve"
    duplicate["source_sections"][0]["start"] -= 1
    fixture.store.put("review_units", duplicate)
    output = tmp_path / "catalog.sqlite"
    journal = tmp_path / "journal.json"
    args = (fixture.store, fixture.archive, fixture.run_id, output)
    build_catalog(*args)
    with closing(connect(output)) as db:
        ids = dict(db.execute("""
            SELECT u.product_label, r.review_id FROM tasting_review r
            JOIN extraction_unit u ON u.unit_id = r.selected_unit_id
        """))
        source, target = ids["Ash Reserve"], ids["Review #2: Ash Reserve"]
        def record(actions, operation):
            return apply_decisions(db, journal, preview_decisions(db, actions),
                                   operation_id=operation, reviewer="Fixture", reason="Verified source")

        record([
            {"kind": "add_expression", "expression_id": "ash", "display_name": "Ash Reserve"},
            {"kind": "assign", "review_id": source, "expression_id": "ash", "release_id": None, "evidence": "Fixture"},
        ], "seed")
        with pytest.raises(ValueError, match="incompatible product"):
            preview_decisions(db, [{"kind": "merge_reviews", "source_id": source, "target_id": ids["Oak 12"],
                                    "evidence": "Wrong product"}])
        outcome = record([{"kind": "merge_reviews", "source_id": source, "target_id": target,
                           "evidence": "Same tasting, nested source spans"}], "deduplicate")
        assert set(outcome["plan"]["review_hashes"]) == {source, target}

    published = build_catalog(*args, journal=journal)
    assert published["tastings"] == {"reviews": 4, "linked": 7, "redirected": 1}
    assert build_catalog(*args, journal=journal, baseline=published, publish=False)["structural_checks_passed"]
    with closing(connect(output)) as db:
        result = lookup_expression(db, fixture.run_id, "ash")
        review, = result["reviews"]
        assert review["review_id"] == target
        assert review["supporting_unit_ids"] == ["extraction-1-1", "extraction-2-1"]
        assert not lookup_provisional(db, fixture.run_id, "Ash Reserve")["reviews"]
        assert db.execute("SELECT target_id FROM review_redirect WHERE source_id = ?", (source,)).fetchone()[0] == target
        reverse_decision(db, journal, "deduplicate", operation_id="undo", reviewer="Fixture", reason="Test reversal")
    rebuilt = build_catalog(*args, journal=journal)
    assert rebuilt["tastings"]["reviews"] == 5
    with closing(connect(output, read_only=True)) as db:
        result = lookup_expression(db, fixture.run_id, "ash")
        assert [review["review_id"] for review in result["reviews"]] == [source]
