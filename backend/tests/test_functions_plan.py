"""Events with several functions (Haldi, Sangeet, Wedding; Day 1, Day 2): each function
gets its own venue, food and decor stops at its own guest count, shared vendors are
booked once, and the reserve check still keeps the whole multi-day plan within budget."""

import pytest

from app import store
from app.agents.logistics import max_interactions
from app.config import settings
from app.documents.sheets import cost_breakdown
from app.models.schemas import EventFunction, PlanStatus, TaskSpec, VendorCategory as C, VenueType
from app.planning.slots import Slot, event_days, slots_for
from tests.helpers import walk_to_approval

WEDDING = "Wedding for 300 guests in Patiala on 14 February 2027, budget {budget} lakh"
FUNCTIONS = [
    {"name": "Haldi", "date": "2027-02-12", "guest_count": 60, "venue_type": "residence"},
    {"name": "Sangeet", "date": "2027-02-13", "guest_count": 200},
    {"name": "Wedding", "date": "2027-02-14", "guest_count": 300},
]


def _plan(monkeypatch, budget=60, functions=FUNCTIONS):
    monkeypatch.setattr(settings, "ask_event_details", True)
    state = store.create_plan(WEDDING.format(budget=budget))
    assert state["status"] == PlanStatus.NEEDS_DETAILS
    rid = state["request_id"]
    resumed = store.submit_event_details(rid, {"functions": functions}, None)
    for state in store.stream_chosen_graph(rid, resumed):
        pass
    return state


def _vendors(state):
    return [li for li in state["proposal"].line_items if li.is_vendor]


def test_single_function_stops_are_plain_categories():
    spec = TaskSpec(raw_request="", budget=1, event_kind="wedding")
    assert [s.key for s in slots_for(spec)] == ["venue", "catering", "decor", "photography", "entertainment"]


def test_each_function_gets_its_own_stops_and_shared_ones_come_once():
    spec = TaskSpec(raw_request="", budget=1, event_kind="wedding", functions=[
        EventFunction(id="haldi", name="Haldi", venue_type=VenueType.RESIDENCE),
        EventFunction(id="sangeet", name="Sangeet"),
    ])
    keys = [s.key for s in slots_for(spec)]
    # A function at home needs no venue; the photographer is booked once.
    assert "venue@haldi" not in keys and "catering@haldi" in keys
    assert keys[:4] == ["catering@haldi", "decor@haldi", "entertainment@haldi", "venue@sangeet"]
    assert keys.count("photography") == 1 and keys[-1] == "photography"
    assert Slot.parse("decor@sangeet") == Slot(C.DECOR, "sangeet")
    assert max_interactions(spec) >= 2 * len(keys)


def test_undated_functions_count_as_separate_days():
    spec = TaskSpec(raw_request="", budget=1, functions=[
        EventFunction(id="a", name="A", date="2027-02-13"), EventFunction(id="b", name="B", date="2027-02-13"),
        EventFunction(id="c", name="C"),
    ])
    assert event_days(spec) == 2


def test_multi_function_wedding_is_planned_per_function_within_budget(monkeypatch):
    state = _plan(monkeypatch)
    assert state["status"] == PlanStatus.CHOOSING_VENDOR
    assert state["choosing_category"] == "catering@haldi"  # Haldi is at home: no venue stop
    state = walk_to_approval(state)
    assert state["status"] == PlanStatus.AWAITING_APPROVAL
    spec = state["task_spec"]
    assert [f.name for f in spec.functions] == ["Haldi", "Sangeet", "Wedding"]
    vendors = _vendors(state)
    venues = [li for li in vendors if li.category == C.VENUE]
    assert sorted(li.function_id for li in venues) == ["sangeet", "wedding"]
    # Per-plate prices use that function's own guest count.
    for li in vendors:
        if li.pricing_unit == "per_guest":
            guests = {"haldi": 60, "sangeet": 200, "wedding": 300}[li.function_id]
            assert li.quantity == guests
    photo = [li for li in vendors if li.category == C.PHOTOGRAPHY]
    assert len(photo) == 1 and photo[0].function_id is None and photo[0].quantity == 3
    assert state["proposal"].total_cost <= spec.budget


@pytest.mark.parametrize("budget", [8, 12, 18, 25])
def test_reserve_check_holds_across_functions(monkeypatch, budget):
    """Whatever the budget, picking the first option at every stop never ends over
    budget: either a complete plan within it, or an explained stop."""
    state = walk_to_approval(_plan(monkeypatch, budget=budget))
    if state["status"] == PlanStatus.AWAITING_APPROVAL:
        assert state["proposal"].total_cost <= state["task_spec"].budget
    else:
        assert state["status"] == PlanStatus.NEGOTIATION_FAILED and state["failure_reason"]


def test_use_for_every_function(monkeypatch):
    """The pick is reused when each later function's turn comes, never on top of a venue
    whose price already includes the food there."""
    state = _plan(monkeypatch)
    rid = state["request_id"]
    assert state["choosing_category"] == "catering@haldi"
    caterer = state["category_options"][0].vendor
    resumed = store.prepare_choose_vendor(rid, "catering@haldi", caterer.id, apply_to_all=True)
    assert resumed["standing_picks"] == {"catering": caterer.id}
    for state in store.stream_chosen_graph(rid, resumed):
        pass
    state = walk_to_approval(state)
    assert state["status"] == PlanStatus.AWAITING_APPROVAL
    vendors = _vendors(state)
    for fid in ("haldi", "sangeet", "wedding"):
        food = [li for li in vendors if li.function_id == fid and (li.category == C.CATERING or li.includes_catering)]
        assert len(food) == 1, fid  # fed exactly once: the caterer, or a banquet with food
    reused = [li for li in vendors if li.category == C.CATERING and li.vendor_id == caterer.id]
    assert len(reused) >= 1
    assert state["proposal"].total_cost <= state["task_spec"].budget


def test_change_one_function_only(monkeypatch):
    state = walk_to_approval(_plan(monkeypatch))
    rid = state["request_id"]
    before = {(li.category, li.function_id) for li in _vendors(state)}
    reopened = store.prepare_change_category(rid, "decor@sangeet")
    after = {(li.category, li.function_id) for li in _vendors(reopened)}
    assert before - after == {(C.DECOR, "sangeet")}


def test_cost_breakdown_shows_each_function(monkeypatch):
    state = walk_to_approval(_plan(monkeypatch))
    text = cost_breakdown(state["task_spec"], state["proposal"], {})
    assert "## By function" in text and "| Sangeet |" in text and "| Whole event |" in text


def test_function_list_is_checked(monkeypatch):
    monkeypatch.setattr(settings, "ask_event_details", True)
    rid = store.create_plan(WEDDING.format(budget=60))["request_id"]
    with pytest.raises(store.InvalidPlanStateError, match="name"):
        store.submit_event_details(rid, {"functions": [{"name": " "}]}, None)
    with pytest.raises(store.InvalidPlanStateError, match="at most"):
        store.submit_event_details(rid, {"functions": [{"name": f"Day {i}"} for i in range(9)]}, None)
    with pytest.raises(store.InvalidPlanStateError, match="already passed"):
        store.submit_event_details(rid, {"functions": [{"name": "Day 1", "date": "2024-01-01"}]}, None)
    resumed = store.submit_event_details(rid, {"functions": [{"name": "Day"}, {"name": "Day"}]}, None)
    assert [f.id for f in resumed["task_spec"].functions] == ["day", "day_2"]
