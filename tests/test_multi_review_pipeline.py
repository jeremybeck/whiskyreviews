from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from pydantic import ValidationError

from src.multi_review_models import ExtractedPost, SourceLocator, resolve_locator, review_unit_id, verified_sections
from src.multi_review_pipeline import materialize, process_item, VERSION
from src.whiskey_structures import SourceReview


def item(name, start, end, concept="fruity.citrus.lemon"):
    return {"product_label": name, "identity": {"whiskey_name": name, "distillery": "Example"},
        "tasting": {"observations": [{"phase": "nose", "concept_id": concept}]}, "phases_described": ["nose"],
        "source_sections": [{"start_quote": start, "end_quote": end}], "attribution_status": "clear", "review_reasons": []}


def test_locators_require_unique_quotes_and_preserve_exact_spans():
    text = "Alpha nose: lemon. End alpha. Beta nose: oak. End beta."
    span = resolve_locator(text, SourceLocator(start_quote="Alpha nose", end_quote="End alpha."))
    assert text[span.start:span.end] == "Alpha nose: lemon. End alpha."
    assert resolve_locator("nose x nose", SourceLocator(start_quote="nose", end_quote="x")) is None
    assert resolve_locator(text, SourceLocator(start_quote="End beta.", end_quote="Alpha nose")) is None
    assert review_unit_id("one", 0) == review_unit_id("one", 0)
    assert review_unit_id("one", 0) != review_unit_id("one", 1)


def test_phase_validation_and_unverified_sources():
    data = item("Alpha", "Alpha nose", "end")
    data["phases_described"] = ["palate"]
    with pytest.raises(ValidationError):
        ExtractedPost.model_validate({"reviews": [data]})
    data["phases_described"] = ["nose"]
    review = ExtractedPost.model_validate({"reviews": [data]}).reviews[0]
    spans, reasons = verified_sections("Alpha nose only", review)
    assert not spans and reasons


def test_multiple_units_are_independent_and_overlap_is_flagged(monkeypatch):
    db = MagicMock()
    monkeypatch.setattr("src.multi_review_pipeline._unit_identity", lambda *a: None)
    source = SourceReview(uuid="source", review_text="Alpha nose: lemon. End alpha. Beta nose: oak. End beta.")
    post = {"_id": "post", "source_hash": "hash", "model": "model", "fingerprint": "fp"}
    extracted = ExtractedPost.model_validate({"reviews": [item("Alpha", "Alpha nose", "End alpha."),
        item("Beta", "Beta nose", "End beta.", "woody.oak_wood.oak")]})
    materialize(db, post, source, extracted, "receipt")
    units = [call.args[1]["$setOnInsert"] for call in db.review_units.update_one.call_args_list]
    assert len(units) == 2 and all(u["attribution_status"] == "clear" for u in units)
    assert units[0]["_id"] != units[1]["_id"]
    evidence = [call.args[1]["$setOnInsert"] for call in db.review_unit_sensory_evidence.update_one.call_args_list]
    assert all(e["receipt_id"] == "receipt" for e in evidence)
    assert evidence[0]["observations"][0]["concept_id"] != evidence[1]["observations"][0]["concept_id"]
    db.reset_mock()
    overlapping = ExtractedPost.model_validate({"reviews": [item("Alpha", "Alpha nose", "End beta."),
        item("Beta", "Beta nose", "End beta.")]})
    materialize(db, post, source, overlapping, "receipt")
    units = [call.args[1]["$setOnInsert"] for call in db.review_units.update_one.call_args_list]
    assert all(u["attribution_status"] == "needs_review" for u in units)


def test_resume_with_persisted_output_never_calls_provider(monkeypatch):
    db, client = MagicMock(), MagicMock()
    document = {"_id": "s", "selftext": "Alpha nose: lemon. End alpha."}
    from src.corpus_pipeline import source_digest
    from src.shadow_pipeline import source_from_submission
    source = source_from_submission(document)
    extracted = {"reviews": [item("Alpha", "Alpha nose", "End alpha.")]}
    db.submissions.find_one.return_value = document
    db.post_extractions.find_one.return_value = {"_id": "post", "extracted": extracted, "receipt_id": "old"}
    monkeypatch.setattr("src.multi_review_pipeline.materialize", lambda *args: None)
    run = {"fingerprint": "fp", "model": "model"}
    row = {"_id": "item", "source_id": "s", "source_hash": source_digest(source)}
    assert process_item(db, client, run, row) == "complete"
    client.responses.with_raw_response.parse.assert_not_called()


def test_provider_receipt_is_saved_before_output_validation(tmp_path, monkeypatch):
    monkeypatch.setenv("WHISKEY_RAW_ARCHIVE_DIR", str(tmp_path))
    from src.multi_review_pipeline import _provider_response
    raw = MagicMock()
    raw.http_response.json.return_value = {"usage": {"input_tokens": 100, "output_tokens": 20}}
    raw.http_response.headers = {"x-request-id": "request-1"}
    client = MagicMock()
    client.responses.with_raw_response.parse.return_value = raw
    db = MagicMock()
    with pytest.raises(ValueError, match="no structured output"):
        _provider_response(db, client, "a" * 64, SourceReview(uuid="s", review_text="text"), "gpt-6-luna")
    receipt = db.request_receipts.insert_one.call_args.args[0]
    assert receipt["request_id"] == "request-1"
    assert receipt["metrics"]["input_tokens"] == 100
    assert db.post_extractions.update_one.call_args.args[1]["$set"]["status"] == "received"


def test_legacy_conversion_requires_saved_single_product_identity():
    from src.multi_review_pipeline import _legacy
    from src.corpus_pipeline import source_digest
    source = SourceReview(uuid="s", review_text="Lemon on the nose")
    evidence = {"_id": "e", "review_id": "s", "source_hash": source_digest(source), "model": "gpt-6-luna",
        "ontology_version": "whiskey-tasting-v1", "extractor_version": "v1", "prompt_schema_hash": "hash",
        "status": "complete", "identity_result": {"whiskey_name": "Example", "multiple_products": False},
        "observations": [{"phase": "nose", "concept_id": "fruity.citrus.lemon"}], "phases_described": ["nose"]}
    db = MagicMock()
    db.extraction_run_items.find_one.return_value = {"evidence_id": "e"}
    db.review_sensory_evidence.find_one.return_value = evidence
    post, _ = _legacy(db, {"reuse_from_run": "old"}, source)
    assert len(post.reviews) == 1
    assert not verified_sections(source.review_text, post.reviews[0])[1]
    evidence["identity_result"]["multiple_products"] = True
    assert _legacy(db, {"reuse_from_run": "old"}, source) is None
    evidence["identity_result"] = None
    assert _legacy(db, {"reuse_from_run": "old"}, source) is None


def test_profiles_regroup_existing_units_and_exclude_duplicate_post_without_api():
    from src.multi_review_pipeline import rebuild_profiles
    from src.corpus_pipeline import source_digest
    from src.shadow_pipeline import source_from_submission
    db = MagicMock()
    docs = {"s1": {"_id": "s1", "selftext": "Lemon nose"}, "s2": {"_id": "s2", "selftext": "Oak nose"}}
    db.extraction_runs.find_one.return_value = {"run_id": "run", "model": "model", "fingerprint": "fp"}
    db.extraction_run_items.find.return_value = [{"source_id": k, "source_hash": source_digest(source_from_submission(v)),
        "post_extraction_id": "p" + k} for k, v in docs.items()]
    db.submissions.find_one.side_effect = lambda q: docs[q["_id"]]
    units = {"ps1": [{"_id": "u1", "source_post_id": "s1"}], "ps2": [{"_id": "u2", "source_post_id": "s2"}]}
    db.review_units.find.side_effect = lambda q: units[q["post_extraction_id"]]
    identities = {"u1": "a", "u2": "b"}
    db.review_unit_identities.find_one.side_effect = lambda q: {"whiskey_id": identities[q["review_unit_id"]]}
    def evidence(q):
        return {"source_hash": "h", "model": "model", "ontology_version": "whiskey-tasting-v1", "fingerprint": "fp",
            "observations": [{"phase": "nose", "concept_id": "fruity.citrus.lemon"}], "core_axes": {}, "phases_described": ["nose"]}
    db.review_unit_sensory_evidence.find_one.side_effect = evidence
    assert rebuild_profiles(db, "run") == 2
    identities["u2"] = "a"
    db.whiskey_sensory_profiles.update_one.reset_mock()
    assert rebuild_profiles(db, "run") == 1
    snapshot = db.whiskey_sensory_profiles.update_one.call_args.args[1]["$set"]
    assert snapshot["review_count"] == 2
    assert set(snapshot["evidence_ids"]) == {"u1", "u2"}
    assert db.whiskey_sensory_profiles.update_many.called
    units["ps2"].append({"_id": "u3", "source_post_id": "s2"})
    identities["u3"] = "a"
    db.whiskey_sensory_profiles.update_one.reset_mock()
    assert rebuild_profiles(db, "run") == 1
    snapshot = db.whiskey_sensory_profiles.update_one.call_args.args[1]["$set"]
    assert snapshot["review_count"] == 1


def test_thresholded_tags_use_palate_and_suppress_ancestors():
    from src.multi_review_pipeline import threshold_tags
    from src.corpus_aggregation import aggregate_mentions
    from src.corpus_models import StructuredReviewEvidence
    record = StructuredReviewEvidence(review_id="u", source_hash="h", model="m", ontology_version="v", extractor_version="v",
        prompt_schema_hash="p", status="complete", observations=[{"phase": "palate", "concept_id": "fruity.citrus.lemon"}],
        phases_described=["palate"])
    tags = threshold_tags(aggregate_mentions([record]))
    assert tags["palate_tags"] == ["fruity.citrus.lemon"]
    assert "palette_tags" not in tags
    assert tags["nose_tags"] == []


def test_resume_recovers_response_from_receipt_without_another_call(monkeypatch):
    import json
    from src.corpus_pipeline import source_digest
    from src.shadow_pipeline import source_from_submission
    db, client = MagicMock(), MagicMock()
    document = {"_id": "s", "selftext": "Alpha nose: lemon. End alpha."}
    extracted = {"reviews": [item("Alpha", "Alpha nose", "End alpha.")]}
    db.submissions.find_one.return_value = document
    db.post_extractions.find_one.return_value = {"_id": "post"}
    db.request_receipts.find_one.return_value = {"_id": "receipt", "raw_response": {"output": [
        {"content": [{"type": "output_text", "text": json.dumps(extracted)}]}]}}
    observed = []
    monkeypatch.setattr("src.multi_review_pipeline.materialize", lambda db, post, source, result, receipt: observed.append(receipt))
    row = {"_id": "item", "source_id": "s", "source_hash": source_digest(source_from_submission(document))}
    assert process_item(db, client, {"fingerprint": "fp", "model": "m"}, row) == "complete"
    assert observed == ["receipt"]
    client.responses.with_raw_response.parse.assert_not_called()


def test_incomplete_age_is_normalized_and_other_validation_is_preserved():
    import json
    from src.multi_review_pipeline import _parse_provider_body
    value = item("Alpha", "Alpha nose", "End alpha.")
    value["identity"].update(age=None, age_status="stated")
    data = {"reviews": [value]}
    body = {"output": [{"content": [{"type": "output_text", "text": json.dumps(data)}]}]}
    extracted, events = _parse_provider_body(body)
    assert extracted.reviews[0].identity.age is None
    assert extracted.reviews[0].identity.age_status == "unknown"
    assert events[0]["review_ordinal"] == 0
    assert events[0]["original"] == "stated"
    assert json.loads(body["output"][0]["content"][0]["text"])["reviews"][0]["identity"]["age_status"] == "stated"
    value["tasting"]["observations"][0]["concept_id"] = "invented.concept"
    body["output"][0]["content"][0]["text"] = json.dumps(data)
    with pytest.raises(ValidationError):
        _parse_provider_body(body)


def test_resuming_incomplete_age_preserves_raw_and_does_not_call_provider(monkeypatch):
    import json
    from src.corpus_pipeline import source_digest
    from src.shadow_pipeline import source_from_submission
    db, client = MagicMock(), MagicMock()
    document = {"_id": "s", "selftext": "Alpha nose: lemon. End alpha."}
    entry = item("Alpha", "Alpha nose", "End alpha.")
    entry["identity"].update(age=None, age_status="stated")
    body = {"output": [{"content": [{"type": "output_text", "text": json.dumps({"reviews": [entry]})}]}]}
    db.submissions.find_one.return_value = document
    db.post_extractions.find_one.return_value = {"_id": "post", "provider_response": body, "receipt_id": "receipt"}
    observed = []
    monkeypatch.setattr("src.multi_review_pipeline.materialize", lambda db, post, source, result, receipt: observed.append((post, result, receipt)))
    row = {"_id": "item", "source_id": "s", "source_hash": source_digest(source_from_submission(document))}
    assert process_item(db, client, {"fingerprint": "fp", "model": "m"}, row) == "complete"
    post, result, receipt = observed[0]
    assert post["normalization_events"][0]["original"] == "stated"
    assert result.reviews[0].identity.age_status == "unknown"
    assert receipt == "receipt"
    client.responses.with_raw_response.parse.assert_not_called()


def test_normalized_age_identity_stays_pending():
    from src.multi_review_pipeline import _unit_identity
    from src.durable_models import WhiskeyIdentityFacts
    db = MagicMock()
    db.review_unit_identities.find_one.return_value = None
    db.canonical_whiskeys.find.return_value = []
    facts = WhiskeyIdentityFacts(whiskey_name="Alpha", distillery="Example")
    source = SourceReview(uuid="source", review_text="Alpha")
    _unit_identity(db, {"_id": "u"}, facts, source, False, "age stated without a numeric value; identity requires review")
    stored = db.review_unit_identities.update_one.call_args.args[1]["$setOnInsert"]
    assert stored["status"] == "pending"
    assert stored["whiskey_id"] is None
    assert "numeric" in stored["reason"]
    db.canonical_whiskeys.update_one.assert_not_called()


def test_observed_phase_is_added_to_phase_coverage_and_recorded():
    import json
    from src.multi_review_pipeline import _parse_provider_body
    review = item("Alpha", "Alpha", "end")
    review["phases_described"] = []
    body = {"output": [{"content": [{"type": "output_text", "text": json.dumps({"reviews": [review]})}]}]}
    result, events = _parse_provider_body(body)
    assert [p.value for p in result.reviews[0].phases_described] == ["nose"]
    assert events[0]["field"] == "phases_described"
    assert events[0]["original"] == []


def test_receipt_response_cleanup_requires_completed_post_and_identical_response():
    from src.multi_review_pipeline import remove_duplicate_receipt_response
    db = MagicMock()
    db.post_extractions.find_one.return_value = None
    assert not remove_duplicate_receipt_response(db, "post", "receipt")
    db.request_receipts.update_one.assert_not_called()
    db.post_extractions.find_one.return_value = {"provider_response": {"output": [1]}}
    db.request_receipts.update_one.return_value.modified_count = 1
    assert remove_duplicate_receipt_response(db, "post", "receipt")
    query, update = db.request_receipts.update_one.call_args.args
    assert query == {"_id": "receipt", "post_extraction_id": "post", "raw_response": {"output": [1]}}
    assert update == {"$unset": {"raw_response": ""}}
    assert db.post_extractions.find_one.call_args.args[0]["status"] == "complete"


def test_contradictory_nas_and_numeric_age_preserves_number_for_review():
    import json
    from src.multi_review_pipeline import _parse_provider_body
    review = item("Alpha", "Alpha", "end")
    review['identity'].update(age=12, age_status='nas')
    body = {'output': [{'content': [{'type': 'output_text', 'text': json.dumps({'reviews': [review]})}]}]}
    parsed, events = _parse_provider_body(body)
    assert parsed.reviews[0].identity.age == 12
    assert parsed.reviews[0].identity.age_status == 'stated'
    assert events[0]['original'] == 'nas'
    assert 'conflicts' in events[0]['reason']
