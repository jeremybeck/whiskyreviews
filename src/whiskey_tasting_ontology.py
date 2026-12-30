"""EWA-primary whiskey tasting ontology with Aromaster source crosswalks."""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, computed_field, create_model, model_validator


ONTOLOGY_VERSION = "whiskey-tasting-v1"


class SensoryPhase(str, Enum):
    NOSE = "nose"
    PALATE = "palate"
    FINISH = "finish"


class FlavorFamily(str, Enum):
    FRUITY = "fruity"
    FLORAL = "floral"
    PEATY = "peaty"
    CEREAL = "cereal"
    WOODY = "woody"
    FEINTY = "feinty"
    SPICY = "spicy"
    SULPHURY = "sulphury"


class ConceptLevel(str, Enum):
    FAMILY = "family"
    SUBFAMILY = "subfamily"
    DESCRIPTOR = "descriptor"
    OTHER = "other"


class OriginStage(str, Enum):
    GRAIN = "grain"
    FERMENTATION = "fermentation"
    DISTILLATION_FEINTS = "distillation_feints"
    PEAT_KILNING = "peat_kilning"
    OAK_MATURATION = "oak_maturation"
    WINE_CASK_MATURATION = "wine_cask_maturation"
    SULPHUR_MANAGEMENT = "sulphur_management"


class BasicTaste(str, Enum):
    SWEET = "sweet"
    SOUR = "sour"
    BITTER = "bitter"
    SALTY = "salty"
    UMAMI = "umami"


class Body(str, Enum):
    LIGHT = "light"
    MEDIUM = "medium"
    FULL = "full"


class Texture(str, Enum):
    THIN = "thin"
    SILKY = "silky"
    CREAMY = "creamy"
    OILY = "oily"
    WAXY = "waxy"
    CHEWY = "chewy"
    SYRUPY = "syrupy"


class Heat(str, Enum):
    SOFT = "soft"
    WARMING = "warming"
    HOT = "hot"
    FIERY = "fiery"


class Astringency(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class FinishLength(str, Enum):
    SHORT = "short"
    MEDIUM = "medium"
    LONG = "long"
    LINGERING = "lingering"


class Balance(str, Enum):
    BALANCED = "balanced"
    UNBALANCED = "unbalanced"


class Complexity(str, Enum):
    SIMPLE = "simple"
    MODERATE = "moderate"
    COMPLEX = "complex"


_ROWS: list[dict[str, Any]] = []


def _add(
    concept_id: str,
    label: str,
    level: ConceptLevel,
    family: FlavorFamily | None,
    *,
    parent: str | None = None,
    aliases: tuple[str, ...] = (),
    ewa: tuple[str, ...] = (),
    aromaster: tuple[str, ...] = (),
    origins: tuple[OriginStage, ...] = (),
    related: tuple[str, ...] = (),
) -> None:
    _ROWS.append({
        "concept_id": concept_id, "label": label, "level": level, "family": family,
        "parent_id": parent, "aliases": aliases,
        "source_terms": {"EWA": list(ewa), "Aromaster": list(aromaster)},
        "source_paths": [f"EWA > {term}" for term in ewa] + [f"Aromaster > {term}" for term in aromaster],
        "possible_origins": list(origins), "related_concepts": list(related),
    })


# Broad EWA families remain valid observations when the source is nonspecific.
for family, label, origins in (
    (FlavorFamily.FRUITY, "Fruity", (OriginStage.FERMENTATION,)),
    (FlavorFamily.FLORAL, "Floral", (OriginStage.FERMENTATION,)),
    (FlavorFamily.PEATY, "Peaty", (OriginStage.PEAT_KILNING,)),
    (FlavorFamily.CEREAL, "Cereal", (OriginStage.GRAIN,)),
    (FlavorFamily.WOODY, "Woody", (OriginStage.OAK_MATURATION,)),
    (FlavorFamily.FEINTY, "Feinty", (OriginStage.DISTILLATION_FEINTS,)),
    (FlavorFamily.SPICY, "Spicy", (OriginStage.OAK_MATURATION, OriginStage.WINE_CASK_MATURATION)),
    (FlavorFamily.SULPHURY, "Sulphury", (OriginStage.SULPHUR_MANAGEMENT,)),
):
    aromaster_terms = (label, "Maturation in charred toasted barrels") if family in (
        FlavorFamily.WOODY, FlavorFamily.SPICY,
    ) else (label,)
    _add(family.value, label, ConceptLevel.FAMILY, family, ewa=(label,), aromaster=aromaster_terms, origins=origins)


def _sub(identifier: str, label: str, family: FlavorFamily, *, parent: str | None = None,
         ewa=(), aromaster=(), aliases=(), origins=()) -> None:
    _add(identifier, label, ConceptLevel.SUBFAMILY, family, parent=parent or family.value,
         ewa=tuple(ewa), aromaster=tuple(aromaster), aliases=tuple(aliases), origins=tuple(origins))


def _leaf(identifier: str, label: str, family: FlavorFamily, parent: str, *, ewa=(), aromaster=(), aliases=(), origins=(), related=()) -> None:
    _add(identifier, label, ConceptLevel.DESCRIPTOR, family, parent=parent,
         ewa=tuple(ewa), aromaster=tuple(aromaster), aliases=tuple(aliases),
         origins=tuple(origins), related=tuple(related))


# Fruity
_sub("fruity.fresh_fruit", "Fresh fruit", FlavorFamily.FRUITY, ewa=("Fruity > Fresh Fruit",), aromaster=("Fruity",), origins=(OriginStage.FERMENTATION,))
for identifier, label, source in (
    ("fruity.citrus", "Citrus", "Citrus"), ("fruity.tropical", "Tropical fruit", "Tropical Fruits"),
    ("fruity.pome", "Pome and orchard fruit", "Pome Fruits"), ("fruity.stone", "Stone fruit", "Stone Fruits"),
    ("fruity.berries", "Berries", "Red Berries"), ("fruity.dried", "Dried fruit", "Dried Fruits"),
):
    ewa_terms = ("Fruity > Citrus",) if identifier == "fruity.citrus" else (
        ("Fruity > Fresh Fruit",) if identifier != "fruity.dried" else ()
    )
    parent = "fruity.fresh_fruit" if identifier != "fruity.dried" else None
    _sub(identifier, label, FlavorFamily.FRUITY, parent=parent, ewa=ewa_terms,
         aromaster=(source,), origins=(OriginStage.FERMENTATION,))
_sub("fruity.estery", "Estery", FlavorFamily.FRUITY, ewa=("Fruity > Estery",), origins=(OriginStage.FERMENTATION,))
_sub("fruity.sweets", "Fruity sweets", FlavorFamily.FRUITY, ewa=("Fruity > Fruity Sweets",), origins=(OriginStage.FERMENTATION,))
for slug, label in (("lime", "Lime"), ("lemon", "Lemon"), ("grapefruit", "Grapefruit"), ("tangerine", "Tangerine"), ("orange_peel", "Orange peel")):
    _leaf(f"fruity.citrus.{slug}", label, FlavorFamily.FRUITY, "fruity.citrus", aromaster=(f"Citrus > {label}",), origins=(OriginStage.FERMENTATION,))
for slug, label in (("guava", "Guava"), ("melon", "Melon"), ("mango", "Mango"), ("banana", "Banana"), ("pineapple", "Pineapple"), ("passion_fruit", "Passion fruit")):
    _leaf(f"fruity.tropical.{slug}", label, FlavorFamily.FRUITY, "fruity.tropical", aromaster=(f"Tropical Fruits > {label}",), origins=(OriginStage.FERMENTATION,))
for slug, label, source_family in (("pear", "Pear", "Tropical Fruits"), ("green_apple", "Green apple", "Pome Fruits"), ("apple", "Apple", "Pome Fruits")):
    _leaf(f"fruity.pome.{slug}", label, FlavorFamily.FRUITY, "fruity.pome",
          aromaster=(f"{source_family} > {label}",), origins=(OriginStage.FERMENTATION,))
for slug, label in (("peach", "Peach"), ("cherry", "Cherry"), ("plum", "Plum")):
    _leaf(f"fruity.stone.{slug}", label, FlavorFamily.FRUITY, "fruity.stone", aromaster=(f"Stone Fruits > {label}",), origins=(OriginStage.FERMENTATION,))
for slug, label in (("raspberry", "Raspberry"), ("blackcurrant", "Blackcurrant"), ("blackberry", "Blackberry")):
    _leaf(f"fruity.berries.{slug}", label, FlavorFamily.FRUITY, "fruity.berries", aromaster=(f"Red Berries > {label}",), origins=(OriginStage.FERMENTATION,))
for slug, label in (("prune", "Prune"), ("dried_fig", "Dried fig"), ("dried_apricot", "Dried apricot")):
    _leaf(f"fruity.dried.{slug}", label, FlavorFamily.FRUITY, "fruity.dried", aromaster=(f"Dried Fruits > {label}",), origins=(OriginStage.FERMENTATION, OriginStage.WINE_CASK_MATURATION))

# Floral, including the Aromaster Grassy family.
_sub("floral.flowers", "Fresh flowers", FlavorFamily.FLORAL, ewa=("Floral > Fresh Flowers",), aromaster=("Floral",), origins=(OriginStage.FERMENTATION,))
_sub("floral.perfumed", "Perfumed", FlavorFamily.FLORAL, ewa=("Floral > Perfumed",), origins=(OriginStage.FERMENTATION,))
_sub("floral.leafy_green", "Leafy and green", FlavorFamily.FLORAL, ewa=("Floral > Leafy",), aromaster=("Grassy",), origins=(OriginStage.FERMENTATION,))
_sub("floral.herbal", "Plant-house and herbal", FlavorFamily.FLORAL, ewa=("Floral > Plant House",), aromaster=("Grassy",), origins=(OriginStage.FERMENTATION,))
for slug, label in (("orange_blossom", "Orange blossom"), ("rose", "Rose"), ("heather", "Heather"), ("geranium", "Geranium"), ("lavender", "Lavender"), ("violet", "Violet")):
    _leaf(f"floral.flowers.{slug}", label, FlavorFamily.FLORAL, "floral.flowers", aromaster=(f"Floral > {label}",), origins=(OriginStage.FERMENTATION,))
for slug, label in (("cut_grass", "Cut grass"), ("fern", "Fern"), ("blackcurrant_leaf", "Blackcurrant leaf"), ("ivy_leaf", "Ivy leaf"), ("hay", "Hay")):
    _leaf(f"floral.leafy_green.{slug}", label, FlavorFamily.FLORAL, "floral.leafy_green", aromaster=(f"Grassy > {label}",), origins=(OriginStage.FERMENTATION,))
for slug, label in (("mint", "Mint"), ("eucalyptus", "Eucalyptus"), ("juniper", "Juniper")):
    _leaf(f"floral.herbal.{slug}", label, FlavorFamily.FLORAL, "floral.herbal", aromaster=(f"Grassy > {label}",), origins=(OriginStage.FERMENTATION,))

# Peaty
_sub("peaty.smoky_burnt", "Smoky and burnt", FlavorFamily.PEATY, ewa=("Peaty > Smoky", "Peaty > Burnt"), aromaster=("Peaty > Smoked", "Peaty > Peat"), origins=(OriginStage.PEAT_KILNING,))
_sub("peaty.medicinal", "Medicinal", FlavorFamily.PEATY, ewa=("Peaty > Medicinal",), aromaster=("Peaty > Medicinal",), origins=(OriginStage.PEAT_KILNING,))
_sub("peaty.tar_industrial", "Tar and industrial", FlavorFamily.PEATY, ewa=("Peaty > Tar",), origins=(OriginStage.PEAT_KILNING,))
_sub("peaty.earthy", "Earthy", FlavorFamily.PEATY, aromaster=("Peaty > Earth", "Peaty > Tree moss"), origins=(OriginStage.PEAT_KILNING,))
_sub("peaty.maritime", "Maritime", FlavorFamily.PEATY,
     aromaster=("Peaty > Maritime descriptors",), origins=(OriginStage.PEAT_KILNING,))
for slug, label in (("smoke", "Smoke"), ("peat", "Peat"), ("bacon", "Bacon")):
    _leaf(f"peaty.smoky_burnt.{slug}", label, FlavorFamily.PEATY, "peaty.smoky_burnt", aromaster=(f"Peaty > {label if label != 'Smoke' else 'Smoked'}",), origins=(OriginStage.PEAT_KILNING,))
for slug, label in (("old_band_aid", "Old band-aid"), ("iodine", "Iodine")):
    _leaf(f"peaty.medicinal.{slug}", label, FlavorFamily.PEATY, "peaty.medicinal", aromaster=(f"Peaty > {label}",), origins=(OriginStage.PEAT_KILNING,))
for slug, label in (("tar", "Tar"), ("kerosene", "Kerosene"), ("flint", "Flint")):
    _leaf(f"peaty.tar_industrial.{slug}", label, FlavorFamily.PEATY, "peaty.tar_industrial", aromaster=(f"Peaty > {label}",), origins=(OriginStage.PEAT_KILNING,))
for slug, label in (("earth", "Earth"), ("tree_moss", "Tree moss")):
    _leaf(f"peaty.earthy.{slug}", label, FlavorFamily.PEATY, "peaty.earthy", aromaster=(f"Peaty > {label}",), origins=(OriginStage.PEAT_KILNING,))
for slug, label, parent in (("shellfish", "Shellfish", "peaty.maritime"), ("seaweed", "Seaweed", "peaty.maritime"), ("fish", "Fish", "peaty.maritime"), ("iodine", "Iodine", "peaty.medicinal")):
    if slug != "iodine":
        _leaf(f"{parent}.{slug}", label, FlavorFamily.PEATY, parent, aromaster=(f"Peaty > {label}",), origins=(OriginStage.PEAT_KILNING,))

# Cereal
for identifier, label, ewa_term, aroma_term in (
    ("cereal.dry_grain", "Dry grain", "Cereal > Dry Cereal", "Cereal"),
    ("cereal.wet_starchy", "Wet and starchy cereal", "Cereal > Wet Cereal", "Cereal"),
    ("cereal.malty", "Malty", "Cereal > Malty", "Cereal"),
    ("cereal.yeasty", "Yeasty", "Cereal > Yeasty", "Yeasty"),
    ("cereal.roasted", "Roasted", "", "Roasted"),
):
    _sub(identifier, label, FlavorFamily.CEREAL, ewa=((ewa_term,) if ewa_term else ()), aromaster=(aroma_term,), origins=(OriginStage.GRAIN, OriginStage.FERMENTATION))
for slug, label, parent, source in (
    ("corn", "Corn", "cereal.dry_grain", "Cereal"), ("biscuit", "Biscuit", "cereal.dry_grain", "Cereal"),
    ("potato", "Potato", "cereal.wet_starchy", "Cereal"), ("malt", "Malt", "cereal.malty", "Cereal"),
    ("bread", "Bread", "cereal.yeasty", "Yeasty"), ("liquorice", "Liquorice", "cereal.roasted", "Roasted"),
    ("coffee", "Coffee", "cereal.roasted", "Roasted"), ("chocolate", "Chocolate", "cereal.roasted", "Roasted"),
    ("toast", "Toast", "cereal.roasted", "Roasted"),
):
    _leaf(f"{parent}.{slug}", label, FlavorFamily.CEREAL, parent, aromaster=(f"{source} > {label}",), origins=(OriginStage.GRAIN, OriginStage.FERMENTATION))

# Woody
_sub("woody.oak_wood", "Oak and wood", FlavorFamily.WOODY, ewa=("Woody > Oaky",), aromaster=("Woody",), origins=(OriginStage.OAK_MATURATION,))
_sub("woody.nutty", "Nutty", FlavorFamily.WOODY, ewa=("Woody > Nutty",), aromaster=("Nutty",), origins=(OriginStage.OAK_MATURATION,))
_sub("woody.vanilla_coconut", "Vanilla and coconut", FlavorFamily.WOODY, ewa=("Woody > Vanilla", "Woody > Coconut"), aromaster=("Nutty",), origins=(OriginStage.OAK_MATURATION,))
_sub("woody.sweet_cask", "Sweet cask", FlavorFamily.WOODY, aromaster=("Nutty",), origins=(OriginStage.OAK_MATURATION,))
for slug, label in (("pine", "Pine"), ("cedar", "Cedar"), ("sandalwood", "Sandalwood"), ("oak", "Oak")):
    _leaf(f"woody.oak_wood.{slug}", label, FlavorFamily.WOODY, "woody.oak_wood", aromaster=(f"Woody > {label}",), origins=(OriginStage.OAK_MATURATION,))
for slug, label in (("walnut", "Walnut"), ("hazelnut", "Hazelnut"), ("almond", "Almond")):
    _leaf(f"woody.nutty.{slug}", label, FlavorFamily.WOODY, "woody.nutty", aromaster=(f"Nutty > {label}",), origins=(OriginStage.OAK_MATURATION,))
for slug, label in (("vanilla", "Vanilla"), ("coconut", "Coconut")):
    _leaf(f"woody.vanilla_coconut.{slug}", label, FlavorFamily.WOODY, "woody.vanilla_coconut", aromaster=(f"Nutty > {label}",), origins=(OriginStage.OAK_MATURATION,))
for slug, label in (("honey", "Honey"), ("caramel", "Caramel")):
    _leaf(f"woody.sweet_cask.{slug}", label, FlavorFamily.WOODY, "woody.sweet_cask", aromaster=(f"Nutty > {label}",), origins=(OriginStage.OAK_MATURATION,))

# Feinty
for identifier, label, ewa_term in (
    ("feinty.waxy_fatty", "Waxy and fatty", ""), ("feinty.plastic", "Plastic", "Feinty > Plastic"),
    ("feinty.sweaty", "Sweaty", "Feinty > Sweaty"), ("feinty.tobacco_tea", "Tobacco and tea", "Feinty > Tobacco"),
    ("feinty.leathery", "Leathery", "Feinty > Leathery"),
):
    _sub(identifier, label, FlavorFamily.FEINTY, ewa=((ewa_term,) if ewa_term else ()), aromaster=("Feinty",), origins=(OriginStage.DISTILLATION_FEINTS,))
for slug, label, parent in (
    ("candle_wax", "Candle wax", "feinty.waxy_fatty"), ("butter", "Butter", "feinty.waxy_fatty"),
    ("black_tea", "Black tea", "feinty.tobacco_tea"), ("tobacco", "Tobacco", "feinty.tobacco_tea"),
    ("leather", "Leather", "feinty.leathery"),
):
    _leaf(f"{parent}.{slug}", label, FlavorFamily.FEINTY, parent, aromaster=(f"Feinty > {label}",), origins=(OriginStage.DISTILLATION_FEINTS,))

# Spicy and wine-cask extractives.
_sub("spicy.fresh_spice", "Fresh spice", FlavorFamily.SPICY, ewa=("Spicy > Ginger",), aromaster=("Spicy",), origins=(OriginStage.OAK_MATURATION,))
_sub("spicy.dried_spice", "Dried spice", FlavorFamily.SPICY, ewa=("Spicy > Dried Spices",), aromaster=("Spicy",), origins=(OriginStage.OAK_MATURATION,))
_sub("spicy.peppery", "Peppery", FlavorFamily.SPICY, ewa=("Spicy > Peppery",), aromaster=("Spicy",), origins=(OriginStage.OAK_MATURATION,))
_sub("spicy.wine_cask", "Wine and sherry cask", FlavorFamily.SPICY, ewa=("Spicy > Sherried",), aromaster=("Winey", "Winery"), origins=(OriginStage.WINE_CASK_MATURATION,))
for slug, label, parent in (
    ("anise", "Anise", "spicy.dried_spice"), ("ginger", "Ginger", "spicy.fresh_spice"),
    ("black_pepper", "Black pepper", "spicy.peppery"), ("nutmeg", "Nutmeg", "spicy.dried_spice"),
    ("coriander_seeds", "Coriander seeds", "spicy.dried_spice"), ("cloves", "Cloves", "spicy.dried_spice"),
    ("cinnamon", "Cinnamon", "spicy.dried_spice"),
):
    _leaf(f"{parent}.{slug}", label, FlavorFamily.SPICY, parent, aromaster=(f"Spicy > {label}",), origins=(OriginStage.OAK_MATURATION,))
for slug, label in (("sherry", "Sherry"), ("madeira", "Madeira")):
    _leaf(f"spicy.wine_cask.{slug}", label, FlavorFamily.SPICY, "spicy.wine_cask", aromaster=(f"Winey > {label}",), origins=(OriginStage.WINE_CASK_MATURATION,))

# Sulphury, including deliberate EWA-primary crosswalk exceptions.
_sub("sulphury.cooked_vegetable", "Cooked vegetable", FlavorFamily.SULPHURY, ewa=("Sulphury > Cooked Vegetables",), origins=(OriginStage.SULPHUR_MANAGEMENT,))
_sub("sulphury.meaty_savory", "Meaty and savory", FlavorFamily.SULPHURY, ewa=("Sulphury > Meaty",), aromaster=("Yeasty",), origins=(OriginStage.SULPHUR_MANAGEMENT, OriginStage.FERMENTATION))
_sub("sulphury.struck_match", "Struck match", FlavorFamily.SULPHURY, ewa=("Sulphury > Struck Match",), origins=(OriginStage.SULPHUR_MANAGEMENT,))
_sub("sulphury.rubbery", "Rubbery", FlavorFamily.SULPHURY, ewa=("Sulphury > Rubbery",), aromaster=("Peaty > Rubber",), origins=(OriginStage.SULPHUR_MANAGEMENT,))
for slug, label in (("gravy", "Gravy"), ("sausage", "Sausage")):
    _leaf(f"sulphury.meaty_savory.{slug}", label, FlavorFamily.SULPHURY, "sulphury.meaty_savory", aromaster=(f"Yeasty > {label}",), origins=(OriginStage.SULPHUR_MANAGEMENT, OriginStage.FERMENTATION))
_leaf("sulphury.rubbery.rubber", "Rubber", FlavorFamily.SULPHURY, "sulphury.rubbery", aromaster=("Peaty > Rubber",), origins=(OriginStage.SULPHUR_MANAGEMENT,))

# Stable abstention/fallback concepts; these are project extensions, not wheel terms.
for family in FlavorFamily:
    _add(f"other.{family.value}", f"Other {family.value}", ConceptLevel.OTHER, family,
         parent=family.value, aliases=(f"other {family.value}",),
         origins=())
_add("other.unknown", "Other or unknown family", ConceptLevel.OTHER, None, aliases=("other",))


def _enum_name(identifier: str) -> str:
    return identifier.upper().replace(".", "_").replace("-", "_")


TastingConceptId = Enum(
    "TastingConceptId", {_enum_name(row["concept_id"]): row["concept_id"] for row in _ROWS}, type=str,
)


class ConceptDefinition(BaseModel):
    concept_id: TastingConceptId
    label: str
    level: ConceptLevel
    family: FlavorFamily | None
    parent_id: TastingConceptId | None = None
    aliases: tuple[str, ...] = ()
    source_terms: dict[str, list[str]] = Field(default_factory=dict)
    source_paths: tuple[str, ...] = ()
    possible_origins: tuple[OriginStage, ...] = ()
    related_concepts: tuple[TastingConceptId, ...] = ()


CONCEPTS: dict[TastingConceptId, ConceptDefinition] = {
    TastingConceptId(row["concept_id"]): ConceptDefinition.model_validate(row) for row in _ROWS
}

SOURCE_CROSSWALK: dict[str, dict[str, tuple[TastingConceptId, ...]]] = {"EWA": {}, "Aromaster": {}}
_crosswalk_lists: dict[str, dict[str, list[TastingConceptId]]] = {"EWA": {}, "Aromaster": {}}
for concept in CONCEPTS.values():
    for source, terms in concept.source_terms.items():
        for term in terms:
            _crosswalk_lists[source].setdefault(term.casefold(), []).append(concept.concept_id)
for source, terms in _crosswalk_lists.items():
    SOURCE_CROSSWALK[source] = {
        term: tuple(dict.fromkeys(concepts)) for term, concepts in terms.items()
    }


def concept_definition(concept_id: TastingConceptId | str) -> ConceptDefinition:
    return CONCEPTS[TastingConceptId(concept_id)]


def family_for(concept_id: TastingConceptId | str) -> FlavorFamily | None:
    return concept_definition(concept_id).family


def concepts_for_families(families: set[FlavorFamily], *, include_unknown: bool = True) -> list[TastingConceptId]:
    values = [concept_id for concept_id, definition in CONCEPTS.items() if definition.family in families]
    if include_unknown:
        values.append(TastingConceptId("other.unknown"))
    return sorted(set(values), key=lambda item: item.value)


def validate_registry() -> list[str]:
    errors: list[str] = []
    identifiers = [row["concept_id"] for row in _ROWS]
    for duplicate in sorted({item for item in identifiers if identifiers.count(item) > 1}):
        errors.append(f"{duplicate}: duplicate stable ID")
    for concept_id, definition in CONCEPTS.items():
        if definition.parent_id and definition.parent_id not in CONCEPTS:
            errors.append(f"{concept_id.value}: missing parent {definition.parent_id.value}")
        if definition.level != ConceptLevel.OTHER and not definition.source_paths:
            errors.append(f"{concept_id.value}: missing source provenance")
        if definition.level != ConceptLevel.OTHER and definition.family is None:
            errors.append(f"{concept_id.value}: missing canonical family")
        if definition.parent_id:
            parent = CONCEPTS.get(definition.parent_id)
            if parent and parent.family != definition.family:
                errors.append(f"{concept_id.value}: parent belongs to another family")
        visited: set[TastingConceptId] = set()
        current = definition
        while current.parent_id:
            if current.parent_id in visited:
                errors.append(f"{concept_id.value}: parent cycle")
                break
            visited.add(current.parent_id)
            current = CONCEPTS[current.parent_id]
    return errors


class TastingObservation(BaseModel):
    phase: SensoryPhase
    concept_id: TastingConceptId


class WhiskeyTastingProfile(BaseModel):
    observations: list[TastingObservation] = Field(default_factory=list)
    basic_tastes: list[BasicTaste] = Field(default_factory=list)
    body: Body | None = None
    textures: list[Texture] = Field(default_factory=list)
    heat: Heat | None = None
    astringency: Astringency | None = None
    finish_length: FinishLength | None = None
    balance: Balance | None = None
    complexity: Complexity | None = None

    @model_validator(mode="after")
    def deduplicate(self) -> "WhiskeyTastingProfile":
        seen: set[tuple[SensoryPhase, TastingConceptId]] = set()
        unique: list[TastingObservation] = []
        for observation in self.observations:
            key = (observation.phase, observation.concept_id)
            if key not in seen:
                seen.add(key)
                unique.append(observation)
        self.observations = unique
        self.basic_tastes = list(dict.fromkeys(self.basic_tastes))
        self.textures = list(dict.fromkeys(self.textures))
        return self

    def legacy_tags(self, phase: SensoryPhase) -> list[str]:
        return sorted({observation.concept_id.value for observation in self.observations if observation.phase == phase})


def restricted_tasting_profile_model(families: set[FlavorFamily]) -> type[BaseModel]:
    allowed = concepts_for_families(families, include_unknown=False)
    if not allowed:
        return create_model(
            "RestrictedWhiskeyTastingProfileNoFamilies",
            observations=(list[TastingObservation], Field(default_factory=list, max_length=0)),
            basic_tastes=(list[BasicTaste], Field(default_factory=list)),
            body=(Body | None, None),
            textures=(list[Texture], Field(default_factory=list)),
            heat=(Heat | None, None),
            astringency=(Astringency | None, None),
            finish_length=(FinishLength | None, None),
            balance=(Balance | None, None),
            complexity=(Complexity | None, None),
        )
    allowed_enum = Enum(
        "AllowedTastingConceptId", {_enum_name(item.value): item.value for item in allowed}, type=str,
    )
    observation = create_model(
        "RestrictedTastingObservation",
        phase=(SensoryPhase, ...),
        concept_id=(allowed_enum, ...),
    )
    return create_model(
        "RestrictedWhiskeyTastingProfile",
        observations=(list[observation], Field(default_factory=list)),
        basic_tastes=(list[BasicTaste], Field(default_factory=list)),
        body=(Body | None, None),
        textures=(list[Texture], Field(default_factory=list)),
        heat=(Heat | None, None),
        astringency=(Astringency | None, None),
        finish_length=(FinishLength | None, None),
        balance=(Balance | None, None),
        complexity=(Complexity | None, None),
    )
