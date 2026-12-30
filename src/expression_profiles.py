"""Build expression-level tasting summaries locally from saved review evidence."""
from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

from .corpus_aggregation import aggregate_axes, aggregate_family_probabilities, aggregate_mentions
from .corpus_models import StructuredReviewEvidence
from .corpus_pipeline import source_digest
from .durable_identity import digest
from .identity_expressions import EXPRESSION_VERSION
from .multi_review_pipeline import VERSION, threshold_tags
from .shadow_pipeline import source_from_submission
from .whiskey_tasting_ontology import FlavorFamily, ONTOLOGY_VERSION


def build_expression_profiles(snapshot: dict, run: dict, items: list[dict], submissions: list[dict],
                              identities: list[dict], units: list[dict], evidence: list[dict], *,
                              include_provisional: bool = False) -> dict[str, Any]:
    """Return a versioned derived report; no client, identity writes, or model calls."""
    if snapshot.get('version') != EXPRESSION_VERSION: raise ValueError('Unsupported expression snapshot version')
    by_source = {str(doc['_id']): doc for doc in submissions}
    valid_posts = {}
    stats = Counter()
    for item in items:
        if item.get('run_id') != run['run_id'] or item.get('status') != 'complete': continue
        doc = by_source.get(str(item.get('source_id')))
        source = source_from_submission(doc) if doc else None
        if not source or source_digest(source) != item.get('source_hash'):
            stats['stale_or_missing_sources'] += 1; continue
        valid_posts[item['post_extraction_id']] = item
    identities_by_id = {str(row['review_unit_id']): row for row in identities}
    units_by_id = {str(row['_id']): row for row in units}
    evidence_by_unit = defaultdict(list)
    for row in evidence:
        if (row.get('post_extraction_id') in valid_posts and row.get('model') == run['model']
                and row.get('fingerprint') == run['fingerprint'] and row.get('ontology_version') == ONTOLOGY_VERSION):
            evidence_by_unit[str(row['review_unit_id'])].append(row)
    profiles = []
    families = {family.value for family in FlavorFamily}
    for group in snapshot['groups']:
        if group['status'] == 'metadata_conflict':
            stats['excluded_conflicting_expression_groups'] += 1; continue
        if group['status'] == 'provisional_name_only' and not include_provisional:
            stats['excluded_provisional_expression_groups'] += 1; continue
        candidates = []
        for uid in group['review_unit_ids']:
            identity, unit = identities_by_id.get(uid), units_by_id.get(uid)
            if (not identity or not unit or digest(identity) != group['identity_hashes'].get(uid)
                    or digest(unit) != group['unit_hashes'].get(uid)):
                stats['stale_expression_links'] += 1; continue
            post_id = unit.get('post_extraction_id')
            item = valid_posts.get(post_id)
            if (not item or unit.get('attribution_status') != 'clear' or unit.get('source_hash') != item['source_hash']
                    or str(unit.get('source_post_id')) != str(item.get('source_id'))):
                stats['excluded_outside_run_or_stale_unit'] += 1
                continue
            matches = [row for row in evidence_by_unit.get(uid, [])
                       if row.get('post_extraction_id') == post_id and row.get('source_hash') == item['source_hash']
                       and (row.get('source_post_id') is None or str(row['source_post_id']) == str(unit['source_post_id']))]
            if len(matches) != 1:
                stats['missing_or_duplicate_evidence'] += 1; continue
            candidates.append((unit, matches[0]))
        # Multiple units from one post must not count as independent reviews.
        per_post = Counter(unit['source_post_id'] for unit, _ in candidates)
        rows = [(unit, row) for unit, row in candidates if per_post[unit['source_post_id']] == 1]
        stats['excluded_duplicate_post_units'] += len(candidates) - len(rows)
        if not rows: continue
        records = [StructuredReviewEvidence(review_id=unit['_id'], source_hash=row['source_hash'], model=row['model'],
            ontology_version=row['ontology_version'], extractor_version=VERSION, prompt_schema_hash=row['fingerprint'],
            observations=row['observations'], core_axes=row['core_axes'], phases_described=row['phases_described'],
            family_enrichments=row.get('family_enrichments', []), status='complete') for unit, row in rows]
        mentions = aggregate_mentions(records)
        display_level = 'distillery_or_bottler' if group['key']['match_level'] == 'producer' else 'name_only'
        profile = {'expression_id': group['expression_id'], 'match_level': display_level, 'key': group['key'], 'display_facts': group['display_facts'],
            'canonical_whiskey_ids': sorted({identities_by_id[r.review_id]['whiskey_id'] for r in records
                                            if identities_by_id[r.review_id].get('whiskey_id')}), 'review_count': len(records),
            'pending_review_count': sum(identities_by_id[r.review_id].get('status') == 'pending' for r in records),
            'review_unit_ids': [r.review_id for r in records], 'evidence_hash': digest(sorted((r.review_id, r.model_dump(mode='json')) for r in records)),
            'concepts': [x.model_dump(mode='json') for x in mentions if x.concept_id.value not in families],
            'families': [x.model_dump(mode='json') for x in mentions if x.concept_id.value in families],
            'axes': [x.model_dump(mode='json') for x in aggregate_axes(records)], 'tags': threshold_tags(mentions),
            'family_probability_summaries': [x.model_dump(mode='json') for x in aggregate_family_probabilities(records)]}
        profiles.append(profile)
        stats['included_reviews'] += len(records)
        stats['included_pending_reviews'] += profile['pending_review_count']
        if profile['match_level'] == 'name_only':
            stats['included_provisional_reviews'] += len(records)
    return {'version': 'expression-profiles-v1', 'expression_version': EXPRESSION_VERSION,
            'snapshot_input_hash': snapshot['input_hash'], 'run_id': run['run_id'], 'model': run['model'],
            'extractor_fingerprint': run['fingerprint'], 'ontology_version': ONTOLOGY_VERSION,
            'tag_threshold': .5, 'tag_threshold_status': 'provisional', 'include_provisional': include_provisional,
            'summary': dict(stats), 'profiles': profiles,
            'note': 'Expression summaries pool stated review evidence across bottlings. Name-only groups do not establish a producer. They do not resolve releases or measure physical flavor intensity.'}


def expression_examples(report: dict, limit: int = 12) -> str:
    """Readable examples; tags meet the provisional phase-specific threshold."""
    def cell(value): return str('—' if value is None or value == '' else value).replace('|', '\\|').replace('\n', ' ')
    lines = ['# Expression-level tasting examples', '',
        'These summaries pool reviews with the same extracted expression identity across possible bottlings. '
        'They do not resolve releases. Tags appear when at least 50% of reviews describing that phase support the concept.', '',
        '| Expression | Match | Reviews | Release pending | Nose | Palate | Finish |', '|---|---|---:|---:|---|---|---|']
    for row in sorted(report['profiles'], key=lambda p: (-p['review_count'], p['expression_id']))[:limit]:
        facts, tags = row['display_facts'], row['tags']
        label = ' '.join(str(x) for x in (facts.get('whiskey_name'), facts.get('expression')) if x)
        parts = [label, row['match_level'], row['review_count'], row['pending_review_count']]
        parts += [', '.join(tags.get(phase + '_tags', [])) for phase in ('nose', 'palate', 'finish')]
        lines.append('| ' + ' | '.join(cell(x) for x in parts) + ' |')
    return '\n'.join(lines) + '\n'
