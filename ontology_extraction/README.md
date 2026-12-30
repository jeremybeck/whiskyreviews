# Portable Ontology Extraction

Copy the entire `ontology_extraction/` directory into a Python project. Its
only runtime dependencies are:

```bash
pip install 'openai>=3.26.0' 'pydantic>=2'
```

The package never reads an API-key environment variable. Pass either a ready
`OpenAI` client or an `api_key` to `OntologyExtractor`.

## Define an output ontology

Use a normal Pydantic model. Add `Decision.choice` to enum fields and
`Decision.predicate` to boolean fields that should use the Decisions API.
Everything without a `Decision` marker remains a Structured Outputs field.

```python
from enum import Enum
from typing import Annotated
from pydantic import BaseModel, Field
from ontology_extraction import Decision

class Country(str, Enum):
    US = "United States"
    IRELAND = "Ireland"
    OTHER = "Other"

class Region(str, Enum):
    KENTUCKY = "Kentucky"
    TENNESSEE = "Tennessee"
    IRELAND = "Ireland"
    OTHER = "Other"

class Metadata(BaseModel):
    country: Annotated[Country | None, Decision.choice("Classify country from explicit evidence.")] = None
    region: Annotated[
        Region | None,
        Decision.choice(
            "Classify the region from explicit evidence.",
            depends_on="country",
            allowed_by_parent={
                Country.US: [Region.KENTUCKY, Region.TENNESSEE],
                Country.IRELAND: [Region.IRELAND],
                Country.OTHER: [Region.OTHER],
            },
        ),
    ] = None
    product_name: str | None = None
    tags: list[str] = Field(default_factory=list)
```

`null` means evidence is absent or rejected by the configured confidence
threshold. `Other` is a legitimate, explicit category—use it only if the text
supports a known value outside the taxonomy.

## Extract

```python
from openai import OpenAI
from ontology_extraction import OntologyExtractor

client = OpenAI(api_key=api_key)  # supplied by your application
extractor = OntologyExtractor(
    Metadata,
    mode="hybrid",                 # or "structured"
    client=client,
    thresholds={"country": 0.80, "region": 0.80},
)
result = extractor.extract(review_text, context={"title": review_title})

metadata = result.data
audit = result.audit
metrics = result.metrics
payload = result.model_dump(mode="json")
```

`structured` makes one Structured Outputs request for the whole model.
`hybrid` sends marked fields through Decisions, then sends only unmarked fields
through Structured Outputs. Dependent choice fields run after their accepted
parent; a single permitted child is derived without an API call.

Thresholds default to `0.0` so a first pilot materializes all provider answers.
Set audited field-level thresholds before treating decisions as production data.
The raw answer, probability distribution, and acceptance state are always kept
in `result.audit`.

## Cost and persistence

Each result records request count, token use, estimated token cost, and summed
provider wall time by method. The bundled Luna rate card is explicit and can be
replaced with `RateCard(...)` if pricing changes.

The package does not write databases or files. Persist
`result.model_dump(mode="json")` in the caller's chosen storage layer.

## Migrating an existing whiskey-style extractor

Keep source facts such as review ID, author, and rating outside the output
model, and pass product text plus source facts in `context`. Define whiskey
type, country, region, and blend fields with `Decision` markers; leave product
name, producer, age, year, and tasting tags unmarked. Your application can then
attach its source facts to the returned `result.data` deterministically.
