"""Shared offline fixtures for the catalog workflow."""
from dataclasses import dataclass
from pathlib import Path
import csv

import pytest

from src.corpus_pipeline import source_digest
from src.local_store import LocalStore
from src.multi_review_pipeline import VERSION
from src.shadow_pipeline import source_from_submission
from src.whiskey_tasting_ontology import ONTOLOGY_VERSION


@dataclass(frozen=True)
class ComparisonFixture:
    store: LocalStore
    archive: Path
    run_id: str


@pytest.fixture
def comparison_store(tmp_path):
    store = LocalStore(tmp_path / "store")
    archive = tmp_path / "archive.csv"
    config = {"model": "fixture-model", "fingerprint": "fixture-rules", "schema_version": VERSION}
    run_id = "comparison-fixture"
    store.put("extraction_runs", {"_id": run_id, "run_id": run_id, **config})
    body = "Oak 12: smoke. Ash Reserve: pear. Retasted Oak 12 with water: lemon."
    archive_rows = []
    for index, (label, rating) in enumerate(
        [("Oak 12", "87.5"), ("Ash Reserve", "91"), ("Oak 12", "0")], 1
    ):
        source_id = f"archive-{index}"
        root = "https://www.reddit.com/r/whisky/comments/example/comparison/"
        url = root if index < 3 else root + "comment1/"
        submission = {
            "_id": source_id, "submission_id": "example", "permalink": url, "title": "Comparison",
            "redditor_name": "fixture-reviewer", "rating": rating, "whisky_name": label,
            "selftext": body if index < 3 else "", "first_comment": "Oak 12: mint." if index == 3 else "",
        }
        store.put("submissions", submission)
        source = source_from_submission(submission)
        assert source is not None
        digest = source_digest(source)
        post_id = f"extraction-{index}"
        spans = [(0, 14, "Oak 12"), (15, 33, "Ash Reserve"), (34, len(body), "Oak 12")]
        if index == 2:
            spans.reverse()
        if index == 3:
            spans = [(0, len(submission["first_comment"]), "Oak 12")]
        store.put("extraction_run_items", {
            "_id": source_id, "run_id": run_id, "source_id": source_id,
            "status": "complete", "source_hash": digest, "post_extraction_id": post_id,
        })
        store.put("post_extractions", {
            "_id": post_id, "source_post_id": source_id, "source_hash": digest,
            "status": "complete", "unit_count": len(spans), **config,
        })
        for ordinal, (start, end, product) in enumerate(spans):
            unit_id = f"{post_id}-{ordinal}"
            base = {"source_post_id": source_id, "post_extraction_id": post_id, "source_hash": digest}
            store.put("review_units", {
                "_id": unit_id, **base, "ordinal": ordinal, "product_label": product,
                "source_sections": [{"start": start, "end": end}], "attribution_status": "clear",
                "review_reasons": [], "created_at": "2026-01-01",
            })
            store.put("review_unit_identities", {
                "_id": unit_id, "review_unit_id": unit_id, "source_post_id": source_id, "status": "pending",
                "facts": {"whiskey_name": product}, "whiskey_id": None,
            })
            store.put("review_unit_sensory_evidence", {
                "_id": unit_id, "review_unit_id": unit_id, **base, **config,
                "observations": [], "phases_described": [], "core_axes": {},
                "ontology_version": ONTOLOGY_VERSION,
            })
            if index == 3:
                store.put("review_unit_sensory_evidence", {
                    "_id": "stale-evidence", "review_unit_id": unit_id, **base, **config,
                    "source_hash": "stale", "ontology_version": ONTOLOGY_VERSION,
                })
        archive_rows.append({
            "uuid": source_id, "Whisky Name": label, "Reviewer's Reddit Username": "fixture-reviewer",
            "Link To Reddit Review": url, "Reviewer Rating": rating, "Date of Review": "01/01/26",
        })
    with archive.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(archive_rows[0]))
        writer.writeheader()
        writer.writerows(archive_rows)
    return ComparisonFixture(store, archive, run_id)
