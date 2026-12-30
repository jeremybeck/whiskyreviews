import pytest
from pydantic import ValidationError

from src.decision_extraction import HybridWhiskeyExtractor
from scripts.run_tasting_ontology_pilot import _family_terms
from src.whiskey_structures import SourceReview
from src.whiskey_tasting_ontology import (
    CONCEPTS,
    SOURCE_CROSSWALK,
    ConceptLevel,
    FlavorFamily,
    SensoryPhase,
    TastingConceptId,
    WhiskeyTastingProfile,
    concept_definition,
    concepts_for_families,
    family_for,
    restricted_tasting_profile_model,
    validate_registry,
)


def test_registry_is_valid_and_preserves_broad_and_other_concepts():
    assert validate_registry() == []
    assert concept_definition("fruity").level is ConceptLevel.FAMILY
    assert concept_definition("fruity.citrus").parent_id == TastingConceptId("fruity.fresh_fruit")
    assert concept_definition("fruity.pome.pear").source_paths == ("Aromaster > Tropical Fruits > Pear",)
    assert TastingConceptId("other.fruity") in concepts_for_families({FlavorFamily.FRUITY})
    assert TastingConceptId("other.unknown") in concepts_for_families(set())


def test_both_source_wheel_transcriptions_have_crosswalk_entries():
    ewa_terms = """Fruity,Fresh Fruit,Estery,Citrus,Fruity Sweets,Floral,Fresh Flowers,Perfumed,Leafy,Plant House,Peaty,Smoky,Medicinal,Burnt,Tar,Cereal,Dry Cereal,Wet Cereal,Malty,Yeasty,Woody,Vanilla,Nutty,Coconut,Oaky,Feinty,Plastic,Sweaty,Tobacco,Leathery,Spicy,Sherried,Ginger,Peppery,Dried Spices,Sulphury,Cooked Vegetables,Meaty,Struck Match,Rubbery""".split(",")
    aromaster_terms = """Fruity,Citrus,Tropical Fruits,Pome Fruits,Stone Fruits,Red Berries,Dried Fruits,Floral,Grassy,Cereal,Yeasty,Roasted,Feinty,Peaty,Nutty,Woody,Spicy,Winey,Maturation in charred toasted barrels,lime,lemon,grapefruit,tangerine,orange peel,guava,melon,mango,banana,pineapple,passion fruit,pear,green apple,apple,peach,cherry,plum,raspberry,blackcurrant,blackberry,prune,dried fig,dried apricot,orange blossom,rose,heather,geranium,lavender,violet,cut grass,fern,eucalyptus,mint,juniper,blackcurrant leaf,ivy leaf,hay,potato,malt,biscuit,corn,toast,chocolate,coffee,liquorice,bread,sausage,gravy,leather,tobacco,black tea,butter,candle wax,smoked,peat,earth,tree moss,medicinal,old band-aid,bacon,tar,rubber,kerosene,flint,shellfish,seaweed,iodine,fish,caramel,honey,vanilla,coconut,almond,hazelnut,walnut,oak,sandalwood,cedar,pine,anise,ginger,black pepper,nutmeg,coriander seeds,cinnamon,cloves,sherry,madeira""".split(",")
    for source, expected in (("EWA", ewa_terms), ("Aromaster", aromaster_terms)):
        terminals = {term.split(">")[-1].strip().casefold() for term in SOURCE_CROSSWALK[source]}
        assert {term.casefold() for term in expected} <= terminals


def test_pilot_stratification_terms_use_registry_labels():
    terms = _family_terms()
    assert "fruity" in terms[FlavorFamily.FRUITY]
    assert "lemon" in terms[FlavorFamily.FRUITY]


@pytest.mark.parametrize(("source_term", "expected_family"), [
    ("Grassy", FlavorFamily.FLORAL),
    ("Winey", FlavorFamily.SPICY),
    ("Peaty > Rubber", FlavorFamily.SULPHURY),
    ("Yeasty > Gravy", FlavorFamily.SULPHURY),
    ("Yeasty > Sausage", FlavorFamily.SULPHURY),
    ("Peaty > Shellfish", FlavorFamily.PEATY),
    ("Peaty > Seaweed", FlavorFamily.PEATY),
    ("Peaty > Iodine", FlavorFamily.PEATY),
    ("Peaty > Fish", FlavorFamily.PEATY),
])
def test_aromaster_crosswalk_exceptions(source_term, expected_family):
    concept_ids = SOURCE_CROSSWALK["Aromaster"][source_term.casefold()]
    assert any(family_for(concept_id) is expected_family for concept_id in concept_ids)


def test_profile_deduplicates_and_projects_stable_legacy_ids():
    profile = WhiskeyTastingProfile.model_validate({
        "observations": [
            {"phase": "nose", "concept_id": "fruity"},
            {"phase": "nose", "concept_id": "fruity"},
            {"phase": "palate", "concept_id": "fruity.dried.dried_apricot"},
        ]
    })
    assert len(profile.observations) == 2
    assert profile.legacy_tags(SensoryPhase.NOSE) == ["fruity"]
    assert profile.legacy_tags(SensoryPhase.PALATE) == ["fruity.dried.dried_apricot"]


def test_restricted_schema_rejects_a_non_admitted_family_but_keeps_core_axes():
    model = restricted_tasting_profile_model({FlavorFamily.FRUITY})
    accepted = model.model_validate({"body": "full", "observations": [
        {"phase": "nose", "concept_id": "fruity.citrus.lemon"}
    ]})
    assert accepted.body.value == "full"
    with pytest.raises(ValidationError):
        model.model_validate({"observations": [
            {"phase": "nose", "concept_id": "woody.oak_wood.oak"}
        ]})


class Answer:
    def __init__(self, name, *, choice=None, probability=None, confidence=0.9):
        self.name = name
        self.choice = choice
        self.probability = probability
        self.confidence = confidence
        self.probabilities = {str(choice): confidence} if choice is not None else {}


class TastingDecisions:
    def create(self, **kwargs):
        names = {question["name"] for question in kwargs["questions"]}
        if "distillery_region" in names:
            raise AssertionError("Ireland region must be derived without another request")
        answers = [
            Answer("whiskey_type", choice="Irish"),
            Answer("whiskey_country_of_origin", choice="Ireland"),
            Answer("is_blend", probability=0.1),
        ]
        for family in FlavorFamily:
            probability = 0.9 if family is FlavorFamily.FRUITY else 0.1
            answers.append(Answer(f"tasting_family_{family.value}", probability=probability))
        return type("Response", (), {"answers": answers, "usage": {}})()


class TastingResponses:
    def parse(self, **kwargs):
        parsed = kwargs["text_format"].model_validate({
            "whiskey_name": "Example",
            "tasting_profile": {
                "observations": [{"phase": "nose", "concept_id": "fruity.citrus.lemon"}],
                "body": "medium",
            },
        })
        return type("Response", (), {"output_parsed": parsed, "usage": {}})()


class TastingClient:
    decisions = TastingDecisions()
    responses = TastingResponses()


def test_hybrid_uses_positive_family_probability_and_derives_legacy_tags():
    thresholds = {
        "whiskey_type": 0.8, "whiskey_country_of_origin": 0.8,
        "is_blend": 0.8, "distillery_region": 0.8,
    }
    record = HybridWhiskeyExtractor(client=TastingClient(), thresholds=thresholds).extract(
        SourceReview(uuid="tasting", review_text="Lemon on the nose with a medium body.")
    )
    assert record.decisions.tasting_families["fruity"].accepted
    assert record.decisions.tasting_families["woody"].confidence == 0.1
    assert not record.decisions.tasting_families["woody"].accepted
    assert record.tasting_family_probabilities["fruity"] == 0.9
    assert record.tasting_family_probabilities["woody"] == 0.1
    assert record.metadata.nose_tags == ["fruity.citrus.lemon"]
    assert record.metadata.palette_tags == []
    assert record.metadata.tasting_profile.body.value == "medium"
    assert record.ontology_version == "whiskey-tasting-v1"
