from contextlib import closing
from hashlib import sha256

import pytest

from src.catalog.build import build_catalog
from src.catalog.database import connect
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
