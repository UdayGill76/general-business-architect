"""Shared test helpers — not a test file itself (no test_ prefix)."""

from app import store
from app.models.schemas import PlanStatus


def walk_to_approval(state):
    """Drives a CHOOSING_VENDOR state to completion by picking the first (best-match)
    offered option for every category. For tests that just need a finished plan as
    setup, not ones exercising the interactive choice flow itself (see
    test_choice_flow.py for those)."""
    steps = 0
    while state["status"] == PlanStatus.CHOOSING_VENDOR and steps < 10:
        steps += 1
        category = state["choosing_category"]
        vendor_id = state["category_options"][0].vendor.id
        resumed = store.prepare_choose_vendor(state["request_id"], category, vendor_id)
        for state in store.stream_chosen_graph(state["request_id"], resumed):
            pass
    return state
