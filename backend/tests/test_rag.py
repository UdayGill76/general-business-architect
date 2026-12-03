"""Retrieval tests run against a real local ChromaDB index (Chroma's bundled embedding
model, no network once cached). The index is built once for this module."""

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.data.vendor_service import get_candidates, rank_by_preference
from app.models.schemas import TaskSpec, VendorCategory


@pytest.fixture(scope="module")
def rag_dir():
    # The app's own index: a cache of the data files that rebuilds only when they change,
    # so this suite pays the embedding cost once rather than on every run.
    return "chroma_db"


@pytest.fixture(autouse=True)
def rag_on(rag_dir):
    from app.rag import index

    original = (settings.rag_enabled, settings.chroma_dir, settings.vendor_source)
    settings.rag_enabled, settings.chroma_dir, settings.vendor_source = True, rag_dir, "listed"
    index._client.cache_clear()
    yield
    settings.rag_enabled, settings.chroma_dir, settings.vendor_source = original
    index._client.cache_clear()


def test_every_retrieved_vendor_and_range_carries_a_source():
    from app.rag.index import search

    for hit in search("banquet hall price per plate", limit=10) + search("price range for decor", kind="range", limit=5):
        assert hit["url"], hit


def test_city_and_category_filters_are_exact():
    from app.rag.index import search

    hits = search("garden lawn", kind="vendor", city="Jaipur", category="venue", limit=5)
    assert hits and all(h["city"] == "Jaipur" and h["category"] == "venue" for h in hits)


def test_preferences_reorder_options_by_meaning_not_just_tags():
    spec = TaskSpec(raw_request="wedding in Lucknow", city="Lucknow", guest_count=200, budget=2_000_000,
                    preferences=["garden", "lawn"])
    ranked = rank_by_preference(get_candidates(VendorCategory.VENUE, spec), spec.preferences)
    assert "lawn" in ranked[0].name.lower()


def test_range_price_answers_are_grounded_in_retrieved_evidence():
    from app.llm.provider import price_evidence

    spec = TaskSpec(raw_request="puja in Ooty", city="Ooty", guest_count=50, budget=100_000, event_kind="religious")
    pandit = get_candidates(VendorCategory.PANDIT, spec)[0]
    evidence = price_evidence(pandit)
    assert evidence["price_basis"] == "range" and "99Pandit" in evidence["range_evidence"]


def test_evidence_endpoint_filters_to_the_city_named_in_the_query():
    from app.main import app

    hits = TestClient(app).get("/api/evidence", params={"q": "garden venue in Jaipur", "kind": "vendor"}).json()
    assert hits and all(h["city"] == "Jaipur" for h in hits)
