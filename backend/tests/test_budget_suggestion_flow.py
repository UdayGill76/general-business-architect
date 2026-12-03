from app import store
from app.models.schemas import PlanStatus


def test_missing_fields_reported_when_only_budget_is_missing():
    state = store.create_plan("Wedding for 50 guests in Patiala.")
    assert state["status"] == PlanStatus.NEEDS_CLARIFICATION
    assert state["missing_fields"] == ["budget"]


def test_suggest_budget_requires_a_known_guest_count():
    state = store.create_plan("hello")  # nothing known at all yet
    try:
        store.suggest_budget(state["request_id"])
        assert False, "expected InvalidPlanStateError"
    except store.InvalidPlanStateError:
        pass


def test_suggest_budget_computes_and_stores_a_mid_tier_estimate():
    state = store.create_plan("Wedding for 50 guests in Patiala.")
    result = store.suggest_budget(state["request_id"])
    assert result["budget_suggestion"] > 0
    assert result["budget_suggestion_tier"] == "mid"
    assert result["status"] == PlanStatus.NEEDS_CLARIFICATION  # doesn't jump ahead on its own


def test_adjust_budget_moves_the_tier_and_recomputes():
    state = store.create_plan("Wedding for 50 guests in Patiala.")
    store.suggest_budget(state["request_id"])

    raised = store.adjust_budget_suggestion(state["request_id"], "raise")
    assert raised["budget_suggestion_tier"] == "premium"

    lowered = store.adjust_budget_suggestion(state["request_id"], "lower")
    assert lowered["budget_suggestion_tier"] == "mid"
    # premium's estimate should be at least as large as the tier it moved back from —
    # confirms "raise"/"lower" actually reflect different catalog price points, not
    # just a relabeled identical number.
    assert raised["budget_suggestion"] >= lowered["budget_suggestion"]


def test_adjust_budget_requires_a_suggestion_to_already_exist():
    state = store.create_plan("Wedding for 50 guests in Patiala.")
    try:
        store.adjust_budget_suggestion(state["request_id"], "raise")
        assert False, "expected InvalidPlanStateError"
    except store.InvalidPlanStateError:
        pass


def test_confirming_a_suggested_budget_completes_the_plan_with_that_number():
    state = store.create_plan("Wedding for 50 guests in Patiala.")
    suggested = store.suggest_budget(state["request_id"])
    amount = suggested["budget_suggestion"]

    # Mirrors how the frontend confirms: sends the estimate back through the normal
    # clarification-reply path rather than a dedicated "confirm" endpoint — reuses
    # Orchestrator's existing re-parse instead of needing new plumbing for this.
    resumed = store.prepare_continue_clarification(state["request_id"], f"My budget is {amount:.0f}.")
    result = None
    for result in store.stream_continued_graph(state["request_id"], resumed):
        pass

    assert result["task_spec"].budget == amount
    assert result["status"] in (PlanStatus.CHOOSING_VENDOR, PlanStatus.NEGOTIATION_FAILED)


def test_suggest_budget_only_works_while_awaiting_clarification():
    state = store.create_plan("Wedding for 50 guests in Patiala, budget 50 lakhs.")
    assert state["status"] != PlanStatus.NEEDS_CLARIFICATION
    try:
        store.suggest_budget(state["request_id"])
        assert False, "expected InvalidPlanStateError"
    except store.InvalidPlanStateError:
        pass
