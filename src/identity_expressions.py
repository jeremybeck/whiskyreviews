"""Expression-level groupings that do not resolve individual bottle releases."""
from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any, Literal
from uuid import NAMESPACE_URL, uuid5

from pydantic import BaseModel, Field

from .durable_identity import digest, valid_country_region
from .durable_models import WhiskeyIdentityFacts
from .identity_rules import expression, has_identity_anchor, normalize, normalize_producer

EXPRESSION_VERSION = 'whiskey-expression-v2'
ALLOWED_PENDING_REASONS = {
    'conflicting alias requires review', 'same alias has conflicting identity or release details',
    'fuzzy-only name match requires review', 'country and region conflict',
    'possible match has missing release details', 'possible match has missing identity or release details',
    'missing product name or producer', 'multiple exact canonical candidates require review',
}


class ExpressionKey(BaseModel):
    match_level: Literal['producer', 'name_only']
    whiskey_name: str
    distillery: str
    bottler: str
    expression: str
    age: int | None
    age_status: Literal['stated', 'nas', 'unknown']
    country: str = ''
    whiskey_type: str = ''


class ExpressionGroup(BaseModel):
    expression_id: str
    key: ExpressionKey
    display_facts: dict[str, Any]
    review_unit_ids: list[str]
    canonical_whiskey_ids: list[str] = Field(default_factory=list)
    status: Literal['eligible', 'provisional_name_only', 'metadata_conflict']
    metadata_conflicts: dict[str, list[Any]] = Field(default_factory=dict)
    review_count: int
    pending_count: int
    resolved_count: int


def expression_key(facts: WhiskeyIdentityFacts) -> ExpressionKey | None:
    """Name a broad expression only from explicitly supplied, specific facts."""
    if (facts.multiple_products or not valid_country_region(facts)
            or not (expression(facts.expression) or facts.age is not None)):
        return None
    name = normalize(facts.whiskey_name)
    if has_identity_anchor(facts):
        level, country, whiskey_type = 'producer', '', ''
    elif (name and name not in {'whiskey', 'whisky', 'bourbon', 'rye', 'scotch', 'single malt', 'blend', 'blended whiskey'}
          and facts.country is not None and facts.country.value != 'Other'
          and facts.whiskey_type is not None and facts.whiskey_type.value != 'Other'):
        # This bucket is explicitly provisional: a name and expression alone
        # establish a text grouping, not who made or bottled the whiskey.
        level, country, whiskey_type = 'name_only', facts.country.value, facts.whiskey_type.value
    else:
        return None
    return ExpressionKey(match_level=level, whiskey_name=name,
        distillery=normalize_producer(facts.distillery), bottler=normalize_producer(facts.bottler, 'bottler'),
        expression=expression(facts.expression), age=facts.age, age_status=facts.age_status,
        country=country, whiskey_type=whiskey_type)


def expression_id(key: ExpressionKey) -> str:
    return str(uuid5(NAMESPACE_URL, EXPRESSION_VERSION + ':' + digest(key.model_dump(mode='json'))))


def preview_expressions(identities: list[dict], units: list[dict]) -> dict:
    """Group clear review units; never assign a release or alter source facts."""
    units_by_id = {str(row['_id']): row for row in units}
    groups, counts = {}, Counter()
    identity_counts = Counter(str(row['review_unit_id']) for row in identities)
    for row in identities:
        uid = str(row['review_unit_id'])
        if identity_counts[uid] != 1:
            counts['excluded_duplicate_identity_records'] += 1; continue
        unit = units_by_id.get(uid)
        if not unit or unit.get('attribution_status') != 'clear' or unit.get('source_post_id') != row.get('source_post_id'):
            counts['excluded_attribution'] += 1; continue
        if row.get('status') not in ('pending', 'resolved') or (row.get('status') == 'pending' and row.get('reason') not in ALLOWED_PENDING_REASONS):
            counts['excluded_identity_issue'] += 1; continue
        facts = WhiskeyIdentityFacts.model_validate(row.get('facts', {}))
        key = expression_key(facts)
        if key is None:
            counts['excluded_insufficient_facts'] += 1; continue
        eid = expression_id(key)
        raw = facts.model_dump(mode='json')
        display = {field: raw[field] for field in ('whiskey_name', 'distillery', 'bottler', 'expression', 'age', 'age_status')}
        group = groups.setdefault(eid, {'expression_id': eid, 'key': key.model_dump(mode='json'),
            'display_facts': display, 'review_unit_ids': [], 'canonical_whiskey_ids': set(),
            'metadata': defaultdict(set), 'identity_hashes': {}, 'unit_hashes': {}, 'pending_count': 0, 'resolved_count': 0})
        group['review_unit_ids'].append(uid)
        group['identity_hashes'][uid] = digest(row)
        group['unit_hashes'][uid] = digest(unit)
        group['pending_count' if row['status'] == 'pending' else 'resolved_count'] += 1
        if row.get('whiskey_id'): group['canonical_whiskey_ids'].add(row['whiskey_id'])
        for field in ('country', 'region', 'whiskey_type', 'is_blend'):
            if raw[field] is not None: group['metadata'][field].add(raw[field])
    output = []
    for eid, group in sorted(groups.items()):
        conflicts = {name: sorted(values, key=str) for name, values in group.pop('metadata').items() if len(values) > 1}
        status = 'metadata_conflict' if conflicts else ('provisional_name_only' if group['key']['match_level'] == 'name_only' else 'eligible')
        group.update(review_unit_ids=sorted(group['review_unit_ids']), canonical_whiskey_ids=sorted(group['canonical_whiskey_ids']),
                     metadata_conflicts=conflicts, status=status,
                     review_count=len(group['review_unit_ids']))
        ExpressionGroup.model_validate(group)
        prefix = {'metadata_conflict': 'metadata_conflict', 'provisional_name_only': 'provisional_name_only', 'eligible': 'eligible'}[status]
        counts[prefix + '_reviews'] += group['review_count']
        counts[prefix + '_pending'] += group['pending_count']
        if group['review_count'] > 1:
            counts['repeated_' + prefix + '_reviews'] += group['review_count']
        output.append(group)
    return {'version': EXPRESSION_VERSION,
            'input_hash': digest({'identities': sorted(identities, key=lambda x: str(x.get('_id'))),
                                  'units': sorted(units, key=lambda x: str(x.get('_id')))}),
            'summary': dict(counts), 'groups': output,
            'note': 'Expression groups reflect extracted names and age, not equivalent bottlings or resolved release identity. Name-only groups do not establish a producer.'}
