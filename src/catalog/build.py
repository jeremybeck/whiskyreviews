"""Build, validate and atomically publish an offline collection."""
from contextlib import closing
import fcntl
from hashlib import sha256
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from .audit import audit_run
from .database import connect, migrate
from .decisions import replay_decisions
from .importer import import_run
from .profiles import rebuild_profiles
from .quality import validate_catalog
from .ratings import RATING_RULE_VERSION, materialize_ratings
from .reviews import (ANNOTATED_HEADING_VERSION, BULLET_HEADING_VERSION, HEADING_MATCHING_VERSION, MATCHING_VERSION,
                      NUMBERED_HEADING_VERSION, materialize_tastings)
from .sensory import materialize_sensory


def _file_hash(path):
    if path is None or not path.exists():
        return None
    with path.open("rb") as handle:
        return sha256_file(handle)


def sha256_file(handle):
    hasher = sha256()
    for block in iter(lambda: handle.read(1024 * 1024), b""):
        hasher.update(block)
    return hasher.hexdigest()


def _flush(path):
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _publish(staging, output, backup_staging):
    if output.exists():
        # The build uses SQLite's default rollback journal. Refuse to copy a
        # destination with external WAL pages or an interrupted writer.
        sidecars = [output.with_name(output.name + suffix) for suffix in ("-wal", "-shm", "-journal")]
        if any(path.exists() for path in sidecars):
            raise ValueError("Published database has an active SQLite sidecar")
        shutil.copyfile(output, backup_staging)
        _flush(backup_staging)
        os.replace(backup_staging, output.with_name(output.name + ".previous"))
    _flush(staging)
    os.replace(staging, output)
    _flush(output.parent)


def build_catalog(store, archive: Path, run_id: str, output: Path, *, journal: Path | None = None,
                  labels: dict | None = None, baseline: dict | None = None, publish: bool = True) -> dict:
    """Rebuild from fixed input snapshots. Preserve the previous DB on failure."""
    output = output.resolve()
    if output.is_relative_to(store.root.resolve()) or output in {archive.resolve(), journal.resolve() if journal else None}:
        raise ValueError("Catalog output must be separate from the inputs")
    with output.with_name(output.name + ".lock").open("a", encoding="utf-8") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise ValueError("Another catalog build is in progress") from exc
        with TemporaryDirectory(prefix=".catalog-build-", dir=output.parent) as directory:
            staging = Path(directory) / "stage.sqlite"
            archive_hash = _file_hash(archive)
            journal_hash = _file_hash(journal)
            initial = audit_run(store, run_id)
            with closing(connect(staging)) as conn:
                migrate(conn)
                imported = import_run(conn, store, archive, run_id, audit=initial)
                tastings = materialize_tastings(conn, run_id)
                decisions = replay_decisions(conn, journal) if journal else 0
                ratings = materialize_ratings(conn, run_id)
                sensory = materialize_sensory(conn, run_id)
                profiles = rebuild_profiles(conn, run_id)
                quality = validate_catalog(conn, run_id, labels=labels)
                active_reviews = quality["coverage"]["resolved_tastings"]
                if tastings["reviews"] != active_reviews:
                    tastings["redirected"] = tastings["reviews"] - active_reviews
                tastings["reviews"] = active_reviews
                sqlite_schema_version = conn.execute("PRAGMA user_version").fetchone()[0]
                if not quality["structural_checks_passed"]:
                    raise ValueError(f"Catalog integrity check failed {quality['problems']}")
                if baseline and quality["logical_hash"] != baseline["logical_hash"]:
                    raise ValueError("Catalog logical hash differs from the supplied baseline")
            if (initial["collection_hashes"] != audit_run(store, run_id)["collection_hashes"]
                    or archive_hash != _file_hash(archive) or journal_hash != _file_hash(journal)):
                raise ValueError("Catalog inputs changed during rebuild")
            if publish:
                _publish(staging, output, Path(directory) / "previous.sqlite")
            return quality | {
                "published": publish, "sqlite_schema_version": sqlite_schema_version,
                "extraction_schema_version": initial["schema_version"], "ontology_version": initial["ontology_version"],
                "rating_rule_version": RATING_RULE_VERSION,
                "tasting_matching_versions": [MATCHING_VERSION, HEADING_MATCHING_VERSION, NUMBERED_HEADING_VERSION,
                                              ANNOTATED_HEADING_VERSION, BULLET_HEADING_VERSION],
                "source_collections": initial["collection_hashes"], "archive_hash": archive_hash,
                "journal_hash": journal_hash, "import_counts": imported.counts, "import_rejects": imported.rejects,
                "tastings": tastings, "decision_batches": decisions, "ratings": ratings,
                "sensory": sensory, "profiles": profiles,
            }
