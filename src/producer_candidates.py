"""Source-linked producer leads; never invent or assign a missing producer."""
from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

from .identity_rules import normalize_producer


def producer_candidates(plan: dict, canonicals: list[dict], identities: list[dict], submissions: list[dict], units: list[dict]) -> dict[str, Any]:
    canonical = {row['whiskey_id']: row for row in canonicals if not row.get('redirect_to')}
    identity_by_id = {str(row['review_unit_id']): row for row in identities}
    units_by_id = {str(row['_id']): row for row in units}
    source = {str(row['_id']): row for row in submissions}
    counts, groups = Counter(), []
    for group in plan['groups']:
        facts = group['facts']
        if not facts.get('whiskey_name') or facts.get('distillery') or facts.get('bottler'):
            continue
        if not (facts.get('expression') or facts.get('age') is not None): continue
        candidates = [canonical[cid] for cid in group.get('candidate_ids', []) if cid in canonical]
        if not candidates: continue
        fields = {}
        for field in ('distillery', 'bottler'):
            by_value = defaultdict(lambda: {'spellings': set(), 'canonical_whiskey_ids': []})
            unknown = 0
            for row in candidates:
                spelling = row.get('facts', {}).get(field)
                key = normalize_producer(spelling, field)
                if not key:
                    unknown += 1; continue
                by_value[key]['spellings'].add(spelling)
                by_value[key]['canonical_whiskey_ids'].append(row['whiskey_id'])
            if by_value:
                fields[field] = {'candidate_values': [{'normalized': value, 'spellings': sorted(detail['spellings']),
                    'canonical_whiskey_ids': sorted(set(detail['canonical_whiskey_ids']))} for value, detail in sorted(by_value.items())],
                    'compatible_canonicals_without_field': unknown}
                if len(by_value) == 1: counts['one_' + field + '_candidate_reviews'] += group['review_count']
                else: counts['multiple_' + field + '_candidate_reviews'] += group['review_count']
        if not fields: continue
        examples = []
        for uid in group['review_unit_ids']:
            identity = identity_by_id.get(str(uid))
            doc = source.get(str(identity.get('source_post_id'))) if identity else None
            if doc is None: continue
            text = str(doc.get('selftext') or doc.get('first_comment') or '')
            unit = units_by_id.get(str(uid))
            sections = []
            if unit and unit.get('attribution_status') == 'clear' and str(unit.get('source_post_id')) == str(doc['_id']):
                for span in unit.get('source_sections', []):
                    start, end = span.get('start'), span.get('end')
                    if isinstance(start, int) and isinstance(end, int) and 0 <= start < end <= len(text):
                        sections.append(text[start:end])
            scope = 'attributed_review_sections' if sections else 'full_post_unverified'
            if not sections: sections = [text]
            snippets = []
            for field in fields.values():
                for value in field['candidate_values']:
                    for spelling in value['spellings']:
                        found = False
                        for section in sections:
                            offset = section.casefold().find(spelling.casefold())
                            if offset >= 0:
                                snippets.append({'candidate': spelling, 'excerpt': section[max(0, offset-100):offset+len(spelling)+100]})
                                found = True; break
                        if found: break
            examples.append({'review_unit_id': uid, 'source_post_id': str(doc['_id']), 'title': doc.get('title'),
                             'mention_scope': scope, 'candidate_mentions': snippets})
            if len(examples) == 3: break
        counts['reviews_with_producer_candidates'] += group['review_count']
        groups.append({'group_id': group['group_id'], 'facts': facts, 'review_count': group['review_count'],
                       'fields': fields, 'source_examples': examples, 'status': 'candidate_only'})
    return {'version': 'producer-candidates-v1', 'plan_id': plan['plan_id'], 'summary': dict(counts), 'groups': groups,
            'note': 'Candidates come from existing compatible records, not verified provenance. A text mention alone does not prove the producer or bottler.'}
