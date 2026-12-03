from app import store
from app.models.schemas import PlanStatus
from tests.helpers import walk_to_approval


def test_generous_budget_is_approved_after_choosing_every_category():
    state = store.create_plan(
        "Wedding for 50 guests in Patiala, budget 50 lakhs, vegetarian catering, outdoor venue."
    )
    assert state["status"] == PlanStatus.CHOOSING_VENDOR
    assert state["choosing_category"] == "venue"
    assert len(state["category_options"]) >= 1

    state = walk_to_approval(state)

    assert state["status"] == PlanStatus.AWAITING_APPROVAL
    assert state["negotiation_round"] == 1
    assert state["proposal"].within_budget is True
    # every category got a real choice (a generous budget shouldn't need any skips)
    assert {li.category.value for li in state["proposal"].line_items if li.is_vendor} == {
        "venue", "catering", "decor", "photography", "entertainment"
    }


def test_budget_too_small_for_even_the_cheapest_venue_fails_immediately():
    state = store.create_plan("Birthday party for 100 guests in Patiala, budget 30000.")

    assert state["status"] == PlanStatus.NEGOTIATION_FAILED
    assert state["negotiation_round"] == 0  # failed before any category was even offered
    assert "venue" in state["failure_reason"]


def test_approve_flow_produces_final_document():
    state = store.create_plan("Corporate conference for 80 guests in Bangalore, budget 40 lakhs.")
    state = walk_to_approval(state)
    assert state["status"] == PlanStatus.AWAITING_APPROVAL

    finalized = store.approve_plan(state["request_id"])

    assert finalized["status"] == PlanStatus.FINALIZED
    assert finalized["final_document"] is not None
    assert "Total Cost" in finalized["final_document"]


def test_revise_message_targets_only_the_mentioned_category():
    # Revising now touches only the category(ies) the message actually identifies —
    # everything else stays exactly as it was, unlike the old full-reopen behavior
    # this replaces. See store.py's _reopen_categories_from_state.
    state = store.create_plan("Wedding for 50 guests in Patiala, budget 50 lakhs.")
    state = walk_to_approval(state)
    assert state["status"] == PlanStatus.AWAITING_APPROVAL
    original_by_category = {li.category.value: li.vendor_id for li in state["proposal"].line_items if li.is_vendor}

    resumed, reply = store.prepare_revise_message(state["request_id"], "I want a luxury rooftop venue instead")
    assert reply is None  # a "change" outcome is a real state transition, not a reply
    assert "luxury" in resumed["task_spec"].preferences
    assert "rooftop" in resumed["task_spec"].preferences

    result = None
    for result in store.stream_chosen_graph(state["request_id"], resumed):
        pass
    assert result["status"] == PlanStatus.CHOOSING_VENDOR
    assert result["choosing_category"] == "venue"

    still_locked = {li.category.value: li.vendor_id for li in result["proposal"].line_items if li.is_vendor}
    for category, vendor_id in original_by_category.items():
        if category != "venue":
            assert still_locked.get(category) == vendor_id

    result = walk_to_approval(result)
    assert result["status"] in (PlanStatus.AWAITING_APPROVAL, PlanStatus.NEGOTIATION_FAILED)


def test_revise_message_stream_matches_the_blocking_version():
    state = store.create_plan("Wedding for 50 guests in Patiala, budget 50 lakhs.")
    state = walk_to_approval(state)

    resumed_state, reply = store.prepare_revise_message(state["request_id"], "cheaper catering please")
    assert reply is None
    assert resumed_state["status"] == PlanStatus.NEGOTIATING  # about to be streamed through offer_category

    result = None
    for result in store.stream_chosen_graph(state["request_id"], resumed_state):
        pass

    assert result["status"] == PlanStatus.CHOOSING_VENDOR
    assert result["choosing_category"] == "catering"


def test_revise_message_question_leaves_the_plan_completely_unchanged():
    state = store.create_plan("Wedding for 50 guests in Patiala, budget 50 lakhs.")
    state = walk_to_approval(state)

    result, reply = store.prepare_revise_message(state["request_id"], "Does the venue have parking?")

    assert reply is not None
    assert result["status"] == PlanStatus.AWAITING_APPROVAL
    assert result["proposal"].line_items == state["proposal"].line_items


def test_revise_message_asks_instead_of_guessing_when_unclear():
    state = store.create_plan("Wedding for 50 guests in Patiala, budget 50 lakhs.")
    state = walk_to_approval(state)

    result, reply = store.prepare_revise_message(state["request_id"], "make it better")

    assert reply is not None  # a clarifying question, not a silent guess either way
    assert result["status"] == PlanStatus.AWAITING_APPROVAL
    assert result["proposal"].line_items == state["proposal"].line_items


def test_change_category_button_reopens_only_that_category():
    state = store.create_plan("Wedding for 50 guests in Patiala, budget 50 lakhs.")
    state = walk_to_approval(state)
    original_by_category = {li.category.value: li.vendor_id for li in state["proposal"].line_items if li.is_vendor}

    resumed = store.prepare_change_category(state["request_id"], "catering")

    result = None
    for result in store.stream_chosen_graph(state["request_id"], resumed):
        pass
    assert result["status"] == PlanStatus.CHOOSING_VENDOR
    assert result["choosing_category"] == "catering"
    still_locked = {li.category.value: li.vendor_id for li in result["proposal"].line_items if li.is_vendor}
    for category, vendor_id in original_by_category.items():
        if category != "catering":
            assert still_locked.get(category) == vendor_id


def test_cannot_change_category_on_a_plan_not_awaiting_approval():
    state = store.create_plan("Wedding for 50 guests in Patiala, budget 50 lakhs.")
    assert state["status"] == PlanStatus.CHOOSING_VENDOR
    try:
        store.prepare_change_category(state["request_id"], "venue")
        assert False, "expected InvalidPlanStateError"
    except store.InvalidPlanStateError:
        pass


def test_cannot_approve_a_plan_not_awaiting_approval():
    state = store.create_plan("Wedding for 50 guests in Patiala, budget 50 lakhs.")
    state = walk_to_approval(state)
    store.approve_plan(state["request_id"])  # now FINALIZED

    try:
        store.approve_plan(state["request_id"])
        assert False, "expected InvalidPlanStateError"
    except store.InvalidPlanStateError:
        pass
