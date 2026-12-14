from src.decision_extraction import HybridWhiskeyExtractor
from src.legacy_enum_extraction import extract_legacy_enum
from src.legacy_structured_extraction import LegacyEnumStructuredExtractor
from src.shadow_pipeline import aggregate_shadow_whiskies, source_from_submission
from src.whiskey_structures import SourceReview, Whiskey


class Answer:
    def __init__(self, name, choice=None, probability=None, confidence=0.9):
        self.name, self.choice, self.probability, self.confidence = name, choice, probability, confidence
        self.probabilities = {str(choice): confidence} if choice is not None else {"true": probability, "false": 1 - probability}


class Decisions:
    def create(self, **kwargs):
        names = {question["name"] for question in kwargs["questions"]}
        answers = []
        if "whiskey_type" in names:
            answers = [Answer("whiskey_type", "Scotch"), Answer("whiskey_country_of_origin", "Scotland"), Answer("is_blend", probability=0.1)]
            answers.extend(Answer(name, probability=0.8 if name == "tasting_family_fruity" else 0.1)
                           for name in sorted(names) if name.startswith("tasting_family_"))
        else:
            answers = [Answer("distillery_region", "Speyside")]
        return type("Response", (), {"answers": answers})()


class IrishDecisions:
    def create(self, **kwargs):
        return type("Response", (), {"answers": [
            Answer("whiskey_type", "Irish"),
            Answer("whiskey_country_of_origin", "Ireland"),
            Answer("is_blend", probability=0.1),
        ]})()


class Responses:
    def parse(self, **kwargs):
        parsed = type("Parsed", (), {"year": 2020, "whiskey_name": "Test Dram", "age": 12, "distillery": "Test", "nose_tags": ["apple"], "palette_tags": [], "finish_tags": []})()
        from src.whiskey_structures import OpenTextMetadata
        return type("Response", (), {"output_parsed": OpenTextMetadata.model_validate(parsed, from_attributes=True)})()


class Client:
    decisions = Decisions()
    responses = Responses()


def test_missing_threshold_keeps_canonical_ontology_null_but_preserves_raw_answer():
    record = HybridWhiskeyExtractor(client=Client()).extract(SourceReview(uuid="1", review_text="A Speyside Scotch"))
    assert record.decisions.whiskey_type.raw_value == "Scotch"
    assert record.metadata.whiskey_type is None
    assert record.decisions.distillery_region.raw_value is None


def test_accepted_country_enables_conditional_region_and_aggregation():
    thresholds = {"whiskey_type": 0.8, "whiskey_country_of_origin": 0.8, "is_blend": 0.8, "distillery_region": 0.8}
    record = HybridWhiskeyExtractor(client=Client(), thresholds=thresholds).extract(SourceReview(uuid="1", review_text="A Speyside Scotch"))
    assert record.metadata.distillery_region.value == "Speyside"
    aggregate = aggregate_shadow_whiskies([record])[0]
    assert aggregate["provenance"]["review_ids"] == ["1"]
    assert aggregate["whiskey_type"] == "Scotch"
    assert record.tasting_family_probabilities["fruity"] == 0.8
    assert aggregate["tasting_family_evidence_profile"]["fruity"] == {
        "mean_probability": 0.8,
        "standard_deviation": 0.0,
        "minimum_probability": 0.8,
        "maximum_probability": 0.8,
        "admission_rate": 1.0,
        "review_count": 1,
    }


def test_source_fields_are_copied_not_extracted():
    source = source_from_submission({"_id": "abc", "selftext": "Review", "redditor_name": "reviewer", "rating": 88})
    assert source.uuid == "abc"
    assert source.rating == 88
    assert source.user == "reviewer"


def test_blank_or_non_numeric_source_ratings_become_null():
    assert source_from_submission({"_id": "blank", "selftext": "Review", "rating": " "}).rating is None
    assert source_from_submission({"_id": "text", "selftext": "Review", "rating": "unrated"}).rating is None
    assert source_from_submission({"_id": "out-of-range", "selftext": "Review", "rating": 105}).rating is None


def test_single_region_country_does_not_submit_an_invalid_one_choice_request():
    client = Client()
    client.decisions = IrishDecisions()
    thresholds = {"whiskey_type": 0.8, "whiskey_country_of_origin": 0.8, "is_blend": 0.8, "distillery_region": 0.8}
    record = HybridWhiskeyExtractor(client=client, thresholds=thresholds).extract(SourceReview(uuid="irish", review_text="Irish whiskey"))
    assert record.metadata.distillery_region.value == "Ireland"
    assert record.decisions.distillery_region.answer_type == "derived_choice"


def test_legacy_enum_extractor_validates_ontology_and_copies_source_facts():
    class Chain:
        def invoke(self, _input):
            return {
                "whiskey_name": "Example",
                "whiskey_type": "Bourbon",
                "whiskey_country_of_origin": "United States",
                "distillery_region": "Kentucky",
                "is_blend": False,
            }

    result = extract_legacy_enum(
        SourceReview(uuid="legacy-1", user="reviewer", rating=91, review_text="Review"),
        chain=Chain(),
    )
    assert result.uuid == "legacy-1"
    assert result.user == "reviewer"
    assert result.rating == 91
    assert result.whiskey_type.value == "Bourbon"
    assert result.distillery_region.value == "Kentucky"
    assert "enum" in str(Whiskey.model_json_schema())


def test_direct_legacy_structured_baseline_uses_full_enum_schema_and_copies_source():
    from src.whiskey_structures import Whiskey

    class Responses:
        def parse(self, **kwargs):
            assert kwargs["text_format"] is Whiskey
            parsed = Whiskey(whiskey_type="Scotch", whiskey_country_of_origin="Scotland", distillery_region="Speyside")
            return type("Response", (), {"output_parsed": parsed, "usage": {}})()

    client = type("Client", (), {"responses": Responses()})()
    record = LegacyEnumStructuredExtractor(client=client).extract(SourceReview(uuid="baseline-1", user="u", rating=80, review_text="Review"))
    assert record.metadata.whiskey_type.value == "Scotch"
    assert record.metadata.uuid == "baseline-1"
