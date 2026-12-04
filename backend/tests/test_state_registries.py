"""State registry files: researched states get their own one-day liquor licence and keep the
generic loudspeaker, procession and fire entries; dry states never ask about alcohol."""

import pytest

from app.compliance.engine import evaluate_compliance
from app.compliance.registry import jurisdiction_for_city, load_registry
from app.models.schemas import EventFunction, TaskSpec

STATES = {
    "Uttar Pradesh": "IN-UP", "Maharashtra": "IN-MH", "Rajasthan": "IN-RJ", "Haryana": "IN-HR",
    "Tamil Nadu": "IN-TN", "Madhya Pradesh": "IN-MP", "Karnataka": "IN-KA", "Kerala": "IN-KL",
    "Telangana": "IN-TG", "Andhra Pradesh": "IN-AP", "Uttarakhand": "IN-UT", "Odisha": "IN-OR",
    "Goa": "IN-GA", "Himachal Pradesh": "IN-HP", "Chhattisgarh": "IN-CT", "Jharkhand": "IN-JH",
}


def _spec(city, state, alcohol=None, venue_type=None, event_type="wedding", kind="wedding"):
    return TaskSpec(raw_request=f"{kind} in {city}", event_type=event_type, event_kind=kind, guest_count=150,
                    budget=3_000_000, city=city, state=state, venue_type=venue_type,
                    functions=[EventFunction(id="main", name="Main", serves_alcohol=alcohol, venue_type=venue_type)])


@pytest.mark.parametrize("state,code", STATES.items())
def test_each_researched_state_resolves_to_its_registry(state, code):
    assert jurisdiction_for_city(None, state)[0] == code
    assert code in load_registry()


def test_state_licence_replaces_the_generic_one_but_keeps_other_generic_permits():
    report = evaluate_compliance(_spec("Bengaluru", "Karnataka", alcohol=True))
    names = [i.name for i in report.items]
    assert "CL-5 occasional licence for a function" in names
    assert not any("(generic)" in n and "liquor" in n.lower() for n in names)
    ruled_out = [n.name for n in report.not_needed]
    assert "Loudspeaker / DJ permission (generic)" in ruled_out  # still checked in Karnataka
    assert "Liquor is prohibited in this state" not in ruled_out  # an advisory, not an avoided permit


def test_fee_follows_the_venue_type():
    home = evaluate_compliance(_spec("Lucknow", "Uttar Pradesh", alcohol=True, venue_type="residence"))
    hall = evaluate_compliance(_spec("Lucknow", "Uttar Pradesh", alcohol=True, venue_type="banquet_hall"))
    fee = lambda r: next(i.fee_low for i in r.items if i.name.startswith("FL-11"))
    assert fee(home) == 4000 and fee(hall) == 11000


def test_himachal_has_separate_wedding_and_event_permits():
    wedding = evaluate_compliance(_spec("Shimla", "Himachal Pradesh", alcohol=True))
    party = evaluate_compliance(_spec("Shimla", "Himachal Pradesh", alcohol=True, event_type="private_party", kind="birthday"))
    assert any(i.name == "Liquor permit for a wedding" for i in wedding.items)
    assert any(i.name.startswith("L-12AA") for i in party.items)


@pytest.mark.parametrize("city,state", [("Patna", "Bihar"), ("Ahmedabad", "Gujarat"), ("Aizawl", "Mizoram"), ("Kohima", "Nagaland")])
def test_dry_states_do_not_ask_about_alcohol(city, state):
    report = evaluate_compliance(_spec(city, state))
    assert "serves_alcohol" not in {q.fact for q in report.questions}


def test_wet_states_still_ask_about_alcohol():
    report = evaluate_compliance(_spec("Jaipur", "Rajasthan"))
    assert "serves_alcohol" in {q.fact for q in report.questions}


def test_saying_alcohol_in_a_dry_state_still_warns():
    report = evaluate_compliance(_spec("Patna", "Bihar", alcohol=True))
    assert any(i.name == "Liquor is prohibited in this state" for i in report.items)
