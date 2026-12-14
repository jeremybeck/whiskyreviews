from copy import deepcopy
from types import SimpleNamespace

from src.durable_identity import compatible, digest, signature, distinct_release
from src.durable_models import WhiskeyIdentityFacts
from src.durable_profiles import rebuild_profiles
from src.durable_sensory import extract_sensory, make_questions, question_set


def match(doc, query):
    for key, expected in query.items():
        value = doc.get(key)
        if isinstance(expected, dict):
            if "$in" in expected and value not in expected["$in"]:
                return False
            if "$ne" in expected and value == expected["$ne"]:
                return False
        elif value != expected:
            return False
    return True


class Collection:
    def __init__(self):
        self.rows = []

    def find(self, query):
        return [deepcopy(x) for x in self.rows if match(x, query)]

    def find_one(self, query):
        return next(iter(self.find(query)), None)

    def update_one(self, query, update, upsert=False):
        row = next((x for x in self.rows if match(x, query)), None)
        if row is None and upsert:
            row = dict(query)
            row["_id"] = str(len(self.rows) + 1)
            self.rows.append(row)
            row.update(deepcopy(update.get("$setOnInsert", {})))
        if row is not None:
            row.update(deepcopy(update.get("$set", {})))

    def update_many(self, query, update):
        for row in self.rows:
            if match(row, query):
                row.update(deepcopy(update.get("$set", {})))

    def replace_one(self, query, replacement, upsert=False):
        row = next((x for x in self.rows if match(x, query)), None)
        if row is None and upsert:
            self.rows.append(deepcopy(replacement))
        elif row is not None:
            row.clear()
            row.update(deepcopy(replacement))


class DB:
    def __init__(self):
        self.review_sensory_evidence = Collection()
        self.review_identities = Collection()
        self.whiskey_sensory_profiles = Collection()
        self.submissions = Collection()


class FakeDecisions:
    def __init__(self):
        self.calls = []
        self.fail_finish = True

    def create(self, model, input, questions):
        self.calls.append(questions)
        if self.fail_finish and "finish" in questions[0]["instructions"]:
            raise ValueError("simulated failure")
        answers = []
        for q in questions:
            if q["type"] == "predicate":
                answers.append({"name": q["name"], "type": "predicate", "probability": 0.1})
            else:
                answers.append({"name": q["name"], "type": "choice", "choice": "unsupported", "probabilities": []})
        return {"answers": answers, "usage": {"input_tokens": 1000, "input_tokens_details": {"cached_tokens": 200}}}


def test_identity_release_signatures_and_conflicts():
    a = WhiskeyIdentityFacts(whiskey_name="Example", age=12, age_status="stated")
    b = WhiskeyIdentityFacts(whiskey_name="example", age=15, age_status="stated")
    assert signature(a) != signature(b)
    assert not compatible(a, b)
    assert signature(a) == signature(a.model_copy(update={"whiskey_name": "EXAMPLE"}))
    assert not distinct_release(a, b)
    assert distinct_release(a.model_copy(update={"distillery": "Example"}), b.model_copy(update={"distillery": "Example"}))
    assert not distinct_release(a.model_copy(update={"distillery": "Example", "age": None, "age_status": "unknown"}),
                                b.model_copy(update={"distillery": "Example"}))


def test_full_matrix_resume_and_local_profile():
    db = DB()
    decisions = FakeDecisions()
    client = SimpleNamespace(decisions=decisions)
    text = "Lemon on the nose."
    db.submissions.rows.append({"_id": "review", "selftext": text})
    db.review_identities.rows.append({"review_id": "review", "whiskey_id": "whiskey", "status": "resolved"})
    first = extract_sensory(db, client, "review", text)
    assert first["status"] == "partial"
    assert len(decisions.calls) == 3
    assert len([a for a in first["answers"] if a["status"] == "answered"]) == 306
    decisions.fail_finish = False
    second = extract_sensory(db, client, "review", text)
    assert second["status"] == "complete"
    assert len(second["answers"]) == 450
    assert len(decisions.calls) == 4
    assert extract_sensory(db, client, "review", text)["status"] == "complete"
    assert len(decisions.calls) == 4
    assert {a["phase"] for a in second["answers"]} == {"nose", "palate", "finish"}
    assert any(abs(a.get("estimated_cost_usd", 0) - 0.000082) < 1e-10 for a in second["attempts"])
    qset = question_set(make_questions("gpt-6-luna"))
    profiles = rebuild_profiles(db, model="gpt-6-luna", question_set=qset)
    assert len(profiles) == 1
    assert profiles[0]["review_count"] == 1
    assert len(profiles[0]["concepts"]) == 432
    assert "palate_tags" in profiles[0]["tags"]
    db.submissions.rows.append({"_id": "review2", "selftext": "Partial review"})
    db.review_identities.rows.append({"review_id": "review2", "whiskey_id": "whiskey", "status": "resolved"})
    partial = deepcopy(second)
    partial.update({"_id": "partial", "review_id": "review2", "status": "partial",
                    "source_hash": digest({"review_text": "Partial review", "preprocessing": "review-text-v1"}),
                    "answers": [deepcopy(second["answers"][0])]})
    partial["answers"][0]["probability"] = 0.9
    db.review_sensory_evidence.rows.append(partial)
    profiles = rebuild_profiles(db, model="gpt-6-luna", question_set=qset)
    specific = next(c for c in profiles[0]["concepts"] if c["concept_id"] == partial["answers"][0]["concept_id"] and c["phase"] == partial["answers"][0]["phase"])
    assert specific["evaluated_review_count"] == 2
    assert abs(specific["mean_probability"] - 0.5) < 1e-9
    assert any(c["evaluated_review_count"] == 1 for c in profiles[0]["concepts"])
    db.review_identities.rows[0]["whiskey_id"] = "other"
    assert {p["whiskey_id"] for p in rebuild_profiles(db, model="gpt-6-luna", question_set=qset)} == {"other", "whiskey"}
    assert len(decisions.calls) == 4


def test_existing_identity_is_not_reextracted_and_changed_source_is_stale():
    from src.durable_identity import migrate_one, source_hash
    from src.shadow_pipeline import source_from_submission

    db = DB()
    doc = {"_id": "review", "selftext": "A review", "title": "Example"}
    source = source_from_submission(doc)
    db.review_identities.rows.append({"review_id": "review", "whiskey_id": "id", "status": "resolved",
                                      "facts": {"whiskey_name": "Example"}, "method": "manual",
                                      "source_hash": source_hash(source)})
    client = SimpleNamespace(responses=SimpleNamespace(parse=lambda **kwargs: (_ for _ in ()).throw(AssertionError("unexpected call"))))
    assert migrate_one(db, doc, apply=True, client=client).whiskey_id == "id"
    changed = {**doc, "selftext": "An edited review"}
    assert migrate_one(db, changed, apply=True, client=client).status == "stale"
    assert db.review_identities.rows[0]["whiskey_id"] == "id"


def test_changed_question_reuses_other_answers(monkeypatch):
    import src.durable_sensory as sensory

    db, decisions = DB(), FakeDecisions()
    decisions.fail_finish = False
    client = SimpleNamespace(decisions=decisions)
    first = extract_sensory(db, client, "review", "A review")
    assert first["status"] == "complete"
    original = make_questions("gpt-6-luna")
    changed = deepcopy(original)
    changed[0]["question"]["instructions"] += " Clarified definition."
    changed[0]["fingerprint"] = digest(changed[0]["question"])
    monkeypatch.setattr(sensory, "make_questions", lambda model: changed)
    second = extract_sensory(db, client, "review", "A review")
    assert second["status"] == "complete"
    assert len(decisions.calls) == 4
    assert len(decisions.calls[-1]) == 1


def test_refusals_remain_partial_and_are_not_retried():
    class RefusingDecisions(FakeDecisions):
        def create(self, model, input, questions):
            result = super().create(model, input, questions)
            result["answers"][0] = {"name": questions[0]["name"], "type": "refusal"}
            return result

    db, decisions = DB(), RefusingDecisions()
    decisions.fail_finish = False
    client = SimpleNamespace(decisions=decisions)
    first = extract_sensory(db, client, "review", "A review")
    assert first["status"] == "partial"
    assert len([a for a in first["answers"] if a["status"] == "refused"]) == 3
    assert extract_sensory(db, client, "review", "A review")["status"] == "partial"
    assert len(decisions.calls) == 3


def test_tasting_only_comparison_is_selective_and_resumable():
    from src.tasting_cost_comparison import selective, structured, summarize
    from src.whiskey_tasting_ontology import WhiskeyTastingProfile

    class SelectiveDecisions(FakeDecisions):
        def create(self, model, input, questions):
            result = super().create(model, input, questions)
            for answer in result["answers"]:
                if answer["name"] in ("family_woody", "phase_woody_nose"):
                    answer["probability"] = 0.9
            return result

    db = DB()
    db.tasting_cost_comparisons = Collection()
    decisions = SelectiveDecisions()
    decisions.fail_finish = False
    class Responses:
        calls = 0
        def parse(self, **kwargs):
            self.calls += 1
            return {"output_parsed": WhiskeyTastingProfile(), "usage": {"input_tokens": 100, "output_tokens": 50}}
    responses = Responses()
    client = SimpleNamespace(decisions=decisions, responses=responses)
    so = structured(db, client, "run", "review", "Vanilla on the nose", "gpt-6-luna")
    dec = selective(db, client, "run", "review", "Vanilla on the nose", "gpt-6-luna")
    assert so["status"] == dec["status"] == "complete"
    assert dec["admitted_families"] == ["woody"]
    assert len(decisions.calls) == 2
    assert len(decisions.calls[1]) < 450
    assert all(not a.get("concept_id", "").startswith("fruity") for a in dec["answers"])
    assert all(a.get("phase") == "nose" for a in dec["answers"] if a.get("concept_id", "").startswith("woody"))
    structured(db, client, "run", "review", "Vanilla on the nose", "gpt-6-luna")
    selective(db, client, "run", "review", "Vanilla on the nose", "gpt-6-luna")
    assert responses.calls == 1 and len(decisions.calls) == 2
    report = summarize(db.tasting_cost_comparisons.rows, ["review"])
    assert report["comparison"]["paired_complete"] == 1


def test_tasting_comparison_reuses_screen_after_detail_failure():
    from src.tasting_cost_comparison import selective

    class FlakyDecisions(FakeDecisions):
        def create(self, model, input, questions):
            if len(self.calls) == 1:
                self.calls.append(questions)
                raise ValueError("temporary detail failure")
            return super().create(model, input, questions)

    db, decisions = DB(), FlakyDecisions()
    db.tasting_cost_comparisons = Collection()
    decisions.fail_finish = False
    client = SimpleNamespace(decisions=decisions)
    first = selective(db, client, "run", "review", "A review", "gpt-6-luna")
    assert first["status"] == "detail_error"
    assert len(first["screening"]) == 32
    second = selective(db, client, "run", "review", "A review", "gpt-6-luna")
    assert second["status"] == "complete"
    assert len(decisions.calls) == 3
    assert sum(q[0]["name"].startswith("family_") for q in decisions.calls) == 1


def test_other_region_is_valid_for_known_countries():
    from src.durable_identity import valid_country_region
    from src.durable_models import WhiskeyIdentityFacts
    assert valid_country_region(WhiskeyIdentityFacts(country='Scotland', region='Other'))
    assert not valid_country_region(WhiskeyIdentityFacts(country='Scotland', region='Kentucky'))


def test_reconciliation_preview_preserves_ambiguity():
    from src.identity_reconciliation import preview
    from src.durable_identity import signature
    from src.durable_models import WhiskeyIdentityFacts
    facts = WhiskeyIdentityFacts(whiskey_name='Example', distillery='Example', age=12)
    canonical = {'whiskey_id': 'w', 'signature': signature(facts), 'normalized_aliases': ['example'], 'facts': facts.model_dump(mode='json')}
    identity = {'review_unit_id': 'u', 'status': 'pending', 'reason': 'country and region conflict', 'facts': facts.model_dump(mode='json') | {'country': 'Scotland', 'region': 'Other'}}
    result = preview([identity], [canonical])
    assert result['summary']['exact_candidate'] == 1
    assert result['summary']['region_rule_fixed'] == 1
    assert result['groups'][0]['candidate_ids'] == ['w']
