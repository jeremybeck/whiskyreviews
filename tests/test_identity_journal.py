import pytest
from src.durable_identity import digest, signature
from src.durable_models import WhiskeyIdentityFacts
from src.identity_journal import apply_assignments, apply_creation, apply_creations, apply_merges, rollback_assignments
from src.local_store import LocalStore


def test_assignment_idempotent_and_rollback(tmp_path):
    store = LocalStore(tmp_path)
    facts = WhiskeyIdentityFacts(whiskey_name='A', distillery='A')
    old = {'_id': 'unit', 'review_unit_id': 'unit', 'status': 'pending', 'reason': 'country and region conflict', 'facts': facts.model_dump(mode='json'), 'whiskey_id': None}
    canonical = {'_id': 'canonical', 'whiskey_id': 'w', 'signature': signature(facts), 'facts': facts.model_dump(mode='json')}
    profile = {'_id': 'profile', 'evidence_ids': ['unit'], 'stale': False}
    for coll, row in [('review_unit_identities', old), ('canonical_whiskeys', canonical), ('whiskey_sensory_profiles', profile)]: store.put(coll, row)
    action = {'review_unit_id': 'unit', 'whiskey_id': 'w', 'expected_identity_hash': digest(old), 'expected_canonical_hash': digest(canonical)}
    assert apply_assignments(store, 'plan', [action])['status'] == 'applied'
    assert apply_assignments(store, 'plan', [action])['status'] == 'applied'
    assert store.get('whiskey_sensory_profiles', 'profile')['stale']
    assert rollback_assignments(store, 'plan')['status'] == 'rolled_back'
    assert store.get('review_unit_identities', 'unit') == old
    assert store.get('whiskey_sensory_profiles', 'profile') == profile


def test_stale_action_rejected(tmp_path):
    store = LocalStore(tmp_path)
    store.put('review_unit_identities', {'_id': 'u', 'review_unit_id': 'u', 'status': 'pending'})
    store.put('canonical_whiskeys', {'_id': 'c', 'whiskey_id': 'w'})
    with pytest.raises(ValueError, match='Stale'):
        apply_assignments(store, 'plan', [{'review_unit_id': 'u', 'whiskey_id': 'w', 'expected_identity_hash': 'old', 'expected_canonical_hash': 'old'}])


def test_merge_reassigns_and_rolls_back_without_touching_evidence(tmp_path):
    store = LocalStore(tmp_path)
    left = {'_id': 'a', 'whiskey_id': 'a', 'facts': {'whiskey_name': 'A'}, 'aliases': ['A'], 'normalized_aliases': ['a']}
    right = {'_id': 'b', 'whiskey_id': 'b', 'facts': {'whiskey_name': 'A'}, 'aliases': ['A2'], 'normalized_aliases': ['a2']}
    identity = {'_id': 'u', 'review_unit_id': 'u', 'whiskey_id': 'a', 'status': 'resolved'}
    profile = {'_id': 'p', 'whiskey_id': 'b', 'stale': False}
    for coll, row in [('canonical_whiskeys', left), ('canonical_whiskeys', right), ('review_unit_identities', identity), ('whiskey_sensory_profiles', profile)]: store.put(coll, row)
    action = {'source_whiskey_id': 'a', 'target_whiskey_id': 'b', 'expected_source_hash': digest(left), 'expected_target_hash': digest(right)}
    assert apply_merges(store, 'merge', [action])['status'] == 'applied'
    assert apply_merges(store, 'merge', [action])['status'] == 'applied'
    assert store.get('canonical_whiskeys', 'a')['redirect_to'] == 'b'
    assert store.get('review_unit_identities', 'u')['whiskey_id'] == 'b'
    assert store.get('whiskey_sensory_profiles', 'p')['stale']
    rollback_assignments(store, 'merge')
    assert store.get('canonical_whiskeys', 'a') == left
    assert store.get('review_unit_identities', 'u') == identity


def test_create_is_reversible_and_rechecks_existing_candidates(tmp_path):
    store = LocalStore(tmp_path)
    facts = WhiskeyIdentityFacts(whiskey_name='Unique bottle', distillery='Unique producer')
    row = {'_id': 'u', 'review_unit_id': 'u', 'status': 'pending', 'reason': 'country and region conflict', 'whiskey_id': None, 'facts': facts.model_dump(mode='json')}
    store.put('review_unit_identities', row)
    proposal = {'facts': row['facts'], 'identities': [{'review_unit_id': 'u', 'expected_identity_hash': digest(row)}]}
    apply_creation(store, 'creation', proposal)
    apply_creation(store, 'creation', proposal)
    assert store.get('canonical_whiskeys', signature(facts))['whiskey_id'] == store.get('review_unit_identities', 'u')['whiskey_id']
    rollback_assignments(store, 'creation')
    assert store.get('canonical_whiskeys', signature(facts)) is None
    assert store.get('review_unit_identities', 'u') == row
    canonical = {'_id': 'other', 'whiskey_id': 'other', 'signature': 'other', 'facts': facts.model_copy(update={'whiskey_name': 'Unique bottles'}).model_dump(mode='json')}
    store.put('canonical_whiskeys', canonical)
    with pytest.raises(ValueError, match='possible existing'):
        apply_creation(store, 'blocked', proposal)


def test_distinct_release_batch_is_resumable_and_reversible(tmp_path):
    store = LocalStore(tmp_path)
    old = WhiskeyIdentityFacts(whiskey_name='Sample', distillery='Sample', expression='18', age=18)
    store.put('canonical_whiskeys', {'_id': signature(old), 'signature': signature(old), 'whiskey_id': 'old', 'facts': old.model_dump(mode='json'), 'normalized_aliases': ['sample']})
    proposals = []
    for uid, age in [('u', 12), ('v', 15)]:
        facts = WhiskeyIdentityFacts(whiskey_name='Sample', distillery='Sample', expression=str(age), age=age)
        row = {'_id': uid, 'review_unit_id': uid, 'status': 'pending', 'whiskey_id': None, 'reason': 'conflicting alias requires review', 'facts': facts.model_dump(mode='json')}
        store.put('review_unit_identities', row)
        proposals.append({'kind': 'distinct_release', 'facts': row['facts'], 'identities': [{'review_unit_id': uid, 'expected_identity_hash': digest(row)}]})
    assert apply_creations(store, 'batch', proposals)['status'] == 'applied'
    assert apply_creations(store, 'batch', proposals)['status'] == 'applied'
    assert len(list(store.records('canonical_whiskeys'))) == 3
    rollback_assignments(store, 'batch')
    assert len(list(store.records('canonical_whiskeys'))) == 1
    assert store.get('review_unit_identities', 'u')['status'] == 'pending'


def test_distinct_release_batch_resumes_after_partial_write(tmp_path, monkeypatch):
    store = LocalStore(tmp_path)
    facts = WhiskeyIdentityFacts(whiskey_name='Sample', distillery='Sample', expression='12', age=12)
    row = {'_id': 'u', 'review_unit_id': 'u', 'status': 'pending', 'whiskey_id': None, 'reason': 'fuzzy-only name match requires review', 'facts': facts.model_dump(mode='json')}
    store.put('review_unit_identities', row)
    proposals = [{'kind': 'distinct_release', 'facts': row['facts'], 'identities': [{'review_unit_id': 'u', 'expected_identity_hash': digest(row)}]}]
    original_put = store.put
    def interrupted(collection, record):
        if collection == 'review_unit_identities': raise RuntimeError('interrupted')
        return original_put(collection, record)
    monkeypatch.setattr(store, 'put', interrupted)
    with pytest.raises(RuntimeError, match='interrupted'):
        apply_creations(store, 'batch', proposals)
    assert store.get('canonical_whiskeys', signature(facts)) is not None
    monkeypatch.setattr(store, 'put', original_put)
    assert apply_creations(store, 'batch', proposals)['status'] == 'applied'
    rollback_assignments(store, 'batch')
    assert store.get('canonical_whiskeys', signature(facts)) is None
    assert store.get('review_unit_identities', 'u') == row
