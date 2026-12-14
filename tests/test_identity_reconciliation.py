from types import SimpleNamespace
import json
import subprocess
import sys
from pathlib import Path

from src.durable_identity import signature
from src.durable_models import WhiskeyIdentityFacts
from src.identity_reconciliation import preview, duplicate_candidates
from src.identity_scoring import score_pairs, audit_summary
from src.local_store import LocalStore


def test_preview_is_stable_and_only_proposes_safe_exact_match():
    facts = WhiskeyIdentityFacts(whiskey_name='Ardbeg', distillery='Ardbeg', expression='10', age=10)
    row = {'_id': 'u', 'review_unit_id': 'u', 'status': 'pending', 'reason': 'country and region conflict', 'facts': facts.model_dump(mode='json')}
    canonical = {'_id': 'c', 'whiskey_id': 'w', 'signature': signature(facts), 'facts': row['facts'], 'normalized_aliases': ['ardbeg']}
    result = preview([row], [canonical])
    assert result == preview([row], [canonical])
    assert result['summary']['proposed_assignments'] == 1
    assert result['groups'][0]['proposed_actions'][0]['whiskey_id'] == 'w'
    row['reason'] = 'ambiguous segmentation'
    assert preview([row], [canonical])['summary']['proposed_assignments'] == 0


def test_preview_normalizes_distillery_suffix_without_ignoring_release_details():
    facts = WhiskeyIdentityFacts(whiskey_name='Lagavulin', expression='16', distillery='Lagavulin', age=16, abv=43)
    target = facts.model_copy(update={'distillery': 'Lagavulin Distillery', 'expression': '16 Year Old'})
    row = {'_id': 'u', 'review_unit_id': 'u', 'status': 'pending', 'reason': 'conflicting alias requires review', 'facts': facts.model_dump(mode='json')}
    canonical = {'_id': 'c', 'whiskey_id': 'w', 'signature': signature(target), 'facts': target.model_dump(mode='json'), 'normalized_aliases': ['lagavulin']}
    result = preview([row], [canonical])
    assert result['summary']['proposed_assignments'] == 1
    row['facts']['abv'] = None
    assert preview([row], [canonical])['summary']['proposed_assignments'] == 0


def test_ambiguous_normalized_canonicals_are_not_proposed():
    facts = WhiskeyIdentityFacts(whiskey_name='Lagavulin', distillery='Lagavulin', expression='16', age=16)
    row = {'_id': 'u', 'review_unit_id': 'u', 'status': 'pending', 'reason': 'conflicting alias requires review', 'facts': facts.model_dump(mode='json')}
    def canonical(identifier, name):
        target = facts.model_copy(update={'distillery': name})
        return {'_id': identifier, 'whiskey_id': identifier, 'signature': signature(target), 'facts': target.model_dump(mode='json'), 'normalized_aliases': ['lagavulin']}
    result = preview([row], [canonical('a', 'Lagavulin'), canonical('b', 'Lagavulin Distillery')])
    assert result['summary']['proposed_assignments'] == 0
    assert result['groups'][0]['classification'] == 'multiple_compatible_candidates'


def test_preview_groups_distinct_release_across_nonsignature_metadata():
    base = WhiskeyIdentityFacts(whiskey_name='Sample', distillery='Sample', expression='12', age=12, abv=40)
    existing = WhiskeyIdentityFacts(whiskey_name='Sample', distillery='Sample', expression='18', age=18, abv=43)
    rows = []
    for uid, blend in [('a', None), ('b', False)]:
        f = base.model_copy(update={'is_blend': blend})
        if uid == 'b': f = f.model_copy(update={'distillery': 'Sample Distillery', 'expression': '12yo'})
        rows.append({'_id': uid, 'review_unit_id': uid, 'status': 'pending', 'whiskey_id': None,
                     'reason': 'conflicting alias requires review', 'facts': f.model_dump(mode='json')})
    canonical = {'_id': 'c', 'whiskey_id': 'old', 'signature': signature(existing), 'facts': existing.model_dump(mode='json'), 'normalized_aliases': ['sample']}
    report = preview(rows, [canonical])
    proposals = [g['proposed_creation'] for g in report['groups'] if g['proposed_creation']]
    assert len(proposals) == 1
    assert len(proposals[0]['identities']) == 2
    assert report['summary']['proposed_creations_reviews'] == 2


def test_preview_refuses_separating_unproven_release_variants():
    a = WhiskeyIdentityFacts(whiskey_name='Sample', distillery='Sample', expression='12', age=12, abv=40)
    b = WhiskeyIdentityFacts(whiskey_name='Sample', distillery='Sample', expression='12', age=12, abv=None)
    rows = [{'_id': uid, 'review_unit_id': uid, 'status': 'pending', 'whiskey_id': None,
             'reason': 'fuzzy-only name match requires review', 'facts': f.model_dump(mode='json')}
            for uid, f in [('a', a), ('b', b)]]
    report = preview(rows, [])
    proposals = [g['proposed_creation'] for g in report['groups'] if g['proposed_creation']]
    assert len(proposals) == 1
    assert len(proposals[0]['identities']) == 1
    assert report['summary']['creation_pending_ambiguity'] == 1


def test_scoring_caches_and_never_assigns(tmp_path):
    class API:
        calls = 0
        def create(self, **kwargs):
            self.calls += 1
            return {'answers': [{'name': 'same_release', 'probability': 0.9}], 'usage': {'input_tokens': 100}}
    api = API()
    store = LocalStore(tmp_path)
    pair = {'left': {'whiskey_name': 'A', 'distillery': 'A'}, 'right': {'whiskey_name': 'A', 'distillery': 'A'}}
    result = score_pairs(store, SimpleNamespace(decisions=api), [pair])
    assert result['calls'] == 1 and result['estimated_cost_usd'] > 0
    assert result['results'][0]['assignment_eligible'] is False
    assert score_pairs(store, SimpleNamespace(decisions=api), [pair])['calls'] == 0
    assert api.calls == 1


def test_scoring_skips_conflicting_release(tmp_path):
    store = LocalStore(tmp_path)
    client = SimpleNamespace(decisions=SimpleNamespace(create=lambda **kw: (_ for _ in ()).throw(AssertionError())))
    pair = {'left': {'whiskey_name': 'A', 'age': 10}, 'right': {'whiskey_name': 'A', 'age': 12}}
    assert score_pairs(store, client, [pair])['calls'] == 0


def test_duplicate_candidates_require_shared_producer_and_no_conflict():
    def row(identifier, age, producer='A'):
        return {'whiskey_id': identifier, 'normalized_aliases': ['example'], 'facts': {'whiskey_name': 'Example', 'distillery': producer, 'age': age}}
    result = duplicate_candidates([row('a', 10), row('b', None), row('c', 12), row('d', 10, 'B')])
    assert {(p['source_whiskey_id'], p['target_whiskey_id']) for p in result['pairs']} == {('a', 'b'), ('b', 'c')}


def test_audit_without_labels_never_enables_automatic_matching():
    result = audit_summary([{'score_id': 'x', 'probability': .99, 'human_match': None}])
    assert result['labeled'] == 0
    assert result['holdout']['minimum_gate_met'] is False
    assert result['calibrated_for_automatic_assignment'] is False


def test_cli_preview_apply_and_rollback(tmp_path):
    store = LocalStore(tmp_path)
    facts = WhiskeyIdentityFacts(whiskey_name='Example', distillery='Example')
    identity = {'_id': 'u', 'review_unit_id': 'u', 'status': 'pending', 'reason': 'country and region conflict', 'whiskey_id': None, 'facts': facts.model_dump(mode='json')}
    canonical = {'_id': 'c', 'whiskey_id': 'w', 'signature': signature(facts), 'facts': identity['facts'], 'normalized_aliases': ['example']}
    store.put('review_unit_identities', identity)
    store.put('canonical_whiskeys', canonical)
    script = Path(__file__).resolve().parents[1] / 'scripts/reconcile_whiskey_identities.py'
    command = [sys.executable, str(script), '--store-dir', str(tmp_path)]
    plan = tmp_path / 'plan.json'
    subprocess.run(command + ['preview', '--output', str(plan)], check=True, capture_output=True, text=True)
    applied = subprocess.run(command + ['apply', str(plan), '--all-proposed'], check=True, capture_output=True, text=True)
    operation_id = json.loads(applied.stdout)['operation_id']
    assert store.get('review_unit_identities', 'u')['whiskey_id'] == 'w'
    subprocess.run(command + ['rollback', operation_id], check=True, capture_output=True, text=True)
    assert store.get('review_unit_identities', 'u') == identity
