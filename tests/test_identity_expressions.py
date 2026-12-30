from src.durable_models import WhiskeyIdentityFacts
from src.identity_expressions import expression_key, preview_expressions


def row(uid, facts, reason='possible match has missing release details'):
    identity = {'_id': uid, 'review_unit_id': uid, 'source_post_id': 'post-' + uid,
                'status': 'pending', 'reason': reason, 'facts': facts.model_dump(mode='json')}
    unit = {'_id': uid, 'source_post_id': 'post-' + uid, 'attribution_status': 'clear'}
    return identity, unit


def test_expression_groups_release_variants_but_does_not_assign_them():
    a = WhiskeyIdentityFacts(whiskey_name='Sample', distillery='Sample', expression='12yo', age=12, abv=40)
    b = WhiskeyIdentityFacts(whiskey_name='Sample', distillery='Sample Distillery', expression='12 Year Old', age=12, abv=46)
    ia, ua = row('a', a); ib, ub = row('b', b)
    result = preview_expressions([ia, ib], [ua, ub])
    assert result['summary']['eligible_reviews'] == 2
    assert len(result['groups']) == 1
    assert result['groups'][0]['review_unit_ids'] == ['a', 'b']
    assert ia['status'] == ib['status'] == 'pending'


def test_expression_keeps_unknown_age_distinct_from_explicit_nas():
    a = WhiskeyIdentityFacts(whiskey_name='Sample', distillery='Sample', expression='Special')
    b = a.model_copy(update={'age_status': 'nas'})
    assert expression_key(a) != expression_key(b)


def test_expression_blocks_metadata_conflicts_and_unclear_attribution():
    a = WhiskeyIdentityFacts(whiskey_name='Sample', distillery='Sample', expression='12', age=12, country='Scotland')
    b = WhiskeyIdentityFacts(whiskey_name='Sample', distillery='Sample', expression='12', age=12, country='Ireland')
    ia, ua = row('a', a); ib, ub = row('b', b); ic, uc = row('c', a)
    uc['attribution_status'] = 'needs_review'
    result = preview_expressions([ia, ib, ic], [ua, ub, uc])
    assert result['summary']['metadata_conflict_reviews'] == 2
    assert result['summary']['excluded_attribution'] == 1
    assert result['groups'][0]['status'] == 'metadata_conflict'


def test_expression_excludes_duplicate_identity_records():
    facts = WhiskeyIdentityFacts(whiskey_name='Sample', distillery='Sample', expression='12', age=12)
    identity, unit = row('a', facts)
    duplicate = {**identity, '_id': 'duplicate'}
    result = preview_expressions([identity, duplicate], [unit])
    assert result['summary']['excluded_duplicate_identity_records'] == 2
    assert not result['groups']


def test_name_only_group_is_provisional_and_does_not_guess_producer():
    facts = WhiskeyIdentityFacts(whiskey_name='Example', expression='12', age=12, country='Scotland', whiskey_type='Scotch')
    identity, unit = row('a', facts, reason='missing product name or producer')
    result = preview_expressions([identity], [unit])
    assert result['summary']['provisional_name_only_pending'] == 1
    group = result['groups'][0]
    assert group['status'] == 'provisional_name_only'
    assert group['display_facts']['distillery'] is None
    assert expression_key(facts.model_copy(update={'country': None})) is None
