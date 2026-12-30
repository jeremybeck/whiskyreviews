import gzip
import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from src.raw_response_archive import find_orphan, load_response, write_response


def test_roundtrip_dedup_and_checksum(tmp_path, monkeypatch):
    monkeypatch.setenv('WHISKEY_RAW_ARCHIVE_DIR', str(tmp_path))
    body = {'output': [{'type': 'message', 'text': 'whisky 🥃'}], 'usage': {'tokens': 3}}
    reference = write_response('a' * 64, body, {'_id': 'receipt'})
    assert load_response(reference)['body'] == body
    assert load_response(reference)['receipt'] == {'_id': 'receipt'}
    assert write_response('a' * 64, body) == reference
    assert find_orphan('a' * 64)[0] == reference
    path = tmp_path / reference['path']
    with gzip.open(path, 'wb') as f:
        f.write(json.dumps({'body': {'wrong': True}, 'body_sha256': reference['sha256']}).encode())
    with pytest.raises(ValueError, match='checksum'):
        load_response(reference)


def test_archive_directory_is_confined(tmp_path, monkeypatch):
    monkeypatch.setenv('WHISKEY_RAW_ARCHIVE_DIR', str(tmp_path))
    with pytest.raises(ValueError, match='outside'):
        load_response({'format': 'json-gzip-v1', 'path': '../outside', 'sha256': 'x'})


def test_missing_archive_stops_recovery_without_new_provider_call(tmp_path, monkeypatch):
    from src.multi_review_pipeline import process_item
    from src.shadow_pipeline import source_from_submission
    from src.corpus_pipeline import source_digest
    monkeypatch.setenv('WHISKEY_RAW_ARCHIVE_DIR', str(tmp_path))
    db, client = MagicMock(), MagicMock()
    document = {'_id': 's', 'selftext': 'A review'}
    db.submissions.find_one.return_value = document
    db.post_extractions.find_one.return_value = {'raw_archive': {'path': 'missing.json.gz', 'sha256': 'a', 'format': 'json-gzip-v1'}}
    row = {'_id': 'item', 'source_id': 's', 'source_hash': source_digest(source_from_submission(document))}
    with pytest.raises(FileNotFoundError):
        process_item(db, client, {'fingerprint': 'fp', 'model': 'm'}, row)
    client.responses.with_raw_response.parse.assert_not_called()


def test_orphaned_local_response_recovers_without_model_call(tmp_path, monkeypatch):
    from src.multi_review_pipeline import process_item
    from src.durable_identity import digest
    from src.corpus_pipeline import source_digest
    from src.shadow_pipeline import source_from_submission
    monkeypatch.setenv('WHISKEY_RAW_ARCHIVE_DIR', str(tmp_path))
    db, client = MagicMock(), MagicMock()
    document = {'_id': 's', 'selftext': 'A review'}
    source_hash = source_digest(source_from_submission(document))
    pid = digest({'source_post_id': 's', 'source_hash': source_hash, 'fingerprint': 'fp'})
    body = {'output': [{'content': [{'type': 'output_text', 'text': '{"reviews": []}'}]}]}
    reference = write_response(pid, body, {'_id': 'receipt', 'post_extraction_id': pid, 'model': 'm'})
    db.submissions.find_one.return_value = document
    db.post_extractions.find_one.return_value = {'_id': pid}
    db.request_receipts.find_one.return_value = None
    monkeypatch.setattr('src.multi_review_pipeline.materialize', lambda *args: None)
    monkeypatch.setattr('src.multi_review_pipeline.remove_duplicate_receipt_response', lambda *args: None)
    row = {'_id': 'item', 'source_id': 's', 'source_hash': source_hash}
    assert process_item(db, client, {'fingerprint': 'fp', 'model': 'm'}, row) == 'no_reviews'
    inserted = db.request_receipts.update_one.call_args.args[1]['$setOnInsert']
    assert inserted['raw_archive'] == reference
    client.responses.with_raw_response.parse.assert_not_called()


def test_new_provider_response_goes_to_archive_not_mongodb(tmp_path, monkeypatch):
    from src.multi_review_pipeline import _provider_response
    from src.whiskey_structures import SourceReview
    monkeypatch.setenv('WHISKEY_RAW_ARCHIVE_DIR', str(tmp_path))
    body = {'usage': {'input_tokens': 100, 'output_tokens': 10}, 'output': [
        {'content': [{'type': 'output_text', 'text': '{"reviews": []}'}]}]}
    raw = MagicMock()
    raw.http_response.json.return_value = body
    raw.http_response.headers = {'x-request-id': 'req'}
    client, db = MagicMock(), MagicMock()
    client.responses.with_raw_response.parse.return_value = raw
    parsed, receipt_id, events = _provider_response(db, client, 'b' * 64, SourceReview(uuid='s', review_text='text'), 'gpt-6-luna', 'run')
    receipt = db.request_receipts.insert_one.call_args.args[0]
    fields = db.post_extractions.update_one.call_args.args[1]['$set']
    assert parsed.reviews == [] and events == [] and receipt['_id'] == receipt_id
    assert 'raw_response' not in receipt and 'provider_response' not in fields
    assert load_response(fields['raw_archive'])['body'] == body
    assert receipt['raw_archive'] == fields['raw_archive']
