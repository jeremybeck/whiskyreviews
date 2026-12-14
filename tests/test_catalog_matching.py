from src.catalog.matching import CatalogProduct, ProductClaim, preview_matches
from src.durable_models import WhiskeyIdentityFacts


def test_matching_preserves_editions_and_separates_claims_from_geography():
    producer = (("distiller", "talisker", "p1"),)
    products = [
        CatalogProduct("standard", "Talisker 10", "Talisker 10 Year", "p1", producer, "stated", 10),
        CatalogProduct("edition", "Talisker Distillers Edition", "Talisker Distillers Edition",
                       "p1", producer, "unknown", None),
    ]
    facts = WhiskeyIdentityFacts(whiskey_name="Talisker", distillery="Talisker", age=10, region="Islay")
    claims = [
        ProductClaim("review-1", "unit-1", "url", "Talisker Distiller’s Edition", facts),
        ProductClaim("review-2", "unit-2", "url", "Talisker 10 yo", facts),
    ]
    report = preview_matches(claims, products)
    assert report == preview_matches(list(reversed(claims)), list(reversed(products)))
    assert {g["reviews"][0]["review_id"]: g["supported_candidate_ids"] for g in report["groups"]} == {
        "review-1": ["edition"], "review-2": ["standard"],
    }
    assert all(g["reviews"][0]["region_conflict"]["observed"] == "Islay" for g in report["groups"])
    assert report["proposes_release_assignments"] is False


def test_name_only_and_wrong_producer_require_review():
    product = CatalogProduct("e1", "Reserve 12", "Reserve 12", "p1",
                             (("distiller", "oak", "p1"),), "stated", 12)
    for facts in (WhiskeyIdentityFacts(whiskey_name="Reserve"),
                  WhiskeyIdentityFacts(whiskey_name="Reserve", distillery="Ash")):
        report = preview_matches([ProductClaim("r1", "u1", "url", "Reserve 12", facts)], [product])
        assert report["groups"][0]["action"] == "review_ambiguous_candidates"
        assert report["groups"][0]["supported_candidate_ids"] == []
