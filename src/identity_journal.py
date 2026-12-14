"""Reversible local identity changes with stale-state checks."""
from __future__ import annotations

from copy import deepcopy
from typing import Any

from .durable_identity import digest, now
from .local_store import LocalStore


def _fingerprint(row: dict) -> str:
    return digest(row)


def apply_assignments(store: LocalStore, plan_id: str, actions: list[dict[str, Any]]) -> dict:
    """Apply explicit review-unit assignments. Caller holds the store lock."""
    if len({a['review_unit_id'] for a in actions}) != len(actions):
        raise ValueError('Duplicate review-unit action')
    journal = store.get('identity_journals', plan_id)
    action_hash = digest(actions)
    if journal:
        if journal['action_hash'] != action_hash: raise ValueError('Plan ID already has different actions')
        if journal['status'] == 'rolled_back': raise ValueError('Plan has already been rolled back')
    else:
        canonicals = {c['whiskey_id']: c for c in store.records('canonical_whiskeys')}
        identities = {i['review_unit_id']: i for i in store.records('review_unit_identities')}
        from collections import defaultdict
        from .identity_rules import normalize
        canonical_names = defaultdict(list)
        for canonical in canonicals.values():
            if not canonical.get('redirect_to'):
                canonical_names[normalize(canonical.get('facts', {}).get('whiskey_name'))].append(canonical)
        entries = []
        for action in actions:
            current = identities.get(action['review_unit_id'])
            if current is None or action['whiskey_id'] not in canonicals: raise ValueError('Unknown identity or canonical whiskey')
            if _fingerprint(current) != action['expected_identity_hash']: raise ValueError('Stale identity; regenerate the preview')
            if _fingerprint(canonicals[action['whiskey_id']]) != action['expected_canonical_hash']: raise ValueError('Stale canonical; regenerate the preview')
            from .durable_identity import compatible, signature, valid_country_region
            from .durable_models import WhiskeyIdentityFacts
            from .identity_rules import compare, has_identity_anchor, semantic_exact
            facts = WhiskeyIdentityFacts.model_validate(current.get('facts', {}))
            canonical = canonicals[action['whiskey_id']]
            target = WhiskeyIdentityFacts.model_validate(canonical.get('facts', {}))
            allowed_reasons = {'country and region conflict', 'possible match has missing release details', 'possible match has missing identity or release details',
                               'conflicting alias requires review', 'same alias has conflicting identity or release details', 'fuzzy-only name match requires review'}
            exact = semantic_exact(facts, target)
            if (current.get('status') != 'pending' or current.get('reason') not in allowed_reasons or facts.multiple_products
                    or not has_identity_anchor(facts) or not valid_country_region(facts)
                    or not (exact or compare(facts, target).safe_match) or canonical.get('redirect_to')):
                raise ValueError('Assignment does not satisfy the current reconciliation rules')
            if sum(semantic_exact(facts, WhiskeyIdentityFacts.model_validate(c['facts']))
                   for c in canonical_names[normalize(facts.whiskey_name)]) != 1:
                raise ValueError('Assignment is no longer unambiguous; regenerate the preview')
            after = deepcopy(current)
            after.setdefault('history', []).append({'at': now(), 'previous_whiskey_id': current.get('whiskey_id'),
                'previous_status': current.get('status'), 'previous_facts': current.get('facts'), 'method': 'reconciliation', 'plan_id': plan_id})
            after.update(whiskey_id=action['whiskey_id'], status='resolved', reason=None, method='reconciliation')
            entries.append({'before': current, 'after': after})
        affected = {e['after']['review_unit_id'] for e in entries}
        whiskey_ids = {e[side].get('whiskey_id') for e in entries for side in ('before', 'after')} - {None}
        profiles = []
        for profile in store.records('whiskey_sensory_profiles'):
            if affected.intersection(profile.get('evidence_ids', [])) or profile.get('whiskey_id') in whiskey_ids:
                after = deepcopy(profile); after['stale'] = True
                profiles.append({'before': profile, 'after': after})
        journal = {'_id': plan_id, 'status': 'prepared', 'action_hash': action_hash, 'entries': entries, 'profiles': profiles, 'created_at': now()}
        store.put('identity_journals', journal)
    for collection, entries in (('review_unit_identities', journal['entries']), ('whiskey_sensory_profiles', journal['profiles'])):
        for entry in entries:
            current = store.get(collection, entry['before']['_id'])
            if current == entry['after']: continue
            if current != entry['before']: raise ValueError('Record changed while applying plan')
            store.put(collection, entry['after'])
    journal['status'] = 'applied'; store.put('identity_journals', journal)
    return journal


def rollback_assignments(store: LocalStore, plan_id: str) -> dict:
    """Rollback only if all affected records still match the journal's after state."""
    journal = store.get('identity_journals', plan_id)
    if not journal or journal['status'] not in ('applied', 'rolling_back'): raise ValueError('Plan is not applied')
    batches = journal.get('collections') or [('review_unit_identities', journal['entries']), ('whiskey_sensory_profiles', journal['profiles'])]
    for collection, entries in batches:
        for entry in entries:
            current = store.get(collection, entry['after']['_id'])
            if current != entry['after'] and not (journal['status'] == 'rolling_back' and current == entry['before']):
                raise ValueError('Cannot rollback: affected record changed')
    journal['status'] = 'rolling_back'; store.put('identity_journals', journal)
    for collection, entries in batches:
        for entry in entries:
            if entry['before'] is None: store.delete(collection, entry['after']['_id'])
            else: store.put(collection, entry['before'])
    journal['status'] = 'rolled_back'; store.put('identity_journals', journal)
    return journal


def apply_creation(store: LocalStore, operation_id: str, proposal: dict) -> dict:
    """Create one inspected canonical and assign its identical pending units."""
    if proposal.get('kind') == 'distinct_release':
        return apply_creations(store, operation_id, [proposal])
    from uuid import NAMESPACE_URL, uuid5
    from thefuzz import fuzz
    from .durable_identity import compatible, normalise, signature, valid_country_region
    from .durable_models import WhiskeyIdentityFacts
    from .identity_rules import fuzzy_release_conflict, has_identity_anchor, normalize_producer

    action_hash = digest(proposal)
    journal = store.get('identity_journals', operation_id)
    if journal:
        if journal['action_hash'] != action_hash or journal['status'] == 'rolled_back': raise ValueError('Operation ID already used')
    else:
        facts = WhiskeyIdentityFacts.model_validate(proposal['facts'])
        if not valid_country_region(facts) or facts.multiple_products or not has_identity_anchor(facts):
            raise ValueError('Insufficient or conflicting product facts')
        sig = signature(facts)
        canonicals = list(store.records('canonical_whiskeys'))
        for candidate in canonicals:
            if candidate.get('signature') == sig: raise ValueError('Canonical signature already exists')
            if candidate.get('redirect_to'): continue
            other = WhiskeyIdentityFacts.model_validate(candidate.get('facts', {}))
            same_producer = any(normalize_producer(getattr(facts, field), field) and normalize_producer(getattr(facts, field), field) == normalize_producer(getattr(other, field), field) for field in ('distillery', 'bottler'))
            names_close = fuzz.token_sort_ratio(normalise(facts.whiskey_name), normalise(other.whiskey_name)) >= 85
            if same_producer and names_close and not fuzzy_release_conflict(facts, other):
                raise ValueError('A possible existing product requires review')
            if normalise(facts.whiskey_name) in candidate.get('normalized_aliases', []) and compatible(facts, other):
                raise ValueError('A compatible alias already exists')
        whiskey_id = str(uuid5(NAMESPACE_URL, 'whiskey-canonical:' + sig))
        if any(row.get('whiskey_id') == whiskey_id for row in canonicals): raise ValueError('Canonical ID already exists')
        canonical = {'_id': sig, 'signature': sig, 'whiskey_id': whiskey_id, 'facts': facts.model_dump(mode='json'),
                     'aliases': [facts.whiskey_name], 'normalized_aliases': [normalise(facts.whiskey_name)],
                     'provenance': [{'collection': 'review_unit_identities', 'document_id': i['review_unit_id']} for i in proposal['identities']],
                     'history': [{'at': now(), 'method': 'reconciliation_create', 'operation_id': operation_id}]}
        entries = []
        if len({item['review_unit_id'] for item in proposal['identities']}) != len(proposal['identities']):
            raise ValueError('Duplicate identity in proposal')
        for item in proposal['identities']:
            current = store.get('review_unit_identities', item['review_unit_id'])
            if not current or digest(current) != item['expected_identity_hash']: raise ValueError('Stale identity; regenerate preview')
            if current.get('status') != 'pending' or current.get('whiskey_id') is not None or current.get('reason') != 'country and region conflict' or current.get('facts') != proposal['facts']:
                raise ValueError('Identity is not eligible for creation')
            after = deepcopy(current)
            after.setdefault('history', []).append({'at': now(), 'previous_whiskey_id': current.get('whiskey_id'), 'previous_status': current.get('status'), 'method': 'reconciliation_create', 'operation_id': operation_id})
            after.update(whiskey_id=whiskey_id, status='resolved', reason=None, method='reconciliation_create')
            entries.append({'before': current, 'after': after})
        if not entries: raise ValueError('No identities selected')
        batches = [('canonical_whiskeys', [{'before': None, 'after': canonical}]), ('review_unit_identities', entries)]
        journal = {'_id': operation_id, 'status': 'prepared', 'action_hash': action_hash, 'collections': batches, 'created_at': now()}
        store.put('identity_journals', journal)
    for collection, entries in journal['collections']:
        for entry in entries:
            current = store.get(collection, entry['after']['_id'])
            if current == entry['after']: continue
            if current != entry['before']: raise ValueError('Record changed while creating canonical')
            store.put(collection, entry['after'])
    journal['status'] = 'applied'; store.put('identity_journals', journal)
    return journal


def apply_creations(store: LocalStore, operation_id: str, proposals: list[dict]) -> dict:
    """Create an explicitly selected set using one scan and a reversible journal."""
    from collections import defaultdict
    from uuid import NAMESPACE_URL, uuid5
    from .durable_identity import normalise, signature, valid_country_region
    from .durable_models import WhiskeyIdentityFacts
    from .identity_reconciliation import _related_candidates
    from .identity_rules import fuzzy_release_conflict, has_identity_anchor, normalize_producer, semantic_exact

    action_hash = digest(proposals)
    journal = store.get('identity_journals', operation_id)
    if journal:
        if journal['action_hash'] != action_hash or journal['status'] == 'rolled_back': raise ValueError('Operation ID already used')
    else:
        if not proposals: raise ValueError('No creation proposals selected')
        aliases, producers = defaultdict(list), defaultdict(list)
        canonicals = list(store.records('canonical_whiskeys'))
        signatures = {row.get('signature') for row in canonicals}
        whiskey_ids = {row.get('whiskey_id') for row in canonicals}
        def index(row):
            if row.get('redirect_to'): return
            for alias in row.get('normalized_aliases', []): aliases[alias].append(row)
            for field in ('distillery', 'bottler'):
                key = normalize_producer(row.get('facts', {}).get(field), field)
                if key: producers[(field, key)].append(row)
        for row in canonicals: index(row)
        identities = {row['review_unit_id']: row for row in store.records('review_unit_identities')}
        canonical_entries, identity_entries, seen_units = [], [], set()
        allowed = {'conflicting alias requires review', 'fuzzy-only name match requires review', 'country and region conflict'}
        for proposal in proposals:
            if proposal.get('kind') != 'distinct_release': raise ValueError('Unsupported creation proposal')
            facts = WhiskeyIdentityFacts.model_validate(proposal['facts'])
            if (not has_identity_anchor(facts) or not valid_country_region(facts) or facts.multiple_products
                    or not any((facts.expression, facts.age is not None, facts.batch, facts.vintage_year, facts.bottling_year))):
                raise ValueError('Insufficient or conflicting product facts')
            sig = signature(facts)
            if sig in signatures or store.get('canonical_whiskeys', sig) is not None:
                raise ValueError('Canonical signature already exists; regenerate the preview')
            for candidate in _related_candidates(facts, aliases, producers):
                other = WhiskeyIdentityFacts.model_validate(candidate['facts'])
                if not fuzzy_release_conflict(facts, other): raise ValueError('An existing or selected product may be the same release')
            whiskey_id = str(uuid5(NAMESPACE_URL, 'whiskey-canonical:' + sig))
            if whiskey_id in whiskey_ids: raise ValueError('Canonical ID already exists')
            items = proposal['identities']
            if not items: raise ValueError('No identities selected')
            distinct_facts = {}
            for item in items:
                uid = item['review_unit_id']
                if uid in seen_units: raise ValueError('Duplicate identity in selected proposals')
                seen_units.add(uid)
                current = identities.get(uid)
                if not current or digest(current) != item['expected_identity_hash']: raise ValueError('Stale identity; regenerate the preview')
                current_facts = WhiskeyIdentityFacts.model_validate(current.get('facts', {}))
                if (current.get('status') != 'pending' or current.get('whiskey_id') is not None or current.get('reason') not in allowed
                        or not semantic_exact(facts, current_facts)):
                    raise ValueError('Identity is not eligible for creation')
                distinct_facts[digest(current['facts'])] = current_facts
                after = deepcopy(current)
                after.setdefault('history', []).append({'at': now(), 'previous_whiskey_id': current.get('whiskey_id'),
                    'previous_status': current.get('status'), 'method': 'reconciliation_create', 'operation_id': operation_id})
                after.update(whiskey_id=whiskey_id, status='resolved', reason=None, method='reconciliation_create')
                identity_entries.append({'before': current, 'after': after})
            variants = list(distinct_facts.values())
            if any(not semantic_exact(a, b) for i, a in enumerate(variants) for b in variants[i+1:]):
                raise ValueError('Conflicting identity facts within creation group')
            canonical = {'_id': sig, 'signature': sig, 'whiskey_id': whiskey_id, 'facts': facts.model_dump(mode='json'),
                'aliases': [facts.whiskey_name], 'normalized_aliases': [normalise(facts.whiskey_name)],
                'provenance': [{'collection': 'review_unit_identities', 'document_id': item['review_unit_id']} for item in items],
                'history': [{'at': now(), 'method': 'reconciliation_create', 'operation_id': operation_id}]}
            canonical_entries.append({'before': None, 'after': canonical})
            signatures.add(sig); whiskey_ids.add(whiskey_id); index(canonical)
        journal = {'_id': operation_id, 'status': 'prepared', 'action_hash': action_hash,
                   'collections': [('canonical_whiskeys', canonical_entries), ('review_unit_identities', identity_entries)], 'created_at': now()}
        store.put('identity_journals', journal)
    for collection, entries in journal['collections']:
        for entry in entries:
            current = store.get(collection, entry['after']['_id'])
            if current == entry['after']: continue
            if current != entry['before']: raise ValueError('Record changed while creating canonicals')
            store.put(collection, entry['after'])
    journal['status'] = 'applied'; store.put('identity_journals', journal)
    return journal


def apply_merges(store: LocalStore, operation_id: str, merges: list[dict]) -> dict:
    """Apply explicit canonical merges, preserving redirects and both assignment histories."""
    action_hash = digest(merges)
    journal = store.get('identity_journals', operation_id)
    if journal:
        if journal['action_hash'] != action_hash or journal['status'] == 'rolled_back':
            raise ValueError('Operation ID already used')
    else:
        from .durable_models import WhiskeyIdentityFacts
        from .identity_rules import compare
        canonicals = {c['whiskey_id']: c for c in store.records('canonical_whiskeys')}
        used, canonical_entries, mapping = set(), [], {}
        for merge in merges:
            source, target = merge['source_whiskey_id'], merge['target_whiskey_id']
            if source == target or source in used or target in used: raise ValueError('Overlapping or self merge')
            used.update((source, target))
            a, b = canonicals.get(source), canonicals.get(target)
            if not a or not b or a.get('redirect_to') or b.get('redirect_to'): raise ValueError('Unknown or redirected whiskey')
            if digest(a) != merge['expected_source_hash'] or digest(b) != merge['expected_target_hash']:
                raise ValueError('Stale canonical; regenerate the merge plan')
            conflicts = set(compare(WhiskeyIdentityFacts.model_validate(a['facts']), WhiskeyIdentityFacts.model_validate(b['facts'])).hard_conflicts)
            if conflicts - {'whiskey_name', 'distillery', 'bottler', 'expression'}:
                raise ValueError('Conflicting release facts require correction before merging')
            new_a, new_b = deepcopy(a), deepcopy(b)
            new_a.update(redirect_to=target, normalized_aliases=[])
            new_a.setdefault('history', []).append({'at': now(), 'method': 'merge', 'target': target, 'operation_id': operation_id})
            for field in ('aliases', 'normalized_aliases'):
                new_b[field] = list(dict.fromkeys(b.get(field, []) + a.get(field, [])))
            new_b.setdefault('history', []).append({'at': now(), 'method': 'merge', 'source': source, 'operation_id': operation_id})
            canonical_entries.extend([{'before': a, 'after': new_a}, {'before': b, 'after': new_b}])
            mapping[source] = target
        batches = [('canonical_whiskeys', canonical_entries)]
        for collection in ('review_unit_identities', 'review_identities'):
            entries = []
            for row in store.records(collection):
                target = mapping.get(row.get('whiskey_id'))
                if target:
                    after = deepcopy(row)
                    after.setdefault('history', []).append({'at': now(), 'previous_whiskey_id': row['whiskey_id'], 'method': 'canonical_merge', 'operation_id': operation_id})
                    after['whiskey_id'] = target
                    entries.append({'before': row, 'after': after})
            batches.append((collection, entries))
        profiles = []
        for profile in store.records('whiskey_sensory_profiles'):
            if profile.get('whiskey_id') in used:
                after = deepcopy(profile); after['stale'] = True
                profiles.append({'before': profile, 'after': after})
        batches.append(('whiskey_sensory_profiles', profiles))
        journal = {'_id': operation_id, 'status': 'prepared', 'action_hash': action_hash, 'collections': batches, 'created_at': now()}
        store.put('identity_journals', journal)
    for collection, entries in journal['collections']:
        for entry in entries:
            current = store.get(collection, entry['before']['_id'])
            if current == entry['after']: continue
            if current != entry['before']: raise ValueError('Record changed while applying merge')
            store.put(collection, entry['after'])
    journal['status'] = 'applied'; store.put('identity_journals', journal)
    return journal
