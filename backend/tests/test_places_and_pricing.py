import pytest

from app import store
from app.compliance.engine import evaluate_compliance
from app.config import settings
from app.core.financial_validator import validate_budget
from app.data.places import find_place_in_text, resolve_place
from app.data.vendor_service import get_candidates, listed_catalog, range_for
from app.models.schemas import LineItemKind, PlanStatus, ProposalLineItem, TaskSpec, VendorCategory


@pytest.fixture
def listed_source():
    settings.vendor_source = "listed"
    yield
    settings.vendor_source = "mock"


@pytest.mark.parametrize(
    "name,city,state,tier",
    [
        ("Mumbai", "Mumbai", "Maharashtra", 1),
        ("bombay", "Mumbai", "Maharashtra", 1),
        ("Bangalore", "Bengaluru", "Karnataka", 1),
        ("Lucknow", "Lucknow", "Uttar Pradesh", 2),
        ("gurgaon", "Gurugram", "Haryana", 2),
        ("Allahabad", "Prayagraj", "Uttar Pradesh", 2),
        ("Patiala", "Patiala", "Punjab", 3),
        ("Shimla", "Shimla", "Himachal Pradesh", 3),
        ("Leh", "Leh", "Ladakh", 3),
    ],
)
def test_resolves_city_state_and_official_tier(name, city, state, tier):
    place = resolve_place(name)
    assert (place.city, place.state, place.tier) == (city, state, tier)


def test_close_misspelling_still_resolves():
    assert resolve_place("Lucknw").city == "Lucknow"


def test_state_named_in_request_picks_between_same_named_towns():
    assert resolve_place("Aurangabad", context="haldi in Aurangabad, Bihar").state == "Bihar"
    assert resolve_place("Aurangabad").state == "Maharashtra"


def test_unknown_place_is_tier_three_and_marked_unknown():
    place = resolve_place("Some Small Village", context="in Some Small Village, Odisha")
    assert place.tier == 3 and not place.known and place.state == "Odisha"


@pytest.mark.parametrize(
    "text",
    [
        "Plan a wedding for 300 guests, budget 25 lakh",
        "corporate conference for 150 people with open bar and live music, budget 8 lakh",
        "birthday party at home for 50 guests with cake and balloons, 1 lakh budget",
        "engagement ceremony at a farmhouse near the highway, traditional decor",
    ],
)
def test_text_scan_does_not_invent_a_city(text):
    assert find_place_in_text(text) is None


def test_text_scan_finds_any_indian_city():
    assert find_place_in_text("a college fest in Guwahati for 2000 students").state == "Assam"
    assert find_place_in_text("puja at our house in Varanasi").tier == 2


def test_every_listed_vendor_carries_its_source_and_date():
    vendors = listed_catalog()
    assert len(vendors) > 100
    for v in vendors:
        assert v.price_basis == "listed"
        assert v.price_source_url and v.price_source_url.startswith("https://")
        assert v.price_checked_on
        assert v.unit_cost > 0


def test_every_tier_and_category_has_a_range_derived_from_listings():
    for tier in (1, 2, 3):
        for category in VendorCategory:
            rng = range_for(tier, category)
            assert 0 < rng["low"] < rng["high"]
            if "samples" in rng:
                assert rng["samples"] > 0 and "listed prices" in rng["basis"]
            else:
                assert rng["sources"] and all(url.startswith("https://") for url in rng["sources"])


def test_city_with_listings_offers_only_real_venues(listed_source):
    spec = TaskSpec(raw_request="wedding in Lucknow", city="Lucknow", guest_count=300, budget=2_000_000)
    venues = get_candidates(VendorCategory.VENUE, spec)
    assert len(venues) >= 3
    assert all(v.price_basis == "listed" and v.includes_catering for v in venues)


def test_city_without_listings_offers_ranges_never_a_made_up_price(listed_source):
    # A town with no listings on any site GEP collects from (Ooty now has some).
    spec = TaskSpec(raw_request="wedding in Kasauli", city="Kasauli", guest_count=150, budget=1_200_000)
    for category in VendorCategory:
        options = get_candidates(category, spec)
        assert [o.price_basis for o in options] == ["range", "range", "range"]
        for o in options:
            assert o.unit_cost_low < o.unit_cost_high
            assert o.unit_cost == (o.unit_cost_low + o.unit_cost_high) / 2
            assert "no listed price" in o.name


def test_non_veg_request_uses_the_listed_non_veg_price(listed_source):
    veg = TaskSpec(raw_request="wedding in Lucknow", city="Lucknow", guest_count=100, budget=2_000_000)
    non_veg = TaskSpec(raw_request="wedding in Lucknow, non-veg", city="Lucknow", guest_count=100, budget=2_000_000)
    wadhwa_veg = next(v for v in get_candidates(VendorCategory.VENUE, veg) if v.name == "Wadhwa Banquets")
    wadhwa_nv = next(v for v in get_candidates(VendorCategory.VENUE, non_veg) if v.name == "Wadhwa Banquets")
    assert (wadhwa_veg.unit_cost, wadhwa_nv.unit_cost) == (799, 1096)


def _vendor_line(subtotal, low=None, high=None):
    return ProposalLineItem(
        kind=LineItemKind.VENDOR, category=VendorCategory.DECOR, vendor_id="x", vendor_name="x",
        unit_cost=subtotal, pricing_unit="flat", quantity=1, subtotal=subtotal, subtotal_low=low, subtotal_high=high,
    )


def test_budget_check_uses_midpoint_and_flags_a_high_end_overrun():
    result = validate_budget([_vendor_line(90_000, 70_000, 110_000), _vendor_line(5_000)], budget=100_000)
    assert result.within_budget and result.total_cost == 95_000
    assert (result.total_low, result.total_high) == (75_000, 115_000)
    assert result.high_end_over_budget


def test_compliance_uses_the_resolved_state():
    mohali = TaskSpec(raw_request="wedding in Mohali", city="Mohali", state="Punjab", guest_count=100, budget=1_000_000)
    assert evaluate_compliance(mohali).jurisdiction == "IN-PB"
    gurugram = TaskSpec(raw_request="party in Gurugram", city="Gurugram", state="Haryana", guest_count=100, budget=1_000_000)
    assert evaluate_compliance(gurugram).jurisdiction == "IN-HR"  # partly researched state
    kolkata = TaskSpec(raw_request="party in Kolkata", city="Kolkata", state="West Bengal", guest_count=100, budget=1_000_000)
    report = evaluate_compliance(kolkata)
    assert report.jurisdiction is None and "West Bengal" in report.coverage_note


SCENARIOS = [
    "Wedding in Patiala for 300 guests, budget 15 lakh",
    "Wedding in Delhi for 400 guests, budget 30 lakh, non-veg",
    "Reception in Chandigarh for 250 guests, budget 12 lakh",
    "Wedding in Mumbai for 200 guests, budget 20 lakh",
    "Sangeet in Jaipur for 150 guests, budget 10 lakh",
    "Wedding in Chennai for 500 guests, budget 18 lakh",
    "Engagement in Hyderabad for 120 guests, budget 6 lakh",
    "Wedding in Guwahati for 300 guests, budget 12 lakh",
    "Wedding in Varanasi for 250 guests, budget 10 lakh",
    "Wedding in Ooty, Tamil Nadu for 150 guests, budget 12 lakh",
    "Wedding in Leh for 80 guests, budget 8 lakh",
    "Anniversary party in Kochi for 100 guests, budget 4 lakh",
]


@pytest.mark.parametrize("request_text", SCENARIOS)
def test_any_city_in_india_reaches_a_priced_plan(listed_source, request_text):
    state = store.create_plan(request_text)
    assert state["task_spec"].city_tier in (1, 2, 3)
    for _ in range(10):
        if state["status"] != PlanStatus.CHOOSING_VENDOR:
            break
        option = state["category_options"][0].vendor
        state = store.prepare_choose_vendor(state["request_id"], state["choosing_category"], option.id)
        for state in store.stream_chosen_graph(state["request_id"], state):
            pass
    assert state["status"] == PlanStatus.AWAITING_APPROVAL, state.get("failure_reason")
    proposal = state["proposal"]
    vendor_lines = [li for li in proposal.line_items if li.is_vendor]
    assert vendor_lines and all(li.price_basis in ("listed", "range") for li in vendor_lines)
    assert not any(li.category == VendorCategory.CATERING for li in vendor_lines)
    assert proposal.total_cost == pytest.approx(sum(li.subtotal for li in proposal.line_items))
    assert proposal.total_low <= proposal.total_cost <= proposal.total_high


from app.data.vendor_service import OSM_FILE, osm_index  # noqa: E402

needs_osm = pytest.mark.skipif(not OSM_FILE.exists(), reason="OpenStreetMap extract not built")


@needs_osm
def test_map_vendors_are_real_names_with_honest_ranges(listed_source):
    rows = [r for rows in osm_index().values() for r in rows]
    assert len(rows) > 1000
    city = next(c for (c, cat), rs in osm_index().items() if cat == "cake" and len(rs) >= 3)
    spec = TaskSpec(raw_request=f"birthday in {city}", city=city, guest_count=50, budget=300_000, event_kind="birthday")
    cakes = get_candidates(VendorCategory.CAKE, spec)
    from_map = [v for v in cakes if v.id.startswith("osm:")]
    assert from_map
    for v in from_map:
        assert v.price_basis == "range" and v.unit_cost_low < v.unit_cost_high
        assert v.price_source_url.startswith("https://www.openstreetmap.org/")
        assert "no listed price" not in v.name


@needs_osm
def test_listed_prices_still_come_before_map_vendors(listed_source):
    spec = TaskSpec(raw_request="wedding in Delhi", city="Delhi", guest_count=200, budget=3_000_000)
    venues = get_candidates(VendorCategory.VENUE, spec)
    listed = [v for v in venues if v.price_basis == "listed"]
    # Listed prices are never capped; map vendors only top a short listed pool up to 8.
    assert len(listed) >= 3
    if len(listed) >= 8:
        assert all(v.price_basis == "listed" for v in venues)
    else:
        assert len(venues) <= 8


from app.planning.preferences import filter_by_preferences  # noqa: E402


def test_preferences_show_only_matching_vendors_in_their_own_category(listed_source):
    spec = TaskSpec(raw_request="wedding in Lucknow", city="Lucknow", guest_count=200, budget=3_000_000,
                    preferences=["garden venue", "DJ"])
    venues, applied, matched = filter_by_preferences(get_candidates(VendorCategory.VENUE, spec), spec.preferences, VendorCategory.VENUE)
    assert applied == ["garden"] and matched
    garden_words = ("lawn", "garden", "bagh", "farm")
    assert venues and all(
        any(w in v.name.lower() for w in garden_words) or v.venue_type == "farmhouse" for v in venues
    )


def test_unmatched_preference_keeps_every_option_and_says_so(listed_source):
    spec = TaskSpec(raw_request="wedding in Lucknow", city="Lucknow", guest_count=200, budget=3_000_000, preferences=["rooftop"])
    all_venues = get_candidates(VendorCategory.VENUE, spec)
    shown, applied, matched = filter_by_preferences(all_venues, spec.preferences, VendorCategory.VENUE)
    assert applied == ["rooftop"] and not matched and shown == all_venues
