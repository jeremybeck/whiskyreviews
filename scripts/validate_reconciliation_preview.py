#!/usr/bin/env python3
"""Validate a local preview in an isolated in-memory store; make no writes."""
from __future__ import annotations
import argparse
import json
import sys
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.identity_journal import apply_assignments, apply_creations, rollback_assignments
from src.local_store import LocalStore


class MemoryStore:
    def __init__(self, data): self.data = data
    def get(self, collection, identifier): return deepcopy(self.data.get(collection, {}).get(str(identifier)))
    def records(self, collection): return iter(deepcopy(list(self.data.get(collection, {}).values())))
    def put(self, collection, record): self.data.setdefault(collection, {})[str(record['_id'])] = deepcopy(record)
    def delete(self, collection, identifier): self.data.get(collection, {}).pop(str(identifier), None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--store-dir', type=Path, default=ROOT / 'data/local_store')
    parser.add_argument('--plan', type=Path, default=ROOT / 'data/local_store/reports/identity-reconciliation.json')
    parser.add_argument('--limit', type=int, default=50, help='Maximum creation groups and assignments to validate; 0 means all')
    args = parser.parse_args()
    if args.limit < 0: parser.error('Limit must be nonnegative')
    plan = json.loads(args.plan.read_text())
    groups = plan['groups']
    creations = [g['proposed_creation'] for g in groups if g.get('proposed_creation')]
    actions = [a for group in groups for a in group['proposed_actions']]
    if args.limit: creations, actions = creations[:args.limit], actions[:args.limit]
    ids = {a['review_unit_id'] for a in actions} | {i['review_unit_id'] for p in creations for i in p['identities']}
    local = LocalStore(args.store_dir)
    with local.run_lock():
        canonical = {str(r['_id']): r for r in local.records('canonical_whiskeys')}
        identities = {str(r['_id']): r for r in local.records('review_unit_identities') if r['review_unit_id'] in ids}
        profiles = {str(r['_id']): r for r in local.records('whiskey_sensory_profiles')}
    before = {'canonical_whiskeys': canonical, 'review_unit_identities': identities, 'whiskey_sensory_profiles': profiles}
    memory = MemoryStore(deepcopy(before))
    if actions: apply_assignments(memory, 'assignments', actions)
    if creations: apply_creations(memory, 'creations', creations)
    if creations: rollback_assignments(memory, 'creations')
    if actions: rollback_assignments(memory, 'assignments')
    for collection, rows in before.items():
        if memory.data.get(collection, {}) != rows: raise AssertionError(f'Rollback mismatch in {collection}')
    print(json.dumps({'validated_assignments': len(actions), 'validated_creations': len(creations),
                      'creation_reviews': sum(len(p['identities']) for p in creations), 'rollback_verified': True}, indent=2))


if __name__ == '__main__': main()
