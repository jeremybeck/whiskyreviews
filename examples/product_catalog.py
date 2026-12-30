"""Run with: python examples/product_catalog.py --api-key YOUR_KEY --mode hybrid"""

from __future__ import annotations

import argparse
import sys
from enum import Enum
from pathlib import Path
from typing import Annotated

from openai import OpenAI
from pydantic import BaseModel, Field

# Permit direct execution from a copied project that places this example beside
# the copyable ``ontology_extraction`` directory.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ontology_extraction import Decision, OntologyExtractor


class ProductCategory(str, Enum):
    SOFTWARE = "Software"
    HARDWARE = "Hardware"
    SERVICE = "Service"
    OTHER = "Other"


class Country(str, Enum):
    UNITED_STATES = "United States"
    IRELAND = "Ireland"
    OTHER = "Other"


class Region(str, Enum):
    CALIFORNIA = "California"
    NEW_YORK = "New York"
    IRELAND = "Ireland"
    OTHER = "Other"


class ProductMetadata(BaseModel):
    category: Annotated[
        ProductCategory | None,
        Decision.choice("Classify the product category using stated evidence only."),
    ] = None
    country: Annotated[
        Country | None,
        Decision.choice("Classify the producer country using stated evidence only."),
    ] = None
    is_bundle: Annotated[
        bool | None,
        Decision.predicate("Is this product explicitly described as a bundle?"),
    ] = None
    region: Annotated[
        Region | None,
        Decision.choice(
            "Classify the producer region using stated evidence only.",
            depends_on="country",
            allowed_by_parent={
                Country.UNITED_STATES: [Region.CALIFORNIA, Region.NEW_YORK],
                Country.IRELAND: [Region.IRELAND],
                Country.OTHER: [Region.OTHER],
            },
        ),
    ] = None
    product_name: str | None = None
    producer: str | None = None
    features: list[str] = Field(default_factory=list)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--api-key", required=True)
    parser.add_argument("--mode", choices=("structured", "hybrid"), default="hybrid")
    args = parser.parse_args()

    extractor = OntologyExtractor(
        ProductMetadata,
        mode=args.mode,
        client=OpenAI(api_key=args.api_key),
        thresholds={"category": 0.80, "country": 0.80, "is_bundle": 0.85, "region": 0.80},
    )
    result = extractor.extract(
        "Acme Cloud Suite is a California software bundle with managed analytics and backups.",
        context={"source_id": "example-1", "title": "Acme Cloud Suite announcement"},
    )
    print(result.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
