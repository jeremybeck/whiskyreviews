from src.durable_models import WhiskeyIdentityFacts
from src.identity_rules import compare, normalize, normalize_producer, reference_corrections, fuzzy_release_conflict, semantic_exact


def test_standard_match_does_not_assume_missing_abv():
    a = WhiskeyIdentityFacts(whiskey_name='Ardbeg', distillery='Ardbeg', expression='10', age=10)
    b = a.model_copy(update={'abv': 46.0})
    assert not compare(a, b).safe_match
    assert not compare(a, a).safe_match
    assert compare(b, b).safe_match
    assert not compare(a, b.model_copy(update={'batch': 'A'})).safe_match
    assert not compare(a, b.model_copy(update={'age': 12})).safe_match


def test_region_reference_and_unicode():
    f = WhiskeyIdentityFacts(country='Scotland', region='Other', distillery='Talisker')
    assert reference_corrections(f)[0]['value'] == 'Highlands'
    assert not reference_corrections(f.model_copy(update={'distillery': 'unknown'}))
    assert normalize('Bunnahàbhain') == normalize('Bunnahabhain')


def test_fuzzy_release_conflict_requires_known_same_producer():
    a = WhiskeyIdentityFacts(whiskey_name='Sample', distillery='A', age=10)
    assert fuzzy_release_conflict(a, a.model_copy(update={'age': 12}))
    assert not fuzzy_release_conflict(a, a.model_copy(update={'age': None, 'age_status': 'unknown'}))
    assert not fuzzy_release_conflict(a, a.model_copy(update={'distillery': 'B', 'age': 12}))


def test_known_country_conflict_blocks_historical_signature_match():
    from src.durable_identity import compatible, signature
    a = WhiskeyIdentityFacts(whiskey_name='Sample', distillery='A', country='Scotland')
    b = WhiskeyIdentityFacts(whiskey_name='Sample', distillery='A', country='Ireland')
    assert signature(a) == signature(b)
    assert 'country' in compare(a, b).hard_conflicts
    assert not compatible(a, b)


def test_explicit_other_region_is_not_missing_evidence():
    a = WhiskeyIdentityFacts(whiskey_name='Sample', distillery='Sample', country='Scotland', region='Other')
    b = WhiskeyIdentityFacts(whiskey_name='Sample', distillery='Sample', country='Scotland', region='Islay')
    assert 'region' in compare(a, b).hard_conflicts
    assert 'region' not in compare(a, b.model_copy(update={'region': None})).hard_conflicts


def test_freeform_wording_alone_does_not_prove_distinct_release():
    from src.durable_identity import distinct_release
    a = WhiskeyIdentityFacts(whiskey_name='Sample', distillery='A', cask='ex-bourbon', abv=46)
    b = WhiskeyIdentityFacts(whiskey_name='Sample', distillery='A', cask='bourbon barrel', abv=46.1)
    assert not distinct_release(a, b)


def test_distillery_suffix_and_year_wording_match_only_same_release():
    a = WhiskeyIdentityFacts(whiskey_name='Lagavulin', expression='16', distillery='Lagavulin', age=16, abv=43)
    b = WhiskeyIdentityFacts(whiskey_name='Lagavulin', expression='16 Year Old', distillery='Lagavulin Distillery', age=16, abv=43)
    assert normalize_producer('Lagavulin Distillery') == 'lagavulin'
    assert semantic_exact(a, b)
    assert semantic_exact(a, b.model_copy(update={'expression': '16yo'}))
    assert not semantic_exact(a, b.model_copy(update={'abv': None}))
    assert not semantic_exact(a, b.model_copy(update={'age': 12}))
    assert not semantic_exact(a, b.model_copy(update={'distillery': 'Diageo'}))
