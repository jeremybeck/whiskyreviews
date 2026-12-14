import pytest
from pydantic import ValidationError
from src.corpus_aggregation import aggregate_axes, aggregate_family_probabilities, aggregate_mentions
from src.corpus_models import FamilyEnrichment, FamilyProbability, StructuredReviewEvidence


def record(review_id, observations, phases):
    return StructuredReviewEvidence(review_id=review_id, source_hash="hash", model="test",
        ontology_version="whiskey-tasting-v1", extractor_version="v1", prompt_schema_hash="prompt",
        observations=observations, phases_described=phases, status="complete")


def test_phase_validation_deduplication_and_ancestor_rollup():
    lemon = {"phase": "nose", "concept_id": "fruity.citrus.lemon"}
    a = record("a", [lemon, lemon, {"phase": "nose", "concept_id": "fruity.citrus"}], ["nose"])
    b = record("b", [], ["palate"])
    assert len(a.observations) == 2
    stats = {s.concept_id: s for s in aggregate_mentions([a, b])}
    assert stats["fruity"].rolled_up_mentions == 1
    assert stats["fruity.citrus"].direct_mentions == 1
    assert stats["fruity.citrus"].rolled_up_mentions == 1
    assert stats["fruity"].all_review_rate == 0.5
    assert stats["fruity"].phase_review_rate == 1.0
    with pytest.raises(ValidationError):
        record("c", [lemon], ["palate"])
    with pytest.raises(ValueError, match="Duplicate"):
        aggregate_mentions([a, a])


def test_missing_probability_is_not_zero():
    assert FamilyProbability(family="fruity", phase="nose", status="missing").probability is None
    with pytest.raises(ValidationError):
        FamilyProbability(family="fruity", phase="nose", status="missing", probability=0)
    with pytest.raises(ValidationError):
        FamilyProbability(family="fruity", phase="nose", status="answered")


def test_axes_and_optional_probabilities_are_aggregated_separately():
    from src.whiskey_tasting_ontology import Body
    a = record("a", [], ["nose"])
    b = record("b", [], ["nose"])
    a.core_axes.body = Body.MEDIUM
    a.family_enrichments = [FamilyEnrichment(version="v1", model="test", status="partial", results=[
        FamilyProbability(family="fruity", phase="nose", status="answered", probability=0.8),
        FamilyProbability(family="floral", phase="nose", status="missing"),
    ])]
    axes = aggregate_axes([a, b])
    assert [(x.axis, x.value, x.mentions, x.observed_count) for x in axes] == [("body", "medium", 1, 1)]
    probabilities = aggregate_family_probabilities([a, b])
    assert len(probabilities) == 1
    assert probabilities[0].mean_probability == 0.8
    assert probabilities[0].evaluated_review_count == 1


def test_combined_structured_extraction_keeps_identity_and_tasting_separate():
    from types import SimpleNamespace
    from src.corpus_extraction import extract_structured
    from src.corpus_models import CombinedStructuredExtraction
    from src.whiskey_structures import SourceReview

    parsed = CombinedStructuredExtraction.model_validate({
        "identity": {"whiskey_name": "Example", "distillery": "Example"},
        "tasting": {"observations": [{"phase": "nose", "concept_id": "fruity.citrus.lemon"}]},
        "phases_described": ["nose"],
    })
    class Responses:
        def parse(self, **kwargs):
            assert kwargs["text_format"] is CombinedStructuredExtraction
            return SimpleNamespace(output_parsed=parsed, usage={"input_tokens": 100, "output_tokens": 20})
    evidence, identity = extract_structured(SimpleNamespace(responses=Responses()),
        SourceReview(uuid="a", review_text="Lemon on the nose"), include_identity=True)
    assert identity.whiskey_name == "Example"
    assert evidence.status == "complete"
    assert evidence.observations[0].concept_id.value == "fruity.citrus.lemon"


def test_saved_combined_evidence_survives_identity_failure(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import MagicMock
    import src.corpus_pipeline as pipeline
    from src.durable_models import WhiskeyIdentityFacts
    from src.shadow_pipeline import source_from_submission

    doc = {"_id": "review", "selftext": "Lemon on the nose"}
    source = source_from_submission(doc)
    item = {"_id": "item", "run_id": "run", "source_id": "review", "review_id": "review",
            "source_hash": pipeline.source_digest(source)}
    evidence = record("review", [{"phase": "nose", "concept_id": "fruity.citrus.lemon"}], ["nose"])
    evidence.source_hash = item["source_hash"]
    identity = WhiskeyIdentityFacts(whiskey_name="Example", distillery="Example")
    saved = evidence.model_dump(mode="json") | {"_id": "evidence", "identity_result": identity.model_dump(mode="json")}
    db = MagicMock()
    db.submissions.find_one.return_value = doc
    db.review_identities.find_one.return_value = None
    db.review_sensory_evidence.find_one.side_effect = [None, saved, saved]
    db.review_sensory_evidence.update_one.return_value.upserted_id = "evidence"
    extract = MagicMock(return_value=(evidence, identity))
    resolve = MagicMock(side_effect=[RuntimeError("identity failure"), None])
    monkeypatch.setattr(pipeline, "extract_structured", extract)
    monkeypatch.setattr(pipeline, "resolve", resolve)
    with pytest.raises(RuntimeError, match="identity failure"):
        pipeline.process_item(db, object(), item, model="test", lease_owner="owner")
    pipeline.process_item(db, object(), item | {"evidence_id": "evidence"}, model="test", lease_owner="owner")
    assert extract.call_count == 1
    assert resolve.call_count == 2


def test_completed_manifest_does_not_call_provider():
    from unittest.mock import MagicMock
    from src.corpus_pipeline import run_manifest

    db, client = MagicMock(), MagicMock()
    db.extraction_runs.find_one.return_value = {"estimated_cost_usd": 0}
    db.extraction_run_items.find_one_and_update.return_value = None
    db.extraction_run_items.aggregate.return_value = [{"_id": "complete", "count": 5}]
    assert run_manifest(db, client, "run", model="test") == {"complete": 5}
    client.responses.parse.assert_not_called()


def test_manifest_writes_bounded_batches():
    from types import SimpleNamespace
    from src.corpus_pipeline import create_manifest

    class Runs:
        value = None
        def find_one(self, query):
            return self.value
        def update_one(self, query, update, upsert=False):
            if self.value is None:
                self.value = dict(query) | update.get("$setOnInsert", {})
            self.value.update(update.get("$set", {}))
    class Cursor:
        def sort(self, *_args):
            return self
        def batch_size(self, *_args):
            return self
        def __iter__(self):
            for i in range(33001):
                yield {"_id": f"review-{i:04}", "selftext": "A tasting review"}
    class Items:
        batches = []
        def bulk_write(self, operations, ordered=False):
            self.batches.append(len(operations))
    runs, items = Runs(), Items()
    db = SimpleNamespace(extraction_runs=runs, extraction_run_items=items,
                         submissions=SimpleNamespace(find=lambda *_args: Cursor()))
    result = create_manifest(db, "run", model="gpt-6-luna", limit=None)
    assert result["sample_count"] == 33001
    assert len(items.batches) == 133
    assert max(items.batches) == 250
    assert items.batches[-1] == 1
