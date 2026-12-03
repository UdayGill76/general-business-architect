"""Services the client already has are not offered: an event "at Thapar University" has its
venue, "our own photographer" has photography, "no need for decor" skips decor."""

import pytest

from app import store
from app.planning.provided import NOT_NEEDED, detect


@pytest.mark.parametrize("text, expected", [
    ("IEEE convention for 100 people at Thapar University, budget 4.05 lakh.", {"venue": "Thapar University"}),
    ("Workshop for 60 students in TIET, budget 50k", {"venue": "TIET"}),
    ("Birthday party at our home for 40 guests in Chandigarh", {"venue": "your home"}),
    ("Wedding in Patiala, we have our own photographer and catering is arranged by the family",
     {"photography": "arranged by you", "catering": "arranged by you"}),
    ("Conference in Delhi, venue is already booked, no need for decor", {"venue": "your own venue", "decor": NOT_NEEDED}),
    ("Seminar at the college auditorium for 200, the college will provide the sound system",
     {"venue": "the college auditorium", "av_sound": "arranged by you"}),
])
def test_detects_what_the_client_already_has(text, expected):
    assert detect(text) == expected


@pytest.mark.parametrize("text", [
    "Wedding for 300 guests in Patiala, budget 12 lakhs, outdoor venue, vegetarian catering, live music",
    "students from Thapar want a party in Chandigarh",
    "no outside catering please, wedding in Delhi",
    "a wedding without alcohol in Delhi",
])
def test_ordinary_requests_are_not_misread(text):
    assert detect(text) == {}


def _to_first_choice(text):
    state = store.create_plan(text)
    rid = state["request_id"]
    if state["status"].value == "needs_details":
        state = store.submit_event_details(rid, {}, None)
        for state in store.stream_chosen_graph(rid, state):
            pass
    return rid, state


def test_a_campus_event_is_never_offered_a_venue():
    rid, state = _to_first_choice("IEEE convention for 100 people at Thapar University, budget 4.05 lakh.")
    assert state["task_spec"].provided == {"venue": "Thapar University"}
    assert state["choosing_category"] != "venue"
    while state["status"].value == "choosing_vendor":
        assert state["choosing_category"] != "venue"
        state = store.prepare_choose_vendor(rid, state["choosing_category"], state["category_options"][0].vendor.id)
        for state in store.stream_chosen_graph(rid, state):
            pass
    assert not any(li.is_vendor and li.category.value == "venue" for li in state["proposal"].line_items)


def test_saying_it_mid_plan_skips_that_stop():
    rid, state = _to_first_choice("Wedding for 200 guests in Delhi, budget 20 lakhs")
    new_state, reply = store.prepare_picker_message(rid, "we have our own photographer")
    assert reply is None and new_state["task_spec"].provided.get("photography") == "arranged by you"
    for new_state in store.stream_chosen_graph(rid, new_state):
        pass
    assert new_state["choosing_category"] != "photography"
