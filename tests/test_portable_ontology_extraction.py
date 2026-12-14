from enum import Enum
from typing import Annotated

import pytest
from pydantic import BaseModel

from ontology_extraction import Decision, ExtractionError, OntologyExtractor


class Category(str, Enum):
    BOURBON = "Bourbon"
    OTHER = "Other"


class Country(str, Enum):
    UNITED_STATES = "United States"
    IRELAND = "Ireland"


class Region(str, Enum):
    KENTUCKY = "Kentucky"
    TENNESSEE = "Tennessee"
    IRELAND = "Ireland"


class Product(BaseModel):
    category: Annotated[Category | None, Decision.choice("Classify the product category.")] = None
    country: Annotated[Country | None, Decision.choice("Classify the product country.")] = None
    is_bundle: Annotated[bool | None, Decision.predicate("Is this explicitly a bundle?")] = None
    region: Annotated[
        Region | None,
        Decision.choice(
            "Classify the region for the accepted country.",
            depends_on="country",
            allowed_by_parent={
                Country.UNITED_STATES: [Region.KENTUCKY, Region.TENNESSEE],
                Country.IRELAND: [Region.IRELAND],
            },
        ),
    ] = None
    name: str | None = None
    tags: list[str] = []


class Answer:
    def __init__(self, name, *, choice=None, probability=None, confidence=0.9):
        self.name = name
        self.choice = choice
        self.probability = probability
        self.confidence = confidence
        self.probabilities = {str(choice): confidence} if choice is not None else {"true": probability, "false": 1 - probability}


class Responses:
    def __init__(self):
        self.schemas = []

    def parse(self, **kwargs):
        self.schemas.append(kwargs["text_format"])
        names = set(kwargs["text_format"].model_fields)
        values = {
            "category": "Bourbon", "country": "United States", "is_bundle": False,
            "region": "Kentucky", "name": "Example Dram", "tags": ["oak"],
        }
        parsed = kwargs["text_format"].model_validate({name: values[name] for name in names})
        usage = {"input_tokens": 10, "output_tokens": 4, "total_tokens": 14}
        return type("Response", (), {"output_parsed": parsed, "usage": usage})()


class Decisions:
    def __init__(self, country="United States"):
        self.country = country
        self.requests = []

    def create(self, **kwargs):
        self.requests.append(kwargs)
        names = {question["name"] for question in kwargs["questions"]}
        if "region" in names:
            answers = [Answer("region", choice="Kentucky")]
        else:
            answers = [
                Answer("category", choice="Bourbon"),
                Answer("country", choice=self.country),
                Answer("is_bundle", probability=0.2, confidence=0.8),
            ]
        usage = {"input_tokens": 20, "total_tokens": 20}
        return type("Response", (), {"answers": answers, "usage": usage})()


class Client:
    def __init__(self, country="United States"):
        self.responses = Responses()
        self.decisions = Decisions(country)


def test_structured_mode_uses_full_schema_and_returns_usage_metrics():
    client = Client()
    result = OntologyExtractor(Product, mode="structured", client=client).extract("Review", {"title": "Title"})
    assert set(client.responses.schemas[0].model_fields) == set(Product.model_fields)
    assert result.data.category is Category.BOURBON
    assert result.audit.decisions == {}
    assert result.metrics.structured_outputs.requests == 1
    assert result.metrics.structured_outputs.estimated_cost_usd > 0


def test_other_and_null_remain_distinct_ontology_values():
    known_outside_taxonomy = Product(category=Category.OTHER, country=None)
    assert known_outside_taxonomy.category is Category.OTHER
    assert known_outside_taxonomy.country is None


def test_invalid_decision_marker_is_rejected_when_extractor_is_built():
    class Invalid(BaseModel):
        name: Annotated[str | None, Decision.choice("This must be an enum")] = None

    with pytest.raises(ValueError, match="Enum"):
        OntologyExtractor(Invalid, client=Client())


def test_non_nullable_decision_field_is_rejected_so_null_remains_available():
    class Invalid(BaseModel):
        category: Annotated[Category, Decision.choice("Category")]

    with pytest.raises(ValueError, match="nullable"):
        OntologyExtractor(Invalid, client=Client())


def test_hybrid_splits_fields_restricts_dependent_choices_and_keeps_raw_rejection():
    client = Client()
    result = OntologyExtractor(
        Product, client=client,
        thresholds={"category": 0.8, "country": 0.8, "is_bundle": 0.9, "region": 0.8},
    ).extract("Review")
    assert set(client.responses.schemas[0].model_fields) == {"name", "tags"}
    assert len(client.decisions.requests) == 2
    assert [item["value"] for item in client.decisions.requests[1]["questions"][0]["choices"]] == ["Kentucky", "Tennessee"]
    assert result.data.region is Region.KENTUCKY
    assert result.data.is_bundle is None
    assert result.audit.decisions["is_bundle"].raw_value == 0.2
    assert not result.audit.decisions["is_bundle"].accepted
    assert result.metrics.decisions.requests == 2


def test_single_dependent_choice_is_derived_without_a_second_request():
    client = Client(country="Ireland")
    result = OntologyExtractor(Product, client=client).extract("Irish review")
    assert len(client.decisions.requests) == 1
    assert result.data.region is Region.IRELAND
    assert result.audit.decisions["region"].status == "derived"


def test_extract_many_accepts_mapping_inputs():
    client = Client()
    results = OntologyExtractor(Product, mode="structured", client=client).extract_many([
        {"text": "one", "context": {"source": 1}}, {"text": "two"},
    ])
    assert [result.data.name for result in results] == ["Example Dram", "Example Dram"]


def test_provider_error_has_stage_and_partial_audit():
    class BrokenResponses:
        def parse(self, **_kwargs):
            raise RuntimeError("provider unavailable")

    client = Client()
    client.responses = BrokenResponses()
    with pytest.raises(ExtractionError) as error:
        OntologyExtractor(Product, mode="structured", client=client).extract("review")
    assert error.value.stage == "structured_outputs"
    assert error.value.audit.mode == "structured"
