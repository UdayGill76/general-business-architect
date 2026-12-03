from app import store
from app.agents.logistics import (
    CATEGORIES,
    MAX_INTERACTIONS,
    _reserve_for,
    offer_next_category,
)
from app.models.schemas import PlanStatus, Proposal, ProposalLineItem, TaskSpec, VendorCategory


def test_full_walk_through_all_five_categories_locks_them_all_in():
    state = store.create_plan(
        "Wedding for 300 guests in Patiala, budget 12 lakhs, outdoor venue, vegetarian catering, live music."
    )
    assert state["status"] == PlanStatus.CHOOSING_VENDOR
    assert state["choosing_category"] == "venue"

    seen_categories = []
    steps = 0
    while state["status"] == PlanStatus.CHOOSING_VENDOR and steps < 10:
        steps += 1
        seen_categories.append(state["choosing_category"])
        options = state["category_options"]
        assert 1 <= len(options) <= 3
        for opt in options:
            assert opt.description  # templated, never empty
        vendor_id = options[0].vendor.id
        resumed = store.prepare_choose_vendor(state["request_id"], state["choosing_category"], vendor_id)
        for state in store.stream_chosen_graph(state["request_id"], resumed):
            pass

    assert state["status"] == PlanStatus.AWAITING_APPROVAL
    # venue and catering (ESSENTIAL) must always be offered; order matches CATEGORIES
    assert seen_categories[0] == "venue"
    assert "catering" in seen_categories
    assert state["proposal"].within_budget is True


def test_running_total_updates_as_categories_lock_in():
    # Proposal.total_cost must reflect what's actually locked so far at every pause,
    # not just once at the very end when Financial finally runs (it defaults to 0.0
    # and nothing else used to update it mid-selection — the frontend's "spent so
    # far" display depends on this being live).
    state = store.create_plan("Wedding for 50 guests in Patiala, budget 50 lakhs.")
    reserved = state["proposal"].total_cost
    assert reserved == 500_840

    vendor_id = state["category_options"][0].vendor.id
    picked_cost = next(o.vendor for o in state["category_options"] if o.vendor.id == vendor_id).cost_for(50)
    resumed = store.prepare_choose_vendor(state["request_id"], "venue", vendor_id)
    assert resumed["proposal"].total_cost == reserved + picked_cost

    for state in store.stream_chosen_graph(state["request_id"], resumed):
        pass
    assert state["proposal"].total_cost == reserved + picked_cost


def test_cannot_choose_a_vendor_not_among_the_offered_options():
    state = store.create_plan("Wedding for 50 guests in Patiala, budget 50 lakhs.")
    assert state["status"] == PlanStatus.CHOOSING_VENDOR

    try:
        store.prepare_choose_vendor(state["request_id"], "venue", "not-a-real-vendor-id")
        assert False, "expected InvalidPlanStateError"
    except store.InvalidPlanStateError:
        pass


def test_cannot_skip_an_essential_category():
    state = store.create_plan("Wedding for 50 guests in Patiala, budget 50 lakhs.")
    assert state["status"] == PlanStatus.CHOOSING_VENDOR
    assert state["choosing_category"] == "venue"

    try:
        store.prepare_skip_category(state["request_id"], "venue")
        assert False, "expected InvalidPlanStateError"
    except store.InvalidPlanStateError:
        pass


def test_skipping_an_optional_category_leaves_it_out_of_the_final_plan():
    state = store.create_plan("Wedding for 50 guests in Patiala, budget 50 lakhs.")
    # Walk venue + catering (essential) normally, then skip decor.
    for expected in ("venue", "catering"):
        assert state["choosing_category"] == expected
        vendor_id = state["category_options"][0].vendor.id
        resumed = store.prepare_choose_vendor(state["request_id"], expected, vendor_id)
        for state in store.stream_chosen_graph(state["request_id"], resumed):
            pass

    assert state["choosing_category"] == "decor"
    resumed = store.prepare_skip_category(state["request_id"], "decor")
    for state in store.stream_chosen_graph(state["request_id"], resumed):
        pass

    assert "decor" in state.get("skipped_categories", [])
    assert state["choosing_category"] == "photography"


# --- Edge cases: hard to reach organically (the reserve math makes them rare by
# design — see the "termination guarantee" discussion), so tested directly against
# offer_next_category with hand-built state instead of walking the full graph. ---


def _base_state(**overrides):
    task_spec = TaskSpec(raw_request="test", occasion="wedding", guest_count=100, budget=500_000, city="Patiala")
    state = {
        "request_id": "edge-case",
        "task_spec": task_spec,
        "proposal": Proposal(budget=task_spec.budget),
        "tried_vendor_ids": {},
        "skipped_categories": [],
        "interaction_count": 0,
        "history": [],
    }
    state.update(overrides)
    return state


def test_essential_category_with_nothing_affordable_reopens_the_priciest_locked_pick():
    task_spec = TaskSpec(raw_request="test", occasion="wedding", guest_count=100, budget=250_000, city="Patiala")
    # Lock in an expensive venue, leaving too little for catering. Simulate this by
    # pre-locking venue in the proposal, then asking offer_next_category for the
    # next (catering) with a tried_vendor_ids that excludes every catering option
    # cheap enough to fit — forcing the "nothing affordable" branch for an
    # essential category.
    reserve_after_catering = _reserve_for(CATEGORIES[2:], task_spec)  # decor+photography+entertainment
    expensive_venue = ProposalLineItem(
        category=VendorCategory.VENUE, vendor_id="v-pat-02", vendor_name="Royal Baradari Banquet",
        unit_cost=350_000, pricing_unit="flat", quantity=1, subtotal=350_000,
    )
    state = _base_state(
        task_spec=task_spec,
        proposal=Proposal(budget=task_spec.budget, line_items=[expensive_venue]),
    )
    assert 350_000 + reserve_after_catering > task_spec.budget  # sanity: this really is infeasible as-is

    result = offer_next_category(state)

    assert result["status"] == PlanStatus.NEGOTIATING  # not paused — resolved server-side
    # venue was the only locked (and priciest) category, so it's the one reopened
    assert result["proposal"].line_items == []
    assert "v-pat-02" in result["tried_vendor_ids"]["venue"]
    assert result["interaction_count"] == 1


def test_optional_category_with_nothing_affordable_auto_skips():
    task_spec = TaskSpec(raw_request="test", occasion="wedding", guest_count=500, budget=400_000, city="Patiala")
    # Lock venue + catering + decor + photography such that nothing is left for
    # entertainment at all (even the generic fallback).
    line_items = [
        ProposalLineItem(category=VendorCategory.VENUE, vendor_id="v-pat-03", vendor_name="Green Acres",
                          unit_cost=60_000, pricing_unit="flat", quantity=1, subtotal=60_000),
        ProposalLineItem(category=VendorCategory.CATERING, vendor_id="c-gen-01", vendor_name="Any-City Standard",
                          unit_cost=550, pricing_unit="per_guest", quantity=500, subtotal=275_000),
        ProposalLineItem(category=VendorCategory.DECOR, vendor_id="d-gen-01", vendor_name="Any-City Basic",
                          unit_cost=70, pricing_unit="per_guest", quantity=500, subtotal=35_000),
        ProposalLineItem(category=VendorCategory.PHOTOGRAPHY, vendor_id="p-gen-01", vendor_name="Any-City Budget",
                          unit_cost=18_000, pricing_unit="flat", quantity=1, subtotal=18_000),
    ]
    spent = sum(li.subtotal for li in line_items)
    assert task_spec.budget - spent < 25_000  # sanity: less than even the cheapest entertainment option

    state = _base_state(task_spec=task_spec, proposal=Proposal(budget=task_spec.budget, line_items=line_items))
    result = offer_next_category(state)

    assert result["status"] == PlanStatus.NEGOTIATING
    assert "entertainment" in result["skipped_categories"]
    assert result["interaction_count"] == 1


def test_interaction_cap_ends_with_an_honest_failure_reason():
    task_spec = TaskSpec(raw_request="test", occasion="wedding", guest_count=100, budget=500_000, city="Patiala")
    state = _base_state(task_spec=task_spec, interaction_count=MAX_INTERACTIONS)

    result = offer_next_category(state)

    assert result["status"] == PlanStatus.NEGOTIATION_FAILED
    assert result["failure_reason"]
