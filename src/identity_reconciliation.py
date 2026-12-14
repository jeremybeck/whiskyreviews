"""Read-only, versioned identity reconciliation preview."""
from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

from .durable_identity import compatible, digest, distinct_release, normalise, signature, valid_country_region
from .durable_models import WhiskeyIdentityFacts
from .identity_rules import RULE_VERSION as MATCH_RULE_VERSION, REGISTRY_VERSION, compare, fuzzy_release_conflict, has_identity_anchor, normalize_producer, reference_corrections, scope, semantic_exact, semantic_key

RULE_VERSION = 'identity-reconciliation-v2-preview'


def _related_candidates(facts, aliases, producers):
    """Exact alias or fuzzy name under the same producer, including aliases."""
    from thefuzz import fuzz
    result = {c['whiskey_id']: c for c in aliases.get(normalise(facts.whiskey_name), [])}
    for field in ('distillery', 'bottler'):
        key = normalize_producer(getattr(facts, field), field)
        if not key: continue
        for candidate in producers.get((field, key), []):
            names = candidate.get('normalized_aliases', []) + [normalise(candidate.get('facts', {}).get('whiskey_name'))]
            if any(fuzz.token_sort_ratio(normalise(facts.whiskey_name), name) >= 85 for name in names if name):
                result[candidate['whiskey_id']] = candidate
    return list(result.values())


def _add_distinct_release_proposals(groups, aliases, producers, identities, canonicals, summary):
    """Propose one canonical per signature, never wildcarding missing release facts."""
    allowed = {'conflicting alias requires review', 'fuzzy-only name match requires review', 'country and region conflict'}
    by_signature = defaultdict(list)
    existing = {c.get('signature') for c in canonicals}
    for group in groups:
        facts = WhiskeyIdentityFacts.model_validate(group['facts'])
        if (group['signature'] not in existing and set(group['reasons']) <= allowed and has_identity_anchor(facts)
                and valid_country_region(facts) and not facts.multiple_products
                and any((facts.expression, facts.age is not None, facts.batch, facts.vintage_year, facts.bottling_year))
                and all(identities[uid].get('whiskey_id') is None for uid in group['review_unit_ids'])):
            by_signature[semantic_key(facts)].append(group)
    possible = []
    for _, grouped in sorted(by_signature.items(), key=lambda item: repr(item[0])):
        facts = WhiskeyIdentityFacts.model_validate(grouped[0]['facts'])
        sig = grouped[0]['signature']
        review_count = sum(g['review_count'] for g in grouped)
        summary['creation_screened_reviews'] += review_count
        # Refuse a signature group if metadata outside the historical signature
        # conflict; the signature must not erase an observed contradiction.
        models = [WhiskeyIdentityFacts.model_validate(g['facts']) for g in grouped]
        if any(not semantic_exact(a, b) for i, a in enumerate(models) for b in models[i+1:]):
            summary['creation_metadata_conflicts'] += review_count
            continue
        related = _related_candidates(facts, aliases, producers)
        if any(not fuzzy_release_conflict(facts, WhiskeyIdentityFacts.model_validate(c['facts'])) for c in related):
            summary['creation_existing_ambiguity'] += review_count
            continue
        possible.append((sig, grouped, facts))
    # Select a deterministic, review-weighted nonconflicting subset. Competing
    # groups remain pending; they are not assigned to the selected canonical.
    # This permits one anchor where rejecting both would leave every review
    # unresolved, while still preventing duplicate creations in the batch.
    planned_aliases, planned_producers = defaultdict(list), defaultdict(list)
    possible.sort(key=lambda item: (-sum(g['review_count'] for g in item[1]), item[0]))
    for sig, grouped, facts in possible:
        related = _related_candidates(facts, planned_aliases, planned_producers)
        if any(not fuzzy_release_conflict(facts, WhiskeyIdentityFacts.model_validate(c['facts'])) for c in related):
            summary['creation_pending_ambiguity'] += sum(g['review_count'] for g in grouped)
            continue
        ids = sorted(uid for group in grouped for uid in group['review_unit_ids'])
        proposal = {'facts': grouped[0]['facts'], 'kind': 'distinct_release',
                    'identities': [{'review_unit_id': uid, 'expected_identity_hash': digest(identities[uid])} for uid in ids]}
        # The same proposal may subsume several extraction groups; show where it lives.
        owner = grouped[0]
        owner['proposed_creation'] = proposal
        for group in grouped: group['creation_group_id'] = owner['group_id']
        summary['proposed_creations_reviews'] += len(ids)
        summary['distinct_release_proposals'] += 1
        row = {'whiskey_id': sig, 'facts': facts.model_dump(mode='json'), 'normalized_aliases': [normalise(facts.whiskey_name)]}
        planned_aliases[normalise(facts.whiskey_name)].append(row)
        for field in ('distillery', 'bottler'):
            key = normalize_producer(getattr(facts, field), field)
            if key: planned_producers[(field, key)].append(row)


def preview(identities: list[dict[str, Any]], canonicals: list[dict[str, Any]]) -> dict[str, Any]:
    aliases = defaultdict(list)
    producers = defaultdict(list)
    for row in canonicals:
        for alias in row.get('normalized_aliases', []):
            aliases[alias].append(row)
        for field in ('distillery', 'bottler'):
            key = normalize_producer(row.get('facts', {}).get(field), field)
            if key:
                producers[(field, key)].append(row)
    groups = {}
    for row in identities:
        if row.get('status') != 'pending':
            continue
        facts = WhiskeyIdentityFacts.model_validate(row.get('facts', {}))
        sig = signature(facts)
        group_key = digest(facts.model_dump(mode='json'))
        group = groups.setdefault(group_key, {'signature': sig, 'facts': facts.model_dump(mode='json'), 'review_unit_ids': [], 'reasons': Counter()})
        group['review_unit_ids'].append(row['review_unit_id'])
        group['reasons'][row.get('reason') or 'unspecified'] += 1
    summary = Counter()
    output = []
    identity_by_id = {row['review_unit_id']: row for row in identities}
    canonical_by_id = {row['whiskey_id']: row for row in canonicals}
    for group_id, group in sorted(groups.items()):
        sig = group['signature']
        facts = WhiskeyIdentityFacts.model_validate(group['facts'])
        candidates = aliases[normalise(facts.whiskey_name)] if facts.whiskey_name else []
        matching = [c for c in candidates if compatible(facts, WhiskeyIdentityFacts.model_validate(c['facts']))]
        exact = [c for c in matching if semantic_exact(facts, WhiskeyIdentityFacts.model_validate(c['facts']))]
        region_fix = valid_country_region(facts) and 'country and region conflict' in group['reasons']
        classification = 'review'
        if not valid_country_region(facts):
            classification = 'invalid_region'
        elif len(exact) == 1 and has_identity_anchor(facts):
            classification = 'exact_candidate'
        elif len(matching) == 1:
            classification = 'single_compatible_candidate'
        elif len(matching) > 1:
            classification = 'multiple_compatible_candidates'
        elif facts.whiskey_name and (facts.distillery or facts.bottler):
            classification = 'possible_distinct_release'
        comparisons = []
        for candidate in candidates:
            result = compare(facts, WhiskeyIdentityFacts.model_validate(candidate['facts']))
            comparisons.append({'whiskey_id': candidate['whiskey_id'], 'conflicts': list(result.hard_conflicts),
                                'missing': list(result.missing), 'safe_standard_match': result.safe_match})
        safe = [x for x in comparisons if x['safe_standard_match']]
        if len(safe) == 1:
            classification = 'vetted_standard_candidate'
        target = exact[0]['whiskey_id'] if classification == 'exact_candidate' else (safe[0]['whiskey_id'] if classification == 'vetted_standard_candidate' else None)
        allowed_reasons = {'country and region conflict', 'possible match has missing release details', 'possible match has missing identity or release details',
                           'conflicting alias requires review', 'same alias has conflicting identity or release details', 'fuzzy-only name match requires review'}
        actionable = bool(target and valid_country_region(facts) and not facts.multiple_products and set(group['reasons']) <= allowed_reasons)
        actions = []
        if actionable:
            for uid in sorted(group['review_unit_ids']):
                actions.append({'review_unit_id': uid, 'whiskey_id': target,
                                'expected_identity_hash': digest(identity_by_id[uid]),
                                'expected_canonical_hash': digest(canonical_by_id[target])})
        group.update(classification=classification, candidate_ids=[c['whiskey_id'] for c in matching], region_rule_fixed=region_fix,
                     scope=scope(facts), reference_corrections=reference_corrections(facts), comparisons=comparisons,
                     reasons=dict(group['reasons']), review_count=len(group['review_unit_ids']), group_id=group_id,
                     proposed_actions=actions, proposed_creation=None)
        summary['proposed_assignments'] += len(actions)
        summary[classification] += group['review_count']
        if region_fix:
            summary['region_rule_fixed'] += group['reasons'].get('country and region conflict', 0)
        output.append(group)
    _add_distinct_release_proposals(output, aliases, producers, identity_by_id, canonicals, summary)
    input_hash = digest({'identities': sorted(identities, key=lambda x: str(x.get('_id'))),
                         'canonicals': sorted(canonicals, key=lambda x: str(x.get('_id')))})
    return {'version': RULE_VERSION, 'matching_rule_version': MATCH_RULE_VERSION, 'registry_version': REGISTRY_VERSION,
            'input_hash': input_hash, 'plan_id': digest({'input_hash': input_hash, 'rules': MATCH_RULE_VERSION, 'registry': REGISTRY_VERSION, 'preview': RULE_VERSION}),
            'summary': dict(summary), 'groups': output}


def duplicate_candidates(canonicals: list[dict[str, Any]], limit: int = 5000) -> dict:
    """Find same-alias, same-producer pairs for human review; never merge."""
    from itertools import combinations
    by_alias = defaultdict(list)
    for row in canonicals:
        if not row.get('redirect_to'):
            for alias in set(row.get('normalized_aliases', [])):
                if alias: by_alias[alias].append(row)
    output, seen, truncated = [], set(), False
    for alias, rows in sorted(by_alias.items()):
        for a, b in combinations(sorted(rows, key=lambda x: x['whiskey_id']), 2):
            key = (a['whiskey_id'], b['whiskey_id'])
            if key in seen: continue
            seen.add(key)
            fa, fb = WhiskeyIdentityFacts.model_validate(a['facts']), WhiskeyIdentityFacts.model_validate(b['facts'])
            if not any(normalize_producer(getattr(fa, field), field) and normalize_producer(getattr(fa, field), field) == normalize_producer(getattr(fb, field), field)
                       for field in ('distillery', 'bottler')): continue
            comparison = compare(fa, fb)
            if comparison.hard_conflicts: continue
            if len(output) == limit:
                truncated = True; break
            output.append({'alias': alias, 'source_whiskey_id': key[0], 'target_whiskey_id': key[1],
                           'source_facts': a['facts'], 'target_facts': b['facts'], 'missing': list(comparison.missing),
                           'expected_source_hash': digest(a), 'expected_target_hash': digest(b)})
        if truncated: break
    return {'matching_rule_version': MATCH_RULE_VERSION, 'pairs': output, 'count': len(output), 'truncated': truncated}
