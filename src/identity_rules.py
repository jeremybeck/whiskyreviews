"""Versioned identity reference data and conservative pair comparisons."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Any

from .durable_models import WhiskeyIdentityFacts

RULE_VERSION = 'identity-rules-v11'
REGISTRY_VERSION = 'whiskey-reference-v1'
# Geographic mappings: Scotch Whisky Association regional distillery map.
SOURCE = 'https://www.scotch-whisky.org.uk/media/2285/2024-big-map-of-scotch-whisky.pdf'
DISTILLERIES = {
    'highland park': 'Highlands', 'arran': 'Highlands', 'isle of arran': 'Highlands',
    'talisker': 'Highlands', 'jura': 'Highlands', 'isle of jura': 'Highlands',
    'tobermory': 'Highlands', 'scapa': 'Highlands',
}
# A standard expression can also have special releases, so registry membership
# alone does not make a missing ABV safe to fill in or ignore.
STANDARD_PRODUCTS = {('ardbeg', '10'): {'age': 10, 'producer': 'ardbeg',
    'source': 'https://www.ardbeg.com/en-gb/products/ardbeg-ten-years-old'}}


def normalize(value: str | None) -> str:
    value = unicodedata.normalize('NFKD', (value or '').casefold())
    value = ''.join(c for c in value if not unicodedata.combining(c))
    return re.sub(r'\s+', ' ', re.sub(r'[^\w]+', ' ', value, flags=re.UNICODE)).strip()


def normalize_producer(value: str | None, field: str = 'distillery') -> str:
    """Normalize a descriptive suffix without treating owners as distilleries."""
    value = normalize(value)
    if field == 'distillery':
        value = re.sub(r'\s+distillery$', '', value).strip()
    return value


def producer_lookup_pattern(value: str, field: str):
    """Match both original and suffixed producer spellings in Mongo queries."""
    text = re.sub(r'\s+distillery$', '', value.strip(), flags=re.IGNORECASE) if field == 'distillery' else value.strip()
    suffix = r'(?:\s+distillery)?' if field == 'distillery' else ''
    return re.compile('^' + re.escape(text) + suffix + '$', re.IGNORECASE)


def expression(value: str | None) -> str:
    text = normalize(value)
    text = re.sub(r'(?<=\d)\s*(?:yo|yrs?|years?)(?:\s+old)?\b', '', text)
    return re.sub(r'\b(?:years?|yrs?)(?:\s+old)?\b|\byo\b', '', text).strip()


def semantic_key(facts: WhiskeyIdentityFacts) -> tuple:
    """Release fields only, normalized without changing historical signatures."""
    return (normalize(facts.whiskey_name), normalize_producer(facts.distillery),
            normalize_producer(facts.bottler, 'bottler'), expression(facts.expression),
            facts.age, facts.age_status, facts.bottling_year, facts.vintage_year,
            normalize(facts.batch) if facts.batch is not None else None,
            normalize(facts.cask) if facts.cask is not None else None, facts.abv)


def has_identity_anchor(facts: WhiskeyIdentityFacts) -> bool:
    return bool(normalize(facts.whiskey_name) and (normalize_producer(facts.distillery) or normalize_producer(facts.bottler, 'bottler')))


def scope(facts: WhiskeyIdentityFacts) -> str:
    if any((facts.bottling_year, facts.vintage_year, facts.batch, facts.cask)):
        return 'specific_release'
    if (normalize(facts.whiskey_name), expression(facts.expression)) in STANDARD_PRODUCTS:
        return 'standard_expression'
    return 'unspecified'


@dataclass(frozen=True)
class PairComparison:
    hard_conflicts: tuple[str, ...]
    missing: tuple[str, ...]
    same_standard: bool
    safe_match: bool


def fuzzy_release_conflict(left: WhiskeyIdentityFacts, right: WhiskeyIdentityFacts) -> bool:
    """A fuzzy name cannot block creation when a stated release identifier differs.

    Both sides must name the same producer. Free-form expression, cask and ABV
    differences are deliberately excluded: these can be formatting differences.
    """
    same_producer = any(normalize_producer(getattr(left, field), field) and
                        normalize_producer(getattr(left, field), field) == normalize_producer(getattr(right, field), field)
                        for field in ('distillery', 'bottler'))
    if not same_producer:
        return False
    for field in ('age', 'bottling_year', 'vintage_year', 'batch'):
        a, b = getattr(left, field), getattr(right, field)
        if a is not None and b is not None and normalize(str(a)) != normalize(str(b)):
            return True
    return False


def compare(left: WhiskeyIdentityFacts, right: WhiskeyIdentityFacts) -> PairComparison:
    conflicts, missing = [], []
    for field in ('whiskey_name', 'distillery', 'bottler', 'age', 'bottling_year', 'vintage_year', 'batch'):
        a, b = getattr(left, field), getattr(right, field)
        if a is None or b is None:
            if (a is None) != (b is None): missing.append(field)
        elif (normalize_producer(str(a), field) if field in ('distillery', 'bottler') else normalize(str(a))) != (normalize_producer(str(b), field) if field in ('distillery', 'bottler') else normalize(str(b))): conflicts.append(field)
    if left.age_status != right.age_status:
        if 'unknown' in (left.age_status, right.age_status): missing.append('age_status')
        else: conflicts.append('age_status')
    a, b = expression(left.expression), expression(right.expression)
    if a and b and a != b: conflicts.append('expression')
    elif bool(a) != bool(b): missing.append('expression')
    for field in ('cask', 'abv'):
        a, b = getattr(left, field), getattr(right, field)
        if a is None or b is None:
            if (a is None) != (b is None): missing.append(field)
        elif normalize(str(a)) != normalize(str(b)): conflicts.append(field)
    # These fields are not part of the historical signature, but contradictory
    # known product facts must still prevent a match.
    for field in ('country', 'whiskey_type', 'is_blend'):
        a, b = getattr(left, field), getattr(right, field)
        if a is not None and b is not None and a != b:
            conflicts.append(field)
    if left.region and right.region and left.region != right.region:
        conflicts.append('region')
    key = (normalize(left.whiskey_name), expression(left.expression))
    spec = STANDARD_PRODUCTS.get(key)
    same_standard = bool(spec and key == (normalize(right.whiskey_name), expression(right.expression))
                         and normalize_producer(left.distillery) == spec['producer'] == normalize_producer(right.distillery)
                         and left.age == right.age == spec['age']
                         and scope(left) == scope(right) == 'standard_expression')
    return PairComparison(tuple(conflicts), tuple(missing), same_standard,
                          same_standard and not conflicts and not missing and left.abv == right.abv == 46.0)


def semantic_exact(left: WhiskeyIdentityFacts, right: WhiskeyIdentityFacts) -> bool:
    """Match identical release facts after conservative formatting normalization."""
    result = compare(left, right)
    return bool(has_identity_anchor(left) and has_identity_anchor(right)
                and not result.hard_conflicts and not result.missing)


def reference_corrections(facts: WhiskeyIdentityFacts) -> list[dict[str, Any]]:
    name = normalize_producer(facts.distillery)
    region = DISTILLERIES.get(name)
    if region and facts.country and facts.country.value == 'Scotland' and facts.region and facts.region.value == 'Other':
        return [{'field': 'region', 'original': 'Other', 'value': region, 'source': SOURCE,
                 'registry_version': REGISTRY_VERSION, 'rule_version': RULE_VERSION}]
    return []
