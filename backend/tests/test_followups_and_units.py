"""Short Indian amount units ("5L", "2 cr"), corrections in a follow-up message, and
continuing a stopped plan without losing what the user already said."""

import json

import pytest

from app import store
from app.llm.heuristics import parse_budget, parse_guest_count
from app.llm.provider import _JSONChatLLMProvider
from app.models.schemas import PlanStatus


@pytest.mark.parametrize(
    "text, expected",
    [
        ("expecting around 100 guests approx and my budget will be with a ceiling of 5L", 500_000),
        ("budget 5 lk", 500_000),
        ("budget 2 cr", 20_000_000),
        ("budget 2.5Cr", 25_000_000),
        ("budget 50k", 50_000),
        ("budget 4.05 lakh", 405_000),
    ],
)
def test_short_units_are_read(text, expected):
    assert parse_budget(text) == expected


def test_unit_letters_inside_words_are_not_units():
    # the "l" of "ladies" and the "k" of "kids" are not lakh or thousand
    assert parse_budget("50 ladies and 20 kids, budget 3 lakh") == 300_000
    assert parse_guest_count("party for 20 kids") == 20


def test_a_bare_tiny_budget_is_asked_about_not_planned_on():
    assert parse_budget("budget 5") is None


def test_latest_message_wins():
    text = "IEEE convention, 100 guests, budget 5\ni said 5L not 5"
    assert parse_budget(text) == 500_000
    assert parse_budget("budget 5 lakh\nactually make it 8 lakh") == 800_000
    assert parse_guest_count("200 guests\nbudget 3 lakh\nnow 150 guests") == 150


class _FakeModel(_JSONChatLLMProvider):
    """A model that misreads "5L" as 5, the way the reported request went wrong."""

    def __init__(self, reply: dict):
        self._reply = reply

    def _chat(self, system_prompt, user_prompt, json_mode=True):
        return json.dumps(self._reply)


def test_model_budget_is_replaced_by_the_exact_reading():
    model = _FakeModel({"occasion": "convention", "guest_count": 100, "budget": 5, "city": "Patiala"})
    parsed = model.parse_intent("IEEE convention at Thapar, 100 guests, budget ceiling of 5L")
    assert parsed.task_spec.budget == 500_000


def test_model_budget_under_a_thousand_is_asked_about():
    model = _FakeModel({"occasion": "convention", "guest_count": 100, "budget": 5, "city": "Patiala",
                        "clarifying_question": None})
    parsed = model.parse_intent("IEEE convention at Thapar for 100 guests, around 5")
    assert parsed.task_spec is None
    assert parsed.missing_fields == ["budget"]


def test_message_after_a_stop_keeps_the_conversation():
    state = store.create_plan("Wedding for 300 guests at a farmhouse in Delhi, budget 3 lakh, alcohol will be served")
    assert state["status"] == PlanStatus.NEGOTIATION_FAILED
    request_id = state["request_id"]

    resumed = store.prepare_retry_after_failure(request_id, "make the budget 60 lakh")
    result = None
    for result in store.stream_continued_graph(request_id, resumed):
        pass

    spec = result["task_spec"]
    assert result["request_id"] == request_id
    assert spec.occasion == "wedding"
    assert spec.guest_count == 300
    assert spec.city == "Delhi"
    assert spec.budget == 6_000_000
    assert spec.functions[0].serves_alcohol is True
    assert result["status"] != PlanStatus.NEGOTIATION_FAILED


def test_event_detail_answers_survive_a_retry():
    state = store.create_plan("IEEE convention for 100 people at Thapar University Patiala, budget 4.05 lakh")
    if state["status"] == PlanStatus.NEEDS_DETAILS:
        state = store.submit_event_details(state["request_id"], {"drone": True, "ticketed": False}, None)
    spec = state["task_spec"]
    failed = {**state, "status": PlanStatus.NEGOTIATION_FAILED}
    store._PLANS[state["request_id"]] = failed

    resumed = store.prepare_retry_after_failure(state["request_id"], "budget 6 lakh")
    result = None
    for result in store.stream_continued_graph(state["request_id"], resumed):
        pass

    assert result["task_spec"].budget == 600_000
    assert result["task_spec"].guest_count == 100
    assert result["task_spec"].functions[0].drone is spec.functions[0].drone
    assert result["task_spec"].functions[0].ticketed is spec.functions[0].ticketed


def test_retry_needs_a_stopped_plan():
    state = store.create_plan("hello")
    with pytest.raises(store.InvalidPlanStateError):
        store.prepare_retry_after_failure(state["request_id"], "budget 5 lakh")
