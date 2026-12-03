import pytest

from app import store
from app.config import settings
from app.models.schemas import EventType, PlanStatus
from app.planning.templates import EventKind, categories_for, event_kind_for


@pytest.fixture(params=["mock", "listed"])
def vendor_source(request):
    settings.vendor_source = request.param
    yield request.param
    settings.vendor_source = "mock"


@pytest.mark.parametrize(
    "text,kind",
    [
        ("wedding reception for 300", EventKind.WEDDING),
        ("tech conference for 150 delegates", EventKind.CONFERENCE),
        ("my son's birthday party", EventKind.BIRTHDAY),
        ("annual college fest", EventKind.COLLEGE_FEST),
        ("satyanarayan puja at home", EventKind.RELIGIOUS),
        ("griha pravesh pooja", EventKind.RELIGIOUS),
        ("live music concert", EventKind.CONCERT),
        ("25th anniversary party", EventKind.PRIVATE_PARTY),
        ("a gathering", EventKind.OTHER),
    ],
)
def test_event_kind_detection(text, kind):
    assert event_kind_for(text) == kind


def _walk(state):
    offered = []
    for _ in range(12):
        if state["status"] != PlanStatus.CHOOSING_VENDOR:
            break
        offered.append(state["choosing_category"])
        option = state["category_options"][0].vendor
        state = store.prepare_choose_vendor(state["request_id"], state["choosing_category"], option.id)
        for state in store.stream_chosen_graph(state["request_id"], state):
            pass
    return state, offered


@pytest.mark.parametrize(
    "request_text,kind,event_type,must_offer",
    [
        ("Tech conference in Bengaluru for 150 delegates, budget 8 lakh", "conference", EventType.CORPORATE, {"av_sound", "printing"}),
        ("Birthday party in Pune for 60 guests, budget 2 lakh", "birthday", EventType.PRIVATE_PARTY, {"cake"}),
        ("College fest in Guwahati for 1500 students, budget 15 lakh", "college_fest", EventType.OTHER, {"av_sound", "security"}),
        ("Satyanarayan puja in Varanasi for 80 guests, budget 1.5 lakh", "religious", EventType.OTHER, {"pandit"}),
        ("Concert in Kochi for 800 people, budget 10 lakh", "concert", EventType.OTHER, {"av_sound", "security"}),
    ],
)
def test_each_event_kind_gets_its_own_vendors(vendor_source, request_text, kind, event_type, must_offer):
    state = store.create_plan(request_text)
    spec = state["task_spec"]
    assert (spec.event_kind, spec.event_type) == (kind, event_type)
    state, offered = _walk(state)
    assert state["status"] == PlanStatus.AWAITING_APPROVAL, state.get("failure_reason")
    allowed = {c.value for c in categories_for(kind)}
    assert must_offer <= set(offered) and set(offered) <= allowed
    if kind != "wedding":
        assert "photography" not in offered or "photography" in allowed


def test_ieee_convention_conversation_resolves_without_an_llm():
    """The conversation that kept looping in the UI: a typo'd event word, a university
    instead of a city, and the budget given last."""
    state = store.create_plan("IEEE conevtion need to host for thapar university where should i do it give me all details")
    assert state["status"] == PlanStatus.NEEDS_CLARIFICATION
    assert "occasion" not in state["missing_fields"]
    state = store.prepare_continue_clarification(state["request_id"], "IEEE convention, 100 people, budget im not sure")
    for state in store.stream_continued_graph(state["request_id"], state):
        pass
    assert state["missing_fields"] == ["budget"] and "suggest one" in state["clarifying_question"]
    state = store.prepare_continue_clarification(state["request_id"], "My budget is ₹4,05,000.")
    for state in store.stream_continued_graph(state["request_id"], state):
        pass
    spec = state["task_spec"]
    assert (spec.event_kind, spec.city, spec.state, spec.guest_count, spec.budget) == ("conference", "Patiala", "Punjab", 100, 405_000)
