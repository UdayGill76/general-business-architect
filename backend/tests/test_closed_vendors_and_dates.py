"""Closed vendors stay out of every offer; event dates must be today or later."""

from datetime import date, timedelta

import pytest

from app import store
from app.config import settings
from app.data import closed_vendors
from app.data.vendor_service import get_candidates, listed_catalog
from app.llm.heuristics import event_date_problem, parse_date
from app.models.schemas import PlanStatus, TaskSpec, VendorCategory

TODAY = date(2026, 12, 3)


@pytest.fixture
def closed_file(tmp_path, monkeypatch):
    path = tmp_path / "closed_vendors.json"
    monkeypatch.setattr(closed_vendors, "CLOSED_FILE", path)
    closed_vendors._closed.cache_clear()
    yield path
    closed_vendors._closed.cache_clear()


@pytest.fixture
def listed_source(monkeypatch):
    monkeypatch.setattr(settings, "vendor_source", "listed")


def _patiala_catering_spec():
    return TaskSpec(raw_request="IEEE convention in Patiala for 100 guests", occasion="convention",
                    guest_count=100, budget=500_000, city="Patiala")


def test_reported_vendor_is_dropped_in_every_city(closed_file, listed_source):
    kohinoor = [v for v in listed_catalog() if v.name == "Kohinoor Catering Service"]
    assert len({v.city for v in kohinoor}) > 1  # one listing shown under several cities

    closed_vendors.report_closed(kohinoor[0])

    assert all(closed_vendors.is_closed(v) for v in kohinoor)
    offered = get_candidates(VendorCategory.CATERING, _patiala_catering_spec())
    assert "Kohinoor Catering Service" not in {v.name for v in offered}


def test_shipped_list_already_excludes_kohinoor(listed_source):
    closed_vendors._closed.cache_clear()
    offered = get_candidates(VendorCategory.CATERING, _patiala_catering_spec())
    assert "Kohinoor Catering Service" not in {v.name for v in offered}


def test_report_closed_reoffers_the_same_category(closed_file):
    state = store.create_plan("Wedding for 50 guests in Patiala, budget 50 lakhs.")
    assert state["status"] == PlanStatus.CHOOSING_VENDOR
    category = state["choosing_category"]
    named = [o.vendor for o in state["category_options"] if not o.vendor.id.startswith("range:")]
    if not named:
        pytest.skip("only price ranges offered here")
    gone = named[0]

    resumed = store.prepare_report_closed(state["request_id"], gone.id)
    result = None
    for result in store.stream_chosen_graph(state["request_id"], resumed):
        pass

    assert result["choosing_category"] == category
    assert gone.id not in {o.vendor.id for o in result["category_options"]}
    assert result["interaction_count"] == state.get("interaction_count", 0)
    assert closed_vendors.is_closed(gone)


def test_report_closed_needs_an_option_on_screen(closed_file):
    state = store.create_plan("Wedding for 50 guests in Patiala, budget 50 lakhs.")
    with pytest.raises(store.InvalidPlanStateError):
        store.prepare_report_closed(state["request_id"], "not-an-option")


@pytest.mark.parametrize(
    "value, ok",
    [
        (TODAY, True),
        (TODAY + timedelta(days=90), True),
        (date(2024, 5, 1), False),
        (TODAY - timedelta(days=1), False),
        (date(2040, 1, 1), False),
    ],
)
def test_event_date_rule(value, ok):
    assert (event_date_problem(value, today=TODAY) is None) is ok


def test_past_date_in_the_request_is_not_taken():
    assert parse_date("convention on 2024-03-10", today=TODAY) is None
    assert parse_date("convention on 10 March 2024", today=TODAY) is None
    assert parse_date("convention on 2027-03-10", today=TODAY) == "2027-03-10"


def test_details_card_refuses_a_past_date(monkeypatch):
    monkeypatch.setattr(settings, "ask_event_details", True)
    state = store.create_plan("IEEE convention for 100 people at Thapar University Patiala, budget 4.05 lakh")
    assert state["status"] == PlanStatus.NEEDS_DETAILS
    with pytest.raises(store.InvalidPlanStateError, match="already passed"):
        store.submit_event_details(state["request_id"], {"date": "2024-06-01"}, None)
