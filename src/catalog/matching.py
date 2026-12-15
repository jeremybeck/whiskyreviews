"""Read-only catalog proposals from producer and expression evidence."""
from collections import defaultdict
from dataclasses import asdict, dataclass
import sqlite3

from bson.json_util import loads

from ..durable_identity import digest
from ..durable_models import WhiskeyIdentityFacts
from ..identity_rules import DISTILLERIES, REGISTRY_VERSION, SOURCE, expression, normalize_producer

RULE_VERSION = "catalog-preview-v1"
_GENERIC = {"whisky", "whiskey", "scotch", "bourbon", "rye", "single malt", "blend"}


def expression_key(value: str) -> str:
    value = value.replace("’", "").replace("'", "")
    return expression(value)


@dataclass(frozen=True)
class ProductClaim:
    review_id: str
    unit_id: str
    source_url: str
    product_label: str
    facts: WhiskeyIdentityFacts


@dataclass(frozen=True)
class CatalogProduct:
    expression_id: str
    label: str
    alias: str
    scope_producer_id: str | None
    producers: tuple[tuple[str, str, str], ...]
    age_status: str
    age_years: int | None


def _lead(facts: WhiskeyIdentityFacts) -> tuple[tuple[str, str], ...]:
    return tuple((role, normalize_producer(name, field)) for role, field, name in (
        ("distiller", "distillery", facts.distillery), ("bottler", "bottler", facts.bottler)
    ) if name)


def _supported(product: CatalogProduct, leads: tuple[tuple[str, str], ...]) -> bool:
    if not leads:
        return False
    matching_producers = set()
    for role, name in leads:
        role_records = {(record_name, producer_id) for r, record_name, producer_id in product.producers if r == role}
        matches = {producer_id for record_name, producer_id in role_records if record_name == name}
        if role_records and not matches:
            return False
        matching_producers.update(matches)
    return bool(matching_producers) and (
        product.scope_producer_id is None or product.scope_producer_id in matching_producers
    )


def preview_matches(claims: list[ProductClaim], products: list[CatalogProduct]) -> dict:
    index = defaultdict(list)
    for product in products:
        index[expression_key(product.alias)].append(product)
    groups = {}
    region_reviews = defaultdict(set)
    for claim in sorted(claims, key=lambda c: c.review_id):
        facts = claim.facts
        key = expression_key(claim.product_label)
        leads = _lead(facts)
        options = index.get(key, ())
        candidates = {
            option.expression_id for option in options
            if _supported(option, leads)
            and not (option.age_status != "unknown" and facts.age_status != "unknown"
                     and (option.age_status, option.age_years) != (facts.age_status, facts.age))
        }
        if facts.multiple_products or not key or key in _GENERIC:
            action = "review_generic_or_multiple_products"
        elif len(candidates) == 1:
            action = "propose_expression_assignment"
        elif candidates or options:
            action = "review_ambiguous_candidates"
        elif leads and facts.whiskey_name:
            action = "review_expression_creation"
        else:
            action = "review_missing_producer"
        distillery = normalize_producer(facts.distillery)
        region = DISTILLERIES.get(distillery)
        geography = None
        if region and facts.region and facts.region.value != region:
            geography = {"observed": facts.region.value, "suggested": region,
                         "source": SOURCE, "registry_version": REGISTRY_VERSION}
            region_reviews[distillery, facts.region.value, region].add(claim.review_id)
        group_key = (action, key, leads, tuple(sorted(candidates)), facts.age_status, facts.age)
        group_id = digest([RULE_VERSION, group_key])
        group = groups.setdefault(group_id, {
            "proposal_id": group_id, "action": action, "expression_key": key,
            "candidate_ids": sorted({option.expression_id for option in options}),
            "supported_candidate_ids": sorted(candidates), "reviews": [],
        })
        raw_facts = facts.model_dump(mode="json")
        group["reviews"].append({
            "review_id": claim.review_id, "unit_id": claim.unit_id, "source_url": claim.source_url,
            "product_label": claim.product_label, "facts": raw_facts, "region_conflict": geography,
            "input_hash": digest(asdict(claim) | {"facts": raw_facts}),
        })
    for group in groups.values():
        group["review_count"] = len(group["reviews"])
    region_conflicts = [
        {"distillery": distillery, "observed": observed, "suggested": suggested,
         "review_count": len(reviews), "review_ids": sorted(reviews), "source": SOURCE,
         "registry_version": REGISTRY_VERSION}
        for (distillery, observed, suggested), reviews in
        sorted(region_reviews.items(), key=lambda entry: (-len(entry[1]), entry[0]))
    ]
    return {
        "version": RULE_VERSION,
        "catalog_hash": digest(sorted((asdict(p) for p in products), key=digest)),
        "groups": sorted(groups.values(), key=lambda g: (-g["review_count"], g["proposal_id"])),
        "region_conflicts": region_conflicts,
        "proposes_release_assignments": False,
    }


def catalog_products(conn: sqlite3.Connection) -> list[CatalogProduct]:
    """Read active expression names and aliases with their matching facts."""
    producer_names = defaultdict(set)
    for row in conn.execute("""
        SELECT producer_id, display_name AS name FROM producer
        UNION SELECT producer_id, alias AS name FROM producer_alias
    """):
        producer_names[row["producer_id"]].add(row["name"])
    producers = defaultdict(set)
    for row in conn.execute("SELECT * FROM expression_producer"):
        role = row["role"]
        field = "distillery" if role == "distiller" else "bottler"
        for name in producer_names[row["producer_id"]]:
            producers[row["expression_id"]].add((role, normalize_producer(name, field), row["producer_id"]))
    return [
        CatalogProduct(row["expression_id"], row["display_name"], row["alias"], row["scope_producer_id"],
                       tuple(sorted(producers[row["expression_id"]])), row["age_status"], row["age_years"])
        for row in conn.execute("""
            SELECT expression_id, display_name, display_name AS alias, NULL AS scope_producer_id,
                   age_status, age_years FROM expression e
            WHERE NOT EXISTS (SELECT 1 FROM expression_redirect r WHERE r.source_id = e.expression_id)
            UNION
            SELECT e.expression_id, e.display_name, a.alias, a.scope_producer_id, e.age_status, e.age_years
            FROM expression e JOIN expression_alias a USING (expression_id)
            WHERE NOT EXISTS (SELECT 1 FROM expression_redirect r WHERE r.source_id = e.expression_id)
        """)
    ]


def preview_catalog(conn: sqlite3.Connection, run_id: str) -> dict:
    """Read staged data and accepted aliases without modifying assignments."""
    if conn.execute("SELECT 1 FROM extraction_run WHERE run_id = ?", (run_id,)).fetchone() is None:
        raise ValueError(f"Unknown staged run {run_id!r}")
    products = catalog_products(conn)
    claims = [
        ProductClaim(row["review_id"], row["unit_id"], row["permalink"], row["product_label"],
                     WhiskeyIdentityFacts.model_validate(loads(row["raw_claims"])["identities"][0]["facts"]))
        for row in conn.execute("""
            SELECT r.review_id, u.unit_id, u.raw_claims, u.product_label, p.permalink
            FROM active_tasting r
            JOIN extraction_unit u ON r.selected_unit_id = u.unit_id
            JOIN source_content s ON r.content_id = s.content_id
            JOIN source_post p ON s.post_id = p.post_id
            LEFT JOIN review_assignment a USING (review_id)
            WHERE r.run_id = ? AND a.review_id IS NULL
        """, (run_id,))
    ]
    return preview_matches(claims, products) | {"run_id": run_id}
