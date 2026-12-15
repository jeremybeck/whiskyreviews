from contextlib import closing
import json

import pytest

from src.catalog.database import connect, migrate
from src.catalog.importer import import_run
from src.catalog.lookup import lookup_expression
from src.catalog.products import Assignment, Expression, ProductCatalog
from src.catalog.profiles import rebuild_profiles
from src.catalog.ratings import materialize_ratings
from src.catalog.reviews import materialize_tastings
from src.catalog.sensory import Concept, materialize_sensory, register_concepts, register_mapping


def test_profiles_count_tastings_once_and_use_phase_denominator(comparison_store, tmp_path):
    fixture = comparison_store
    with closing(connect(tmp_path / "test.sqlite")) as db:
        migrate(db)
        import_run(db, fixture.store, fixture.archive, fixture.run_id)
        materialize_tastings(db, fixture.run_id)
        catalog = ProductCatalog(db)
        catalog.add_expression(Expression("oak", "Oak 12", "stated", 12))
        catalog.add_expression(Expression("edition", "Oak 12 Distillers Edition"))
        oak_rows = db.execute("""
            SELECT r.review_id, s.evidence_id, s.raw_evidence
            FROM tasting_review r JOIN extraction_unit u ON u.unit_id = r.selected_unit_id
            JOIN staged_evidence s ON s.unit_id = u.unit_id
            WHERE u.product_label = 'Oak 12' ORDER BY r.review_id
        """).fetchall()
        for row in oak_rows:
            catalog.assign(Assignment(row["review_id"], "oak", None, "fixture"))
        first, second, _ = oak_rows
        observations = [
            {"phase": "nose", "concept_id": "peaty.smoky_burnt.smoke"},
            {"phase": "nose", "concept_id": "peaty.smoky_burnt.smoke"},
            {"phase": "nose", "concept_id": "peaty.smoky_burnt.peat"},
            {"phase": "finish", "concept_id": "peaty.smoky_burnt.smoke", "polarity": "negative"},
        ]
        db.execute("UPDATE staged_evidence SET raw_evidence = ? WHERE evidence_id = ?",
                   (json.dumps({"phases_described": ["nose", "finish"], "observations": observations,
                                "core_axes": {"body": "full"}}), first["evidence_id"]))
        db.execute("UPDATE staged_evidence SET raw_evidence = ? WHERE evidence_id = ?",
                   (json.dumps({"phases_described": ["nose"], "observations": []}), second["evidence_id"]))
        db.execute("UPDATE archive_record SET raw_score = '0/100' WHERE archive_id = 'archive-3'")
        assert materialize_ratings(db, fixture.run_id)["accepted"] == 1
        assert materialize_sensory(db, fixture.run_id)["observations"] == 4
        assert rebuild_profiles(db, fixture.run_id) == 1
        result = lookup_expression(db, fixture.run_id, "Oak 12")
        summary = result["profile"]
        assert len(result["reviews"]) == summary["review_count"] == 3
        assert all(row["release_id"] is None for row in result["reviews"])
        assert {row["phase"] for row in summary["concept_counts"]} == {"nose"}
        assert summary["phase_review_counts"] == {"finish": 1, "nose": 2}
        assert summary["rating_distribution"] == [[0.0, 1]]
        assert summary["axes_coverage"] == {"body": 1}
        counts = {row["concept_id"]: row for row in summary["concept_counts"]}
        assert counts["peaty.smoky_burnt"]["review_count"] == 1
        assert counts["peaty.smoky_burnt"]["direct_count"] == 0
        assert counts["peaty.smoky_burnt.smoke"]["direct_count"] == 1
        assert counts["peaty.smoky_burnt.smoke"]["phase_review_count"] == 2
        assert counts["peaty.smoky_burnt.smoke"]["mention_rate"] == 0.5
        assert counts["peaty.smoky_burnt.smoke"]["overall_rate"] == pytest.approx(1 / 3)
        assert sum(len(review["ratings"]) for review in result["reviews"]) == 1
        materialize_ratings(db, fixture.run_id)
        assert lookup_expression(db, fixture.run_id, "Oak 12")["profile"] is None
        rebuild_profiles(db, fixture.run_id)
        materialize_sensory(db, fixture.run_id)
        assert lookup_expression(db, fixture.run_id, "Oak 12")["profile"] is None
        rebuild_profiles(db, fixture.run_id)
        assert lookup_expression(db, fixture.run_id, "Oak 12")["profile"] == summary


def test_sensory_graph_disallows_cycles_and_conflicting_mappings(tmp_path):
    with closing(connect(tmp_path / "test.sqlite")) as db:
        migrate(db)
        with pytest.raises(ValueError, match="cycle"):
            register_concepts(db, "v2", [Concept("smoke", "Smoke", "smoke")])
        register_concepts(db, "v2", [Concept("smoke", "Smoke", None), Concept("peat", "Peat", "smoke")])
        register_mapping(db, "old", "smoky", "v2", "smoke")
        with pytest.raises(ValueError, match="Conflicting"):
            register_mapping(db, "old", "smoky", "v2", "peat")


def test_sensory_migration_keeps_original_id_and_rejects_unmapped_evidence(comparison_store, tmp_path):
    fixture = comparison_store
    with closing(connect(tmp_path / "test.sqlite")) as db:
        migrate(db)
        import_run(db, fixture.store, fixture.archive, fixture.run_id)
        materialize_tastings(db, fixture.run_id)
        register_concepts(db, "reviewed-v2", [Concept("smoke", "Smoke", None, ("smoky",))])
        register_mapping(db, "whiskey-tasting-v1", "peaty.smoky_burnt.smoke", "reviewed-v2", "smoke")
        evidence = db.execute("""
            SELECT s.evidence_id FROM staged_evidence s JOIN tasting_review r ON r.selected_unit_id = s.unit_id
            ORDER BY r.review_id LIMIT 1
        """).fetchone()[0]
        raw = {"phases_described": ["nose"], "observations": [
            {"phase": "nose", "concept_id": "peaty.smoky_burnt.smoke"},
            {"phase": "nose", "concept_id": "unmapped"},
            {"phase": "nose", "concept_id": "peaty.smoky_burnt.smoke", "phrase_start": 0, "phrase_end": 100000},
        ]}
        db.execute("UPDATE staged_evidence SET raw_evidence = ? WHERE evidence_id = ?", (json.dumps(raw), evidence))
        result = materialize_sensory(db, fixture.run_id, target_version="reviewed-v2")
        assert (result["observations"], result["unmapped_sensory_concept"], result["unverified_phrase_span"]) == (1, 1, 1)
        original, mapped, polarity, intensity = db.execute("""
            SELECT original_concept_id, concept_id, polarity, intensity FROM sensory_observation
        """).fetchone()
        assert (original, mapped, polarity, intensity) == ("peaty.smoky_burnt.smoke", "smoke", None, None)


def test_moving_review_invalidates_both_profiles_and_replays_reproducibly(comparison_store, tmp_path):
    from src.catalog.decisions import apply_decisions, preview_decisions, replay_decisions, reverse_decision

    fixture = comparison_store
    journal = tmp_path / "decisions.json"

    def stage(name):
        db = connect(tmp_path / name)
        migrate(db)
        import_run(db, fixture.store, fixture.archive, fixture.run_id)
        materialize_tastings(db, fixture.run_id)
        return db

    with closing(stage("first.sqlite")) as db, closing(stage("replay.sqlite")) as fresh:
        reviews = [row[0] for row in db.execute("SELECT review_id FROM tasting_review ORDER BY review_id")]
        actions = [
            {"kind": "add_expression", "expression_id": "oak", "display_name": "Oak 12"},
            {"kind": "add_expression", "expression_id": "ash", "display_name": "Ash Reserve"},
            *({"kind": "assign", "review_id": review_id, "expression_id": name,
               "release_id": None, "evidence": "fixture"}
              for review_id, name in zip(reviews[:3], ("oak", "oak", "ash"))),
        ]
        apply_decisions(db, journal, preview_decisions(db, actions), operation_id="seed", reviewer="Fixture", reason="Test")
        rebuild_profiles(db, fixture.run_id)
        before = lookup_expression(db, fixture.run_id, "oak")["profile"]["provenance"]
        move = [{"kind": "assign", "review_id": reviews[0], "expression_id": "ash",
                 "release_id": None, "evidence": "corrected fixture"}]
        apply_decisions(db, journal, preview_decisions(db, move), operation_id="move", reviewer="Fixture", reason="Test")
        assert lookup_expression(db, fixture.run_id, "oak")["profile"] is None
        assert lookup_expression(db, fixture.run_id, "ash")["profile"] is None
        rebuild_profiles(db, fixture.run_id)
        replay_decisions(fresh, journal)
        rebuild_profiles(fresh, fixture.run_id)
        for name, count in (("oak", 1), ("ash", 2)):
            profile = lookup_expression(db, fixture.run_id, name)["profile"]
            assert profile == lookup_expression(fresh, fixture.run_id, name)["profile"]
            assert (profile["review_count"], profile["rating_count"]) == (count, 0)
        after = lookup_expression(db, fixture.run_id, "oak")["profile"]["provenance"]
        assert after["input_hash"] != before["input_hash"]
        assert after["assignment_hash"] != before["assignment_hash"]
        assert after["taxonomy_hash"] == before["taxonomy_hash"]
        assert after["rule_hash"] == before["rule_hash"]

        withdraw = [{"kind": "withdraw_assignment", "review_id": reviews[0], "evidence": "No source heading"}]
        with pytest.raises(ValueError, match="requires reviewed evidence"):
            preview_decisions(db, [withdraw[0] | {"evidence": ""}])
        apply_decisions(db, journal, preview_decisions(db, withdraw), operation_id="withdraw",
                        reviewer="Fixture", reason="Source does not identify the product")
        assert lookup_expression(db, fixture.run_id, "ash")["profile"] is None
        assert db.execute("SELECT 1 FROM tasting_review WHERE review_id = ?", (reviews[0],)).fetchone()
        assert replay_decisions(fresh, journal) == 1
        rebuild_profiles(db, fixture.run_id)
        rebuild_profiles(fresh, fixture.run_id)
        profile = lookup_expression(db, fixture.run_id, "ash")["profile"]
        assert profile == lookup_expression(fresh, fixture.run_id, "ash")["profile"]
        assert profile["review_count"] == 1
        reverse_decision(db, journal, "withdraw", operation_id="restore", reviewer="Fixture", reason="Test reversal")
        assert replay_decisions(fresh, journal) == 1
        for connection in (db, fresh):
            rebuild_profiles(connection, fixture.run_id)
            assert lookup_expression(connection, fixture.run_id, "ash")["profile"]["review_count"] == 2
