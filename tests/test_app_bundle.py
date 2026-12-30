from contextlib import closing
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

import pytest

from src.catalog.app_bundle import bundle_hash, check_compatibility, export_app_bundle
from src.catalog.database import connect, migrate
from src.catalog.importer import import_run
from src.catalog.products import Assignment, Expression, ProductCatalog
from src.catalog.profiles import rebuild_profiles
from src.catalog.reviews import materialize_tastings
from src.catalog.sensory import materialize_sensory

STAMP = "2026-12-27T00:00:00Z"
SMOKE = "peaty.smoky_burnt.smoke"
PEAT = "peaty.smoky_burnt.peat"


@pytest.fixture
def bundle_db(comparison_store, tmp_path):
    fixture = comparison_store
    path = tmp_path / "catalog.sqlite"
    with closing(connect(path)) as db:
        migrate(db)
        import_run(db, fixture.store, fixture.archive, fixture.run_id)
        materialize_tastings(db, fixture.run_id)
        catalog = ProductCatalog(db)
        catalog.add_expression(Expression("oak", "Oak 12", "stated", 12))
        catalog.add_expression(Expression("unused", "No assigned tastings"))
        catalog.add_expression(Expression("old-oak", "Old Oak name"))
        db.execute("INSERT INTO expression_redirect VALUES ('old-oak', 'oak')")
        db.execute("INSERT INTO expression_alias VALUES ('old-oak', NULL, 'Oak Twelve', 'oak twelve')")
        db.execute("INSERT INTO producer VALUES ('maker', 'Oak distillery')")
        db.execute("INSERT INTO expression_producer VALUES ('oak', 'maker', 'distiller')")
        db.execute("INSERT INTO catalog_attribute VALUES ('oak', 'region', 'Islay', 'fixture')")
        db.execute("INSERT INTO whiskey_release(release_id, expression_id, batch, abv) VALUES ('batch', 'oak', 'B1', 46)")
        rows = db.execute("""
            SELECT r.review_id, s.evidence_id FROM tasting_review r
            JOIN extraction_unit u ON u.unit_id = r.selected_unit_id
            JOIN staged_evidence s ON s.unit_id = u.unit_id
            WHERE u.product_label = 'Oak 12' ORDER BY r.review_id
        """).fetchall()
        for index, row in enumerate(rows):
            catalog.assign(Assignment(row["review_id"], "oak", "batch" if index == 0 else None, "fixture"))
            evidence = {"phases_described": ["nose", "finish"] if index == 0 else ["nose"],
                        "observations": [
                            {"phase": "nose", "concept_id": SMOKE},
                            {"phase": "nose", "concept_id": SMOKE},
                            {"phase": "nose", "concept_id": PEAT},
                            {"phase": "finish", "concept_id": SMOKE, "polarity": "negative"},
                        ] if index == 0 else [], "core_axes": {}}
            db.execute("UPDATE staged_evidence SET raw_evidence = ? WHERE evidence_id = ?",
                       (json.dumps(evidence), row["evidence_id"]))
        materialize_sensory(db, fixture.run_id)
        # Two equal normalized scores on different stated scales must remain separate.
        for index, (score, maximum) in enumerate((("8/10", "10"), ("80", "100"))):
            archive_id = f"rating-{index}"
            db.execute("INSERT INTO archive_record(archive_id, raw_record) VALUES (?, '{}')", (archive_id,))
            db.execute("""INSERT INTO rating_claim
                (run_id, archive_id, review_id, raw_score, scale_min, scale_max, normalized_score,
                 scale_source, status) VALUES (?, ?, ?, ?, '0', ?, 80, 'fixture', 'accepted')""",
                       (fixture.run_id, archive_id, rows[index]["review_id"], score, maximum))
        rebuild_profiles(db, fixture.run_id)
    return path, fixture.run_id


def export_fixture(bundle_db, output, **kwargs):
    database, run_id = bundle_db
    export_app_bundle(database, output, run_id=run_id, generated_at=STAMP, **kwargs)
    return json.loads((output / "bundle.json").read_text()), json.loads((output / "ontology.json").read_text())


def test_export_contract_and_read_only_determinism(bundle_db, tmp_path):
    path, run_id = bundle_db
    before = sha256(path.read_bytes()).hexdigest()
    bundle, ontology = export_fixture(bundle_db, tmp_path / "one")
    export_fixture(bundle_db, tmp_path / "two", previous=tmp_path / "one")
    for name in ("bundle.json", "ontology.json"):
        assert (tmp_path / "one" / name).read_bytes() == (tmp_path / "two" / name).read_bytes()
    assert sha256(path.read_bytes()).hexdigest() == before
    assert len(bundle["expressions"]) == 1
    expression = bundle["expressions"][0]
    assert expression["age_years"] == 12
    assert expression["attributes"] == {"region": ["Islay"]}
    assert expression["producers"][0]["role"] == "distiller"
    assert expression["aliases"] == ["Oak Twelve"]
    assert bundle["aliases"][0]["expression_id"] == "oak"
    assert bundle["redirects"] == [{"source_id": "old-oak", "target_id": "oak"}]
    assert bundle["releases"][0]["batch"] == "B1"
    assert {review["release_id"] for review in bundle["reviews"]} == {None, "batch"}
    assert all(review["reviewer"] == "fixture-reviewer" and review["permalink"] for review in bundle["reviews"])
    assert all("Ash Reserve" not in review["quote_excerpt"] for review in bundle["reviews"])
    assert {(rating["scale_max"], rating["mean"], rating["n"]) for rating in bundle["ratings"]} == {(10, 8, 1), (100, 80, 1)}
    assert bundle["meta"]["counts"]["tastings_assigned"] == 3
    assert bundle["meta"]["counts"]["tastings_total"] == 4
    valid = {row["concept_id"] for row in ontology["concepts"]}
    assert all(concept in valid for review in bundle["reviews"] for picks in review["picks"].values() for concept in picks)
    assert all(not review["picks"]["finish"] for review in bundle["reviews"])
    with closing(connect(path, read_only=True)) as db:
        profile = json.loads(db.execute("SELECT profile_json FROM expression_profile WHERE run_id=?", (run_id,)).fetchone()[0])
    for fingerprint in bundle["fingerprints"]:
        phase = fingerprint["phase"]
        assert fingerprint["phase_review_count"] == profile["phase_review_counts"].get(phase, 0)
        expected = {row["concept_id"]: row["review_count"] for row in profile["concept_counts"] if row["phase"] == phase}
        assert {row["concept_id"]: row["count"] for row in fingerprint["concept_counts"] if row["count"]} == expected
        assert sum(row["level"] == "family" for row in fingerprint["concept_counts"]) == 8
    original_hash = bundle_hash(bundle, ontology)
    bundle["meta"]["generated_at"] = "different"
    assert bundle_hash(bundle, ontology) == original_hash == bundle["meta"]["bundle_hash"]


def test_missing_ids_redirect_chains_cycles_and_releases_fail_closed(bundle_db, tmp_path):
    bundle, _ = export_fixture(bundle_db, tmp_path / "one")
    previous = deepcopy(bundle)
    previous["expressions"].append({"expression_id": "vanished"})
    with pytest.raises(ValueError, match="no exported target: vanished"):
        check_compatibility(previous, bundle)
    current = deepcopy(bundle)
    current["redirects"].extend([{"source_id": "vanished", "target_id": "middle"},
                                 {"source_id": "middle", "target_id": "oak"}])
    check_compatibility(previous, current)
    current["redirects"][-1]["target_id"] = "vanished"
    with pytest.raises(ValueError, match="cycle"):
        check_compatibility(previous, current)
    previous = deepcopy(bundle)
    previous["releases"].append({"release_id": "lost-batch"})
    with pytest.raises(ValueError, match="lost-batch"):
        check_compatibility(previous, bundle)
    # Historical redirect sources are also user-addressable IDs.
    current = deepcopy(bundle)
    current["redirects"] = []
    with pytest.raises(ValueError, match="old-oak"):
        check_compatibility(bundle, current)


def test_unknown_ontology_and_invalid_spans_refused_before_output(bundle_db, tmp_path):
    path, _ = bundle_db
    with closing(connect(path)) as db:
        db.execute("UPDATE sensory_record SET ontology_version='future'")
    with pytest.raises(ValueError, match="ontology version"):
        export_fixture(bundle_db, tmp_path / "invalid")
    assert not (tmp_path / "invalid").exists()
    with closing(connect(path)) as db:
        db.execute("UPDATE sensory_record SET ontology_version='whiskey-tasting-v1'")
        db.execute("UPDATE extraction_unit SET sections='[{\"start\":0,\"end\":999999}]'")
    with pytest.raises(ValueError, match="source span"):
        export_fixture(bundle_db, tmp_path / "bad-span")
    assert not (tmp_path / "bad-span").exists()


def test_cli_comparison_fails_without_writing_and_preserves_previous(bundle_db, tmp_path):
    bundle, _ = export_fixture(bundle_db, tmp_path / "previous")
    bundle["expressions"].append({"expression_id": "lost"})
    previous_file = tmp_path / "previous" / "bundle.json"
    previous_file.write_text(json.dumps(bundle))
    before = previous_file.read_bytes()
    database, run_id = bundle_db
    result = subprocess.run([sys.executable, "scripts/export_app_bundle.py", "--database", str(database),
                             "--run-id", run_id, "--output", str(tmp_path / "next"),
                             "--previous", str(tmp_path / "previous"), "--generated-at", STAMP],
                            cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True)
    assert result.returncode == 1 and "no exported target: lost" in result.stderr
    assert not (tmp_path / "next").exists()
    assert previous_file.read_bytes() == before


def test_existing_output_refused_and_missing_database_not_created(bundle_db, tmp_path):
    export_fixture(bundle_db, tmp_path / "exists")
    with pytest.raises(ValueError, match="already exists"):
        export_fixture(bundle_db, tmp_path / "exists")
    missing = tmp_path / "missing.sqlite"
    with pytest.raises(Exception, match="unable to open database"):
        export_app_bundle(missing, tmp_path / "out")
    assert not missing.exists()


def test_long_quote_capped_and_unknown_concept_rejected(bundle_db, tmp_path):
    path, _ = bundle_db
    with closing(connect(path)) as db:
        db.execute("UPDATE source_content SET text=?", ("smoke " * 100,))
        db.execute("UPDATE extraction_unit SET sections='[{\"start\":0,\"end\":600}]'")
    bundle, _ = export_fixture(bundle_db, tmp_path / "long")
    assert all(len(review["quote_excerpt"]) == 160 and review["quote_excerpt"].endswith("…")
               for review in bundle["reviews"])
    with closing(connect(path)) as db:
        db.execute("INSERT INTO sensory_concept VALUES ('whiskey-tasting-v1', 'unknown.new', 'Unknown', NULL, '[]', '{}')")
        db.execute("UPDATE sensory_observation SET concept_id='unknown.new'")
    with pytest.raises(ValueError, match="Unknown exported sensory concept"):
        export_fixture(bundle_db, tmp_path / "unknown")
    assert not (tmp_path / "unknown").exists()


def test_retired_tastings_do_not_export(bundle_db, tmp_path):
    path, _ = bundle_db
    with closing(connect(path)) as db:
        ids = [row[0] for row in db.execute("SELECT review_id FROM review_assignment ORDER BY review_id")]
        db.execute("INSERT INTO review_redirect VALUES (?, ?, 'fixture equivalent tasting')", (ids[0], ids[1]))
    bundle, _ = export_fixture(bundle_db, tmp_path / "active")
    assert {row["review_id"] for row in bundle["reviews"]} == set(ids[1:])
    assert bundle["meta"]["counts"]["tastings_assigned"] == 2
    assert sum(row["n"] for row in bundle["ratings"]) == 1


def test_node_catalog_import_shared_hash_fixture_matches_python_exporter():
    fixtures = Path(__file__).resolve().parents[1] / "app" / "tests" / "fixtures"
    bundle = json.loads((fixtures / "catalog-bundle.fixture.json").read_text())
    ontology = json.loads((fixtures / "catalog-ontology.fixture.json").read_text())
    assert bundle_hash(bundle, ontology) == bundle["meta"]["bundle_hash"]
    assert bundle["meta"]["numeric_fixture"]["negative_zero"] == 0.0
