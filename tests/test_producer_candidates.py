from src.producer_candidates import producer_candidates


def test_candidate_is_source_linked_and_does_not_modify_facts():
    facts = {'whiskey_name': 'Example', 'expression': '12', 'age': 12, 'distillery': None, 'bottler': None}
    plan = {'plan_id': 'p', 'groups': [{'group_id': 'g', 'facts': facts, 'review_count': 1,
             'review_unit_ids': ['u'], 'candidate_ids': ['w']}]}
    canonicals = [{'whiskey_id': 'w', 'facts': {'distillery': 'Example Distillery', 'bottler': None}}]
    identities = [{'review_unit_id': 'u', 'source_post_id': 'post'}]
    submissions = [{'_id': 'post', 'title': 'Example', 'selftext': 'Made at Example Distillery.'}]
    units = [{'_id': 'u', 'source_post_id': 'post', 'attribution_status': 'clear', 'source_sections': [{'start': 0, 'end': 27}]}]
    result = producer_candidates(plan, canonicals, identities, submissions, units)
    assert result['summary']['one_distillery_candidate_reviews'] == 1
    group = result['groups'][0]
    assert group['status'] == 'candidate_only'
    assert group['fields']['distillery']['candidate_values'][0]['spellings'] == ['Example Distillery']
    assert group['source_examples'][0]['candidate_mentions']
    assert group['source_examples'][0]['mention_scope'] == 'attributed_review_sections'
    assert facts['distillery'] is None


def test_ambiguous_producers_are_not_counted_as_unique():
    facts = {'whiskey_name': 'Example', 'expression': '12', 'distillery': None, 'bottler': None}
    plan = {'plan_id': 'p', 'groups': [{'group_id': 'g', 'facts': facts, 'review_count': 2,
             'review_unit_ids': ['u'], 'candidate_ids': ['a', 'b']}]}
    canonicals = [{'whiskey_id': 'a', 'facts': {'distillery': 'One'}}, {'whiskey_id': 'b', 'facts': {'distillery': 'Two'}}]
    summary = producer_candidates(plan, canonicals, [], [], [])['summary']
    assert summary['multiple_distillery_candidate_reviews'] == 2
    assert 'one_distillery_candidate_reviews' not in summary


def test_candidate_mention_outside_review_section_is_not_attributed():
    facts = {'whiskey_name': 'Example', 'expression': '12', 'distillery': None, 'bottler': None}
    plan = {'plan_id': 'p', 'groups': [{'group_id': 'g', 'facts': facts, 'review_count': 1,
             'review_unit_ids': ['u'], 'candidate_ids': ['w']}]}
    canonicals = [{'whiskey_id': 'w', 'facts': {'distillery': 'Other Distillery'}}]
    identities = [{'review_unit_id': 'u', 'source_post_id': 'post'}]
    submissions = [{'_id': 'post', 'selftext': 'Example review. Other Distillery makes another whiskey.'}]
    units = [{'_id': 'u', 'source_post_id': 'post', 'attribution_status': 'clear', 'source_sections': [{'start': 0, 'end': 15}]}]
    result = producer_candidates(plan, canonicals, identities, submissions, units)
    assert result['groups'][0]['source_examples'][0]['candidate_mentions'] == []
