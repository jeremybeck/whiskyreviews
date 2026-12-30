from copy import deepcopy
import json
import subprocess
import sys
from pathlib import Path

from src.corpus_pipeline import source_digest
from src.durable_models import WhiskeyIdentityFacts
from src.expression_profiles import build_expression_profiles
from src.identity_expressions import preview_expressions
from src.shadow_pipeline import source_from_submission


def dataset():
    run = {'run_id': 'run', 'model': 'gpt-6-luna', 'fingerprint': 'fp'}
    submissions, items, identities, units, evidence = [], [], [], [], []
    for uid, abv in [('1', 40), ('2', 46)]:
        post = {'_id': 'post-' + uid, 'selftext': 'Lemon on the nose.'}
        source_hash = source_digest(source_from_submission(post))
        unit = {'_id': uid, 'source_post_id': post['_id'], 'source_hash': source_hash,
                'post_extraction_id': 'extract-' + uid, 'attribution_status': 'clear'}
        facts = WhiskeyIdentityFacts(whiskey_name='Sample', distillery='Sample', expression='12', age=12, abv=abv)
        identity = {'_id': uid, 'review_unit_id': uid, 'source_post_id': post['_id'], 'status': 'pending',
                    'reason': 'possible match has missing release details', 'facts': facts.model_dump(mode='json')}
        ev = {'review_unit_id': uid, 'post_extraction_id': unit['post_extraction_id'], 'source_hash': source_hash,
              'model': run['model'], 'fingerprint': run['fingerprint'], 'ontology_version': 'whiskey-tasting-v1',
              'observations': [{'phase': 'nose', 'concept_id': 'fruity.citrus.lemon'}], 'core_axes': {}, 'phases_described': ['nose']}
        submissions.append(post); units.append(unit); identities.append(identity); evidence.append(ev)
        items.append({'run_id': 'run', 'source_id': post['_id'], 'post_extraction_id': unit['post_extraction_id'],
                      'source_hash': source_hash, 'status': 'complete'})
    snapshot = preview_expressions(identities, units)
    return snapshot, run, items, submissions, identities, units, evidence


def test_profiles_pool_expression_without_resolving_releases():
    args = dataset()
    report = build_expression_profiles(*args)
    assert report['summary']['included_reviews'] == 2
    assert report['profiles'][0]['review_count'] == 2
    assert report['profiles'][0]['concepts'][0]['phase'] == 'nose'
    assert all(i['status'] == 'pending' for i in args[4])


def test_profiles_skip_changed_source_and_identity():
    args = list(dataset())
    args[3] = deepcopy(args[3]); args[3][0]['selftext'] = 'Changed source.'
    args[4] = deepcopy(args[4]); args[4][1]['facts']['expression'] = 'Different'
    report = build_expression_profiles(*args)
    assert report['summary']['stale_or_missing_sources'] == 1
    assert report['summary']['stale_expression_links'] == 1
    assert not report['profiles']


def test_expression_profile_excludes_multiple_units_from_one_post():
    snapshot, run, items, submissions, identities, units, evidence = dataset()
    units[1].update(source_post_id=units[0]['source_post_id'], source_hash=units[0]['source_hash'], post_extraction_id=units[0]['post_extraction_id'])
    identities[1]['source_post_id'] = units[0]['source_post_id']
    evidence[1].update(source_hash=units[0]['source_hash'], post_extraction_id=units[0]['post_extraction_id'])
    snapshot = preview_expressions(identities, units)
    report = build_expression_profiles(snapshot, run, items[:1], submissions[:1], identities, units, evidence)
    assert report['summary']['excluded_duplicate_post_units'] == 2
    assert not report['profiles']


def test_name_only_profiles_require_explicit_opt_in():
    _, run, items, submissions, identities, units, evidence = dataset()
    for identity in identities:
        identity['facts'].update(distillery=None, country='Scotland', whiskey_type='Scotch')
        identity['reason'] = 'missing product name or producer'
    snapshot = preview_expressions(identities, units)
    args = (snapshot, run, items, submissions, identities, units, evidence)
    assert not build_expression_profiles(*args)['profiles']
    report = build_expression_profiles(*args, include_provisional=True)
    assert report['summary']['included_provisional_reviews'] == 2
    assert report['profiles'][0]['match_level'] == 'name_only'


def test_expression_cli_builds_local_artifacts_without_credentials(tmp_path, monkeypatch):
    from src.local_store import LocalStore
    _, run, items, submissions, identities, units, evidence = dataset()
    store = LocalStore(tmp_path / 'store')
    store.put('extraction_runs', {'_id': 'run', **run})
    for collection, rows in [('extraction_run_items', items), ('submissions', submissions),
                             ('review_unit_identities', identities), ('review_units', units),
                             ('review_unit_sensory_evidence', evidence)]:
        for i, row in enumerate(rows): store.put(collection, {'_id': row.get('_id', str(i)), **row})
    monkeypatch.delenv('whiskey_key', raising=False)
    script = Path(__file__).resolve().parents[1] / 'scripts/reconcile_whiskey_identities.py'
    command = [sys.executable, str(script), '--store-dir', str(store.root)]
    snapshot, profiles, examples = tmp_path / 'snapshot.json', tmp_path / 'profiles.json', tmp_path / 'examples.md'
    subprocess.run(command + ['expressions', '--output', str(snapshot)], check=True, capture_output=True, text=True)
    subprocess.run(command + ['expression-profiles', '--run-id', 'run', '--snapshot', str(snapshot),
                              '--output', str(profiles), '--examples', str(examples)], check=True, capture_output=True, text=True)
    assert json.loads(profiles.read_text())['summary']['included_pending_reviews'] == 2
    assert 'Sample 12' in examples.read_text()
