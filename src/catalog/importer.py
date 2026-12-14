"""Stage archived reviews and extraction records without resolving tastings."""
from collections import Counter, defaultdict
import csv
from dataclasses import dataclass
from pathlib import Path
import re
import sqlite3
from urllib.parse import urlsplit

from ..corpus_pipeline import source_digest
from ..durable_identity import digest
from ..local_store import LocalStore, serialize
from ..multi_review_models import ReviewUnit
from ..shadow_pipeline import source_from_submission
from .audit import audit_run
from .database import transaction

_REDDIT_PATH = re.compile(r"/(?:r/[^/]+/)?comments/([a-z0-9]+)(?:/[^/]+(?:/([a-z0-9]+))?)?/?$", re.I)


@dataclass(frozen=True)
class ImportResult:
    counts: dict[str, int]
    rejects: dict[str, int]


def _json(value) -> str:
    return serialize(value).decode("utf-8").rstrip("\n")


def _permalink(value: str) -> tuple[str, str | None] | None:
    try:
        parts = urlsplit(value)
        if parts.netloc and parts.hostname not in {"reddit.com", "www.reddit.com", "old.reddit.com", "np.reddit.com"}:
            return None
        match = _REDDIT_PATH.fullmatch(parts.path)
    except ValueError:
        return None
    if match:
        return match[1].lower(), match[2].lower() if match[2] else None
    return None


def _archive_key(post_id: str, author: str | None, product: str | None) -> tuple[str, str, str]:
    return post_id, " ".join((author or "").casefold().split()), " ".join((product or "").casefold().split())


def _archive_key_for_row(row: dict) -> tuple[str, str, str] | None:
    parsed = _permalink(row.get("Link To Reddit Review") or "")
    if parsed is None:
        return None
    key = _archive_key(parsed[0], row.get("Reviewer's Reddit Username"), row.get("Whisky Name"))
    return key if all(key) else None


def _store(conn: sqlite3.Connection, table: str, row: dict, key: tuple[str, ...]) -> None:
    # Table and column names come from the fixed mappings in this module.
    columns = ", ".join(row)
    placeholders = ", ".join("?" for _ in row)
    conflict = ", ".join(key)
    cursor = conn.execute(
        f"INSERT INTO {table} ({columns}) VALUES ({placeholders}) ON CONFLICT ({conflict}) DO NOTHING",
        tuple(row.values()),
    )
    if cursor.rowcount:
        return
    where = " AND ".join(f"{name} = ?" for name in key)
    existing = conn.execute(f"SELECT {columns} FROM {table} WHERE {where}", tuple(row[k] for k in key)).fetchone()
    if existing is None or tuple(existing) != tuple(row.values()):
        raise ValueError(f"Conflicting immutable record in {table} for {tuple(row[k] for k in key)!r}")


def import_run(conn: sqlite3.Connection, store: LocalStore, archive: Path, run_id: str, *, audit: dict | None = None) -> ImportResult:
    audit = audit if audit is not None else audit_run(store, run_id)
    if audit["run_id"] != run_id:
        raise ValueError("Audit manifest belongs to another run")
    accepted_hashes = audit["source_hashes"]
    bad_sources = {identifier for reason in ("missing_source_text", "stale_source", "missing_extraction",
                                              "incompatible_extraction")
                   for identifier in audit["problems"].get(reason, [])}
    bad_units = set(audit["problems"].get("stale_or_unlinked_units", []))
    bad_evidence = set(audit["problems"].get("incompatible_evidence", []))
    counts = Counter()
    rejects = Counter()
    content_by_source = {}
    reviewer_by_source = {}
    sources_by_archive_key = defaultdict(list)
    imported_posts = set()
    imported_units = set()

    def reject(kind, identifier, reason):
        row = dict(run_id=run_id, record_kind=kind, record_id=identifier, reason=reason)
        _store(conn, "import_rejection", row, tuple(row))
        rejects[reason] += 1

    with transaction(conn):
        _store(conn, "extraction_run", {name: audit[name] for name in
               ("run_id", "schema_version", "model", "fingerprint", "ontology_version")}, ("run_id",))
        for record in store.records("submissions"):
            source_id = str(record["_id"])
            if source_id not in accepted_hashes or source_id in bad_sources:
                continue
            source = source_from_submission(record)
            if source is None or source_digest(source) != accepted_hashes[source_id]:
                raise ValueError(f"Source changed during import: {source_id}")
            external_id = str(record.get("submission_id") or "").lower()
            parsed = _permalink(str(record.get("permalink") or ""))
            if not external_id or parsed and parsed[0] != external_id:
                reject("source", source_id, "invalid_post_identifier")
                continue
            if record.get("selftext"):
                locator = "body"
            elif parsed and parsed[1]:
                locator = "comment/" + parsed[1]
            else:
                # The historical collector stores the oldest top-level comment.
                # Its position and exact revision identify the captured text,
                # but do not establish an external comment ID.
                locator = "snapshot:first-comment"
                reject("source", source_id, "missing_external_comment_id")
            post_id = "reddit/" + external_id
            post = dict(post_id=post_id, platform="reddit", external_id=external_id,
                        permalink=f"https://www.reddit.com/comments/{external_id}/", author=None)
            _store(conn, "source_post", post, ("post_id",))
            revision_hash = accepted_hashes[source_id]
            content_id = digest([post_id, locator, revision_hash])
            content = dict(content_id=content_id, post_id=post_id, locator=locator,
                           revision_hash=revision_hash, author=None, title=source.title, text=source.review_text)
            _store(conn, "source_content", content, ("content_id",))
            content_by_source[source_id] = (content_id, external_id, locator)
            reviewer_by_source[source_id] = source.user
            key = _archive_key(external_id, source.user, record.get("whisky_name"))
            if all(key):
                sources_by_archive_key[key].append(source_id)

        requested = {}
        for item in store.records("extraction_run_items"):
            if item.get("run_id") == run_id:
                requested[str(item["source_id"])] = item

        selected_posts = {item.get("post_extraction_id") for item in requested.values()}
        for post in store.records("post_extractions"):
            source_id = str(post.get("source_post_id"))
            item = requested.get(source_id)
            if (item is None or item.get("post_extraction_id") != post["_id"]
                    or item["status"] not in {"complete", "no_reviews"} or source_id not in content_by_source):
                continue
            if any(post.get(key) != audit[key] for key in ("fingerprint", "model", "schema_version")):
                raise ValueError(f"Extraction changed during import: {post['_id']}")
            _store(conn, "extraction", dict(
                extraction_id=str(post["_id"]), content_id=content_by_source[source_id][0],
                source_record_id=source_id, reviewer=reviewer_by_source[source_id], source_hash=post["source_hash"], model=post["model"],
                fingerprint=post["fingerprint"], schema_version=post["schema_version"]), ("extraction_id",))
            imported_posts.add(str(post["_id"]))

        for source_id, item in requested.items():
            extraction_id = item.get("post_extraction_id")
            if extraction_id not in imported_posts:
                reject("item", source_id, "missing_compatible_extraction")
                extraction_id = None
            _store(conn, "run_item", dict(run_id=run_id, source_record_id=source_id,
                   extraction_id=extraction_id, status=item["status"]), ("run_id", "source_record_id"))

        identities = {}
        for row in store.records("review_unit_identities"):
            identities.setdefault(str(row["review_unit_id"]), []).append(row)
        for row in store.records("review_units"):
            unit_id = str(row["_id"])
            extraction_id = row["post_extraction_id"]
            if extraction_id not in selected_posts:
                continue
            if unit_id in bad_units or extraction_id not in imported_posts:
                reject("unit", unit_id, "incompatible_extraction_unit")
                continue
            try:
                unit = ReviewUnit.model_validate(row)
            except ValueError:
                reject("unit", unit_id, "invalid_unit")
                continue
            claims = sorted(identities.get(unit_id, []), key=lambda record: str(record["_id"]))
            _store(conn, "extraction_unit", dict(
                unit_id=unit_id, extraction_id=extraction_id, ordinal=unit.ordinal,
                product_label=unit.product_label, attribution=unit.attribution_status,
                sections=_json([span.model_dump() for span in unit.source_sections]),
                raw_claims=_json({"unit": row, "identities": claims})), ("unit_id",))
            imported_units.add(unit_id)
        for row in store.records("review_unit_sensory_evidence"):
            unit_id = str(row["review_unit_id"])
            if unit_id not in imported_units:
                continue
            evidence_id = str(row["_id"])
            if evidence_id in bad_evidence:
                reject("evidence", evidence_id, "incompatible_evidence")
                continue
            _store(conn, "staged_evidence", dict(evidence_id=evidence_id, unit_id=unit_id,
                   ontology_version=row["ontology_version"], raw_evidence=_json(row)), ("evidence_id",))
            counts["evidence"] += 1

        with archive.open(newline="", encoding="utf-8-sig") as handle:
            reader = csv.DictReader(handle)
            if not {"uuid", "Link To Reddit Review", "Reviewer Rating"} <= set(reader.fieldnames or ()):
                raise ValueError("Archive must include UUID, review link and rating columns")
            archive_keys = Counter(_archive_key_for_row(row) for row in reader)
            handle.seek(0)
            for number, row in enumerate(csv.DictReader(handle), 1):
                archive_id = (row.get("uuid") or "").strip()
                if not archive_id or None in row or any(value is None for value in row.values()):
                    reject("archive", archive_id or f"row/{number}", "malformed_archive_row")
                    continue
                url = row["Link To Reddit Review"]
                parsed = _permalink(url)
                source_id = archive_id if archive_id in content_by_source else None
                method = "uuid" if source_id else None
                if source_id is None:
                    key = _archive_key_for_row(row)
                    candidates = sources_by_archive_key.get(key, ())
                    if len(candidates) == archive_keys[key] == 1:
                        source_id = candidates[0]
                        method = "unique_post_reviewer_product"
                    elif candidates:
                        reject("archive", archive_id, "ambiguous_archive_crosswalk")
                content = content_by_source.get(source_id)
                content_id = None
                if content is None:
                    reject("archive", archive_id, "unmatched_archive_uuid")
                elif parsed is None or parsed[0] != content[1]:
                    reject("archive", archive_id, "archive_post_conflict")
                elif (content[2] == "snapshot:first-comment" and parsed[1] is not None) or (
                    content[2].startswith("comment/") and content[2] != f"comment/{parsed[1]}"
                ):
                    reject("archive", archive_id, "ambiguous_comment")
                else:
                    content_id = content[0]
                _store(conn, "archive_record", dict(
                    archive_id=archive_id, content_id=content_id, source_record_id=source_id,
                    link_method=method, original_link=url,
                    product_label=row.get("Whisky Name"), reviewer=row.get("Reviewer's Reddit Username"),
                    review_date=row.get("Date of Review"), raw_score=row.get("Reviewer Rating"),
                    raw_record=_json(row)), ("archive_id",))
                counts["archive_rows"] += 1

    counts.update(items=len(requested), extractions=len(imported_posts), units=len(imported_units))
    return ImportResult(dict(counts), dict(rejects))
