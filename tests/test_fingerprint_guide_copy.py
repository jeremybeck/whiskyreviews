"""The ported teaching copy must stay within its canonical ontology family."""
import json
from pathlib import Path

from src.whiskey_tasting_ontology import CONCEPTS, ConceptLevel, FlavorFamily


def test_guide_copy_matches_canonical_ontology():
    copy = json.loads((Path(__file__).resolve().parents[1] / "app/src/lib/fingerprint-families.json").read_text())
    assert set(copy) == {family.value for family in FlavorFamily}
    for family, content in copy.items():
        concepts = [c for c in CONCEPTS.values() if c.family and c.family.value == family]
        assert content["name"] == CONCEPTS[family].label
        # Includes is the complete subfamily vocabulary, excluding Other.
        assert set(content["includes"]) == {c.label for c in concepts if c.level == ConceptLevel.SUBFAMILY}
        assert len(content["examples"]) == 3
        assert set(content["examples"]) <= {c.label for c in concepts if c.level == ConceptLevel.DESCRIPTOR}
        assert set(content["origins"]) == {o.value.replace("_", " ") for o in CONCEPTS[family].possible_origins}
