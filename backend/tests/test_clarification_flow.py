from app import store
from app.models.schemas import PlanStatus
from tests.helpers import walk_to_approval


def test_vague_request_asks_for_clarification_instead_of_planning():
    state = store.create_plan("hello")

    assert state["status"] == PlanStatus.NEEDS_CLARIFICATION
    assert state.get("task_spec") is None
    assert state.get("proposal") is None
    assert state["clarifying_question"]
    # conftest forces the mock provider for the whole test session, so this parse
    # really did run rule-based — confirms the flag isn't just always-True/False.
    assert state["used_mock_llm"] is True


def test_clarification_reply_is_combined_and_completes_the_plan():
    state = store.create_plan("hello")
    assert state["status"] == PlanStatus.NEEDS_CLARIFICATION

    resumed_state = store.prepare_continue_clarification(
        state["request_id"], "It's a wedding for 120 guests in Patiala, budget 15 lakhs."
    )
    result = None
    for result in store.stream_continued_graph(state["request_id"], resumed_state):
        pass

    # Parsing succeeded (task_spec is set) even though there's more to do before a
    # plan is ready — the new flow pauses per category rather than jumping straight
    # to awaiting_approval, so drive it the rest of the way to confirm it really
    # does complete end to end.
    assert result["status"] == PlanStatus.CHOOSING_VENDOR
    assert result["task_spec"].occasion == "wedding"
    assert result["task_spec"].guest_count == 120
    assert result["task_spec"].budget == 1_500_000
    assert result["task_spec"].city == "Patiala"

    result = walk_to_approval(result)
    assert result["status"] in (PlanStatus.AWAITING_APPROVAL, PlanStatus.NEGOTIATION_FAILED)


def test_still_incomplete_reply_asks_again_for_only_whats_missing():
    state = store.create_plan("hello")
    resumed_state = store.prepare_continue_clarification(state["request_id"], "It's a wedding.")
    result = None
    for result in store.stream_continued_graph(state["request_id"], resumed_state):
        pass

    assert result["status"] == PlanStatus.NEEDS_CLARIFICATION
    assert result.get("task_spec") is None
    assert "budget" in result["clarifying_question"].lower() or "guest" in result["clarifying_question"].lower()


def test_fully_specified_request_skips_clarification_entirely():
    state = store.create_plan("Wedding for 50 guests in Patiala, budget 50 lakhs, vegetarian catering, outdoor venue.")

    assert state["status"] != PlanStatus.NEEDS_CLARIFICATION
    assert state["task_spec"] is not None
    assert state["used_mock_llm"] is True


def test_cannot_continue_a_plan_that_is_not_awaiting_clarification():
    state = store.create_plan("Wedding for 50 guests in Patiala, budget 50 lakhs.")
    state = walk_to_approval(state)
    assert state["status"] == PlanStatus.AWAITING_APPROVAL

    try:
        store.prepare_continue_clarification(state["request_id"], "more info")
        assert False, "expected InvalidPlanStateError"
    except store.InvalidPlanStateError:
        pass
