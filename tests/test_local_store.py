import pytest
from bson import ObjectId
from src.local_store import LocalStore


def test_records_roundtrip_and_replace(tmp_path):
    store = LocalStore(tmp_path)
    identifier = ObjectId()
    store.put('submissions', {'_id': identifier, 'value': 1})
    store.put('submissions', {'_id': identifier, 'value': 2})
    assert store.get('submissions', identifier) == {'_id': identifier, 'value': 2}
    assert list(store.records('submissions')) == [{'_id': identifier, 'value': 2}]


def test_exclusive_process_lock(tmp_path):
    store = LocalStore(tmp_path)
    with store.run_lock():
        with pytest.raises(RuntimeError, match='already in use'):
            with store.run_lock(): pass


def test_local_runner_recovers_archived_response_and_rebuilds_without_api(tmp_path, monkeypatch):
    import json
    from unittest.mock import MagicMock
    from src.corpus_pipeline import source_digest
    from src.durable_identity import digest
    from src.local_pipeline import LocalRepository
    from src.raw_response_archive import write_response
    from src.shadow_pipeline import source_from_submission
    monkeypatch.setenv('WHISKEY_RAW_ARCHIVE_DIR', str(tmp_path / 'archive'))
    store = LocalStore(tmp_path / 'store')
    source = {'_id': 'post', 'selftext': 'Nose: lemon. End.'}
    shash = source_digest(source_from_submission(source))
    from src.multi_review_pipeline import fingerprint
    fp = digest({'extractor': fingerprint('gpt-6-luna'), 'reuse_from_run': None, 'forced_run': None})
    run = {'_id': 'run', 'run_id': 'run', 'model': 'gpt-6-luna', 'fingerprint': fp, 'manifest_complete': True}
    item = {'_id': 'item', 'run_id': 'run', 'review_id': 'post', 'source_id': 'post', 'source_hash': shash, 'status': 'processing'}
    pid = digest({'source_post_id': 'post', 'source_hash': shash, 'fingerprint': fp})
    body = {'output': [{'content': [{'type': 'output_text', 'text': json.dumps({'reviews': [{
        'product_label': 'Example', 'identity': {'whiskey_name': 'Example', 'distillery': 'Example'},
        'tasting': {'observations': [{'phase': 'nose', 'concept_id': 'fruity.citrus.lemon'}]},
        'phases_described': ['nose'], 'source_sections': [{'start_quote': 'Nose:', 'end_quote': 'End.'}],
        'attribution_status': 'clear', 'review_reasons': []}]})}]}]}
    receipt = {'_id': 'receipt', 'post_extraction_id': pid, 'run_id': 'run', 'metrics': {'estimated_cost_usd': 0.01}}
    write_response(pid, body, receipt)
    for collection, record in [('submissions', source), ('extraction_runs', run), ('extraction_run_items', item)]: store.put(collection, record)
    repo = LocalRepository(store); client = MagicMock()
    assert repo.run(client, 'run', workers=2) == {'complete': 1}
    assert repo.rebuild_profiles('run') == 1
    assert repo.run(client, 'run', workers=2) == {'complete': 1}
    client.responses.with_raw_response.parse.assert_not_called()
    assert repo.report('run')['incurred_by_this_run_usd'] == 0.01
    assert list(store.records('review_unit_sensory_evidence'))[0]['observations'][0]['concept_id'] == 'fruity.citrus.lemon'


def test_bootstrap_is_read_only_and_verifies_nan(tmp_path):
    from unittest.mock import MagicMock
    from scripts.bootstrap_local_store import bootstrap, COLLECTIONS
    class Cursor:
        def __init__(self, rows): self.rows = rows
        def sort(self, *args): return self
        def batch_size(self, *args): return self
        def __iter__(self): return iter(self.rows)
    class Collection:
        def __init__(self, rows): self.rows = rows
        def find(self, query): return Cursor(self.rows)
        def find_one(self, query): return self.rows[0] if self.rows else None
    class DB:
        def __init__(self):
            self.rows = {k: Collection([]) for k in COLLECTIONS}
            self.rows['submissions'] = Collection([{'_id': 's', 'rating': float('nan')}])
            self.rows['extraction_runs'] = Collection([{'_id': 'r', 'run_id': 'run'}])
            self.extraction_runs = self.rows['extraction_runs']
        def __getitem__(self, name): return self.rows[name]
    store = LocalStore(tmp_path)
    result = bootstrap(DB(), store, 'run')
    assert result['status'] == 'complete'
    assert result['collections']['submissions']['count'] == 1
    assert bootstrap(DB(), store, 'run') == result
    with pytest.raises(ValueError, match='another run'):
        bootstrap(DB(), store, 'other')


def test_local_dispatch_needs_neither_mongo_nor_openai(tmp_path):
    from argparse import Namespace
    from scripts.local_workflow import dispatch
    store = LocalStore(tmp_path / 'store')
    store.put('_meta', {'_id': 'bootstrap', 'status': 'complete', 'run_id': 'r'})
    store.put('extraction_runs', {'_id': 'r', 'run_id': 'r', 'model': 'gpt-6-luna', 'fingerprint': 'fp', 'manifest_complete': True})
    store.put('extraction_run_items', {'_id': 'i', 'run_id': 'r', 'review_id': 's', 'status': 'error'})
    def forbidden(): raise AssertionError('external client must not be constructed')
    args = Namespace(store_dir=store.root, command='retry-errors', run_id='r', error_contains=None)
    assert dispatch(args, forbidden, forbidden) == 0
    assert store.get('extraction_run_items', 'i')['status'] == 'pending'
    args = Namespace(store_dir=store.root, command='profiles', run_id='r')
    assert dispatch(args, forbidden, forbidden) == 0
    args = Namespace(store_dir=store.root, command='report', run_id='r', output=tmp_path / 'reports')
    assert dispatch(args, forbidden, forbidden) == 0
    assert (args.output / 'r.json').exists()


def test_concurrent_identity_resolution_creates_one_canonical(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from src.local_pipeline import LocalRepository
    from src.durable_models import WhiskeyIdentityFacts
    from src.whiskey_structures import SourceReview
    repo = LocalRepository(LocalStore(tmp_path))
    facts = WhiskeyIdentityFacts(whiskey_name='Example 12', distillery='Example', age=12)
    source = SourceReview(uuid='s', review_text='A review')
    with ThreadPoolExecutor(max_workers=12) as pool:
        rows = list(pool.map(lambda i: repo.identity({'_id': f'unit-{i}'}, facts, source, False, None), range(30)))
    assert len({row['whiskey_id'] for row in rows}) == 1
    assert len(list(repo.store.records('canonical_whiskeys'))) == 1
    assert len(list(repo.store.records('review_unit_identities'))) == 30


def test_local_resolution_reuses_semantically_identical_distillery_name(tmp_path):
    from src.local_pipeline import LocalRepository
    from src.durable_models import WhiskeyIdentityFacts
    from src.whiskey_structures import SourceReview
    repo = LocalRepository(LocalStore(tmp_path))
    first = WhiskeyIdentityFacts(whiskey_name='Lagavulin', distillery='Lagavulin Distillery', expression='16 Year Old', age=16, abv=43)
    second = WhiskeyIdentityFacts(whiskey_name='Lagavulin', distillery='Lagavulin', expression='16', age=16, abv=43)
    source = SourceReview(uuid='s', review_text='A review')
    a = repo.identity({'_id': 'a'}, first, source, False, None)
    b = repo.identity({'_id': 'b'}, second, source, False, None)
    assert a['whiskey_id'] == b['whiskey_id']
    assert len(list(repo.store.records('canonical_whiskeys'))) == 1


def test_local_dispatch_resumes_with_twelve_workers_without_database(tmp_path):
    from argparse import Namespace
    from unittest.mock import MagicMock
    from scripts.local_workflow import dispatch
    from src.durable_identity import digest
    from src.multi_review_pipeline import fingerprint
    store = LocalStore(tmp_path / 'store')
    run_id = 'r'
    fp = digest({'extractor': fingerprint('gpt-6-luna'), 'reuse_from_run': None, 'forced_run': run_id})
    store.put('_meta', {'_id': 'bootstrap', 'status': 'complete', 'run_id': run_id})
    store.put('extraction_runs', {'_id': run_id, 'run_id': run_id, 'sample_count': 1, 'model': 'gpt-6-luna', 'limit': None,
        'force_extract': True, 'reuse_from_run': None, 'fingerprint': fp, 'manifest_complete': True})
    store.put('extraction_run_items', {'_id': 'i', 'run_id': run_id, 'review_id': 's', 'status': 'pending'})
    def forbidden(): raise AssertionError('MongoDB must not be accessed')
    client = MagicMock()
    args = Namespace(store_dir=store.root, command='run', run_id=run_id, model='gpt-6-luna', limit=None,
        force_extract=True, reuse_from_run=None, workers=12, max_cost_usd=0)
    assert dispatch(args, forbidden, lambda: client) == 0
    assert store.get('extraction_run_items', 'i')['status'] == 'pending'
    client.responses.with_raw_response.parse.assert_not_called()
