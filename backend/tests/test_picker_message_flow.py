from app import store
from app.agents.logistics import _select_options
from app.models.schemas import PlanStatus, TaskSpec, Vendor


def _vendor(vendor_id, cost):
    return Vendor(
        id=vendor_id, name=vendor_id, category="venue", city="Patiala",
        rating=4.0, tags=[], unit_cost=cost, pricing_unit="flat",
    )


def test_select_options_cheaper_bias_picks_the_low_end():
    affordable = [_vendor("v1", 50_000), _vendor("v2", 80_000), _vendor("v3", 120_000), _vendor("v4", 200_000)]
    spec = TaskSpec(raw_request="", budget=1_000_000)
    options = _select_options(affordable, spec, limit=3, price_bias="cheaper")
    assert [v.id for v in options] == ["v1", "v2", "v3"]


def test_select_options_pricier_bias_picks_the_high_end():
    affordable = [_vendor("v1", 50_000), _vendor("v2", 80_000), _vendor("v3", 120_000), _vendor("v4", 200_000)]
    spec = TaskSpec(raw_request="", budget=1_000_000)
    options = _select_options(affordable, spec, limit=3, price_bias="pricier")
    assert [v.id for v in options] == ["v2", "v3", "v4"]


def test_picker_message_change_rerolls_the_same_category_excluding_what_was_shown():
    state = store.create_plan("Wedding for 50 guests in Patiala, budget 50 lakhs.")
    assert state["status"] == PlanStatus.CHOOSING_VENDOR
    assert state["choosing_category"] == "venue"
    shown_ids = {opt.vendor.id for opt in state["category_options"]}

    resumed, reply = store.prepare_picker_message(state["request_id"], "show me cheaper options")
    assert reply is None
    assert resumed["status"] == PlanStatus.NEGOTIATING  # about to stream back into offer_category

    result = None
    for result in store.stream_chosen_graph(state["request_id"], resumed):
        pass

    assert result["status"] == PlanStatus.CHOOSING_VENDOR
    assert result["choosing_category"] == "venue"  # still the same category, not advanced
    new_ids = {opt.vendor.id for opt in result["category_options"]}
    assert new_ids.isdisjoint(shown_ids)  # none of the previously-shown options repeat


def test_picker_message_question_does_not_change_what_is_offered():
    state = store.create_plan("Wedding for 50 guests in Patiala, budget 50 lakhs.")
    original_ids = [opt.vendor.id for opt in state["category_options"]]

    result, reply = store.prepare_picker_message(state["request_id"], "Does it have parking?")

    assert reply is not None
    assert result["status"] == PlanStatus.CHOOSING_VENDOR
    assert result["choosing_category"] == "venue"
    assert [opt.vendor.id for opt in result["category_options"]] == original_ids


def test_picker_message_asks_instead_of_guessing_when_unclear():
    state = store.create_plan("Wedding for 50 guests in Patiala, budget 50 lakhs.")

    result, reply = store.prepare_picker_message(state["request_id"], "hmm not sure")

    assert reply is not None
    assert result["status"] == PlanStatus.CHOOSING_VENDOR  # nothing advanced


def test_picker_reroll_gives_an_honest_message_when_the_whole_pool_is_exhausted():
    # Patiala has exactly 3 venues in the mock catalog, all affordable at this
    # budget — repeated rerolls must eventually exhaust them and say so honestly.
    # This must NOT read as "couldn't find a combination that fits your budget" —
    # that was never true, the real reason is there's nothing new left to show.
    state = store.create_plan("Wedding for 50 guests in Patiala, budget 50 lakhs.")
    assert state["status"] == PlanStatus.CHOOSING_VENDOR

    result = state
    for _ in range(5):
        resumed, reply = store.prepare_picker_message(result["request_id"], "show me cheaper options")
        assert reply is None
        for result in store.stream_chosen_graph(result["request_id"], resumed):
            pass
        if result["status"] != PlanStatus.CHOOSING_VENDOR:
            break

    assert result["status"] == PlanStatus.NEGOTIATION_FAILED
    assert "seen every venue option" in result["failure_reason"]
    assert "couldn't find a combination" not in result["failure_reason"].lower()


def test_picker_reroll_counts_toward_the_interaction_cap():
    state = store.create_plan("Wedding for 50 guests in Patiala, budget 50 lakhs.")
    resumed, reply = store.prepare_picker_message(state["request_id"], "show me cheaper options")
    assert reply is None
    assert resumed["interaction_count"] == 1  # a reroll is a real interaction, same as a pick or skip


def test_cannot_send_a_picker_message_when_not_choosing_a_vendor():
    state = store.create_plan("hello")
    assert state["status"] == PlanStatus.NEEDS_CLARIFICATION
    try:
        store.prepare_picker_message(state["request_id"], "cheaper please")
        assert False, "expected InvalidPlanStateError"
    except store.InvalidPlanStateError:
        pass
