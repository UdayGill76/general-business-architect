import pytest
from fastapi.testclient import TestClient

from app import store
from app.main import app
from app.models.schemas import (
    EventFunction,
    FundingParty,
    GuestSide,
    GuestTier,
    Household,
    InviteMode,
    LineItemKind,
    MusicKind,
    PlanStatus,
    ShagunEntry,
    VenueType,
)
from app.planning.gifting import default_gift_plan, family_totals, gift_quantities, gifting_line_items
from app.planning.guests import GuestCsvError, attendees, parse_guest_csv, template_csv
from tests.helpers import walk_to_approval

WEDDING = "Wedding for 200 guests in Delhi on 2027-02-14, budget 60 lakh. Hindu Marriage Act."


def _household(hid, side=GuestSide.BRIDE, tier=GuestTier.T2, members=4, mode=InviteMode.IN_PERSON, functions=None):
    return Household(id=hid, name=hid, side=side, tier=tier, members=members, invite_mode=mode, functions=functions or [])


def test_template_csv_round_trips():
    households = parse_guest_csv(template_csv())

    assert [h.tier for h in households] == [GuestTier.T1, GuestTier.T2, GuestTier.T4]
    sharma = households[1]
    assert sharma.functions == ["sangeet", "main"]
    assert sharma.dietary.jain == 1 and sharma.vip and sharma.elder and sharma.out_of_town
    assert sharma.salutation_hi.startswith("श्री")
    assert households[2].invite_mode == InviteMode.DIGITAL


@pytest.mark.parametrize("text, message", [
    ("nope\nx", "header row"),
    ("name,members\nA,two", "whole number"),
    ("name,tier\nA,T9", "tier"),
    ("name\n", "No guest rows"),
])
def test_csv_errors_are_specific(text, message):
    with pytest.raises(GuestCsvError, match=message):
        parse_guest_csv(text)


def test_quantities_follow_tier_invite_mode_and_functions():
    spec = store.create_plan(WEDDING)["task_spec"]
    plan = default_gift_plan(spec)
    households = [
        _household("a", tier=GuestTier.T1, members=2),
        _household("b", tier=GuestTier.T2, members=5),
        _household("c", side=GuestSide.GROOM, tier=GuestTier.T3, members=3),
        _household("d", side=GuestSide.GROOM, tier=GuestTier.T4, members=6, mode=InviteMode.DIGITAL),
        _household("e", tier=GuestTier.T3, members=2, functions=["sangeet"]),
    ]
    q = gift_quantities(households, plan)
    bride, groom = FundingParty.BRIDE_FAMILY, FundingParty.GROOM_FAMILY

    assert q[("printed_card", bride)] == 3 and q[("printed_card", groom)] == 1
    assert q[("premium_mithai", bride)] == 1
    assert q[("mithai_box", bride)] == 2 and q[("mithai_box", groom)] == 1
    assert q[("gift", bride)] == 2
    assert q[("return_gift", bride)] == 7 and q[("return_gift", groom)] == 9
    assert attendees(households, "main") == 16


def test_shagun_and_family_totals():
    spec = store.create_plan(WEDDING)["task_spec"]
    plan = default_gift_plan(spec).model_copy(update={"shagun": [
        ShagunEntry(recipient="Groom's sister", amount=21_000, funded_by=FundingParty.BRIDE_FAMILY),
        ShagunEntry(recipient="Bride's nani", amount=11_000, funded_by=FundingParty.GROOM_FAMILY),
    ]})
    lines = gifting_line_items([_household("a")], plan)

    assert all(li.kind == LineItemKind.GIFTING and not li.negotiable for li in lines)
    assert any(li.label == "Shagun, bride's family" and li.subtotal == 21_000 for li in lines)
    totals = family_totals(lines, spec)
    assert totals["groom_family"] == 11_000
    assert totals["bride_family"] == sum(li.subtotal for li in lines) - 11_000


def test_setting_guests_adds_gifting_lines_and_keeps_picker_going():
    state = store.create_plan(WEDDING)
    state = store.set_guests(state["request_id"], [_household("a", tier=GuestTier.T1), _household("b", side=GuestSide.GROOM)])

    assert state["status"] == PlanStatus.CHOOSING_VENDOR
    gifting = [li for li in state["proposal"].line_items if li.kind == LineItemKind.GIFTING]
    assert gifting and state["gift_plan"] is not None
    assert {li.funded_by for li in gifting} == {FundingParty.BRIDE_FAMILY, FundingParty.GROOM_FAMILY}


def test_unknown_function_in_guest_list_is_rejected():
    state = store.create_plan(WEDDING)
    with pytest.raises(store.InvalidPlanStateError, match="Unknown function"):
        store.set_guests(state["request_id"], [_household("a", functions=["haldi"])])


def test_growing_gift_costs_after_approval_reopens_a_vendor_not_the_gifts():
    state = walk_to_approval(store.create_plan("Wedding for 200 guests in Delhi, budget 30 lakh. Hindu Marriage Act."))
    assert state["status"] == PlanStatus.AWAITING_APPROVAL
    state = store.set_guests(state["request_id"], [_household("a")])
    plan = state["gift_plan"].model_copy(update={"shagun": [
        ShagunEntry(recipient="Family", amount=1_500_000, funded_by=FundingParty.SHARED)]})
    state = store.set_gift_plan(state["request_id"], plan)

    shagun = [li for li in state["proposal"].line_items if li.source_ref == "gift.shagun"]
    assert shagun and shagun[0].subtotal == 1_500_000
    assert any("reopening" in h.message for h in state["history"] if h.actor == "compliance")
    assert state["status"] in (PlanStatus.CHOOSING_VENDOR, PlanStatus.NEGOTIATION_FAILED)


def test_functions_api_gives_each_function_its_own_permits():
    state = store.create_plan(WEDDING)
    functions = [
        EventFunction(id="sangeet", name="Sangeet", date="2027-02-13", venue_type=VenueType.FARMHOUSE,
                      serves_alcohol=True, music=[MusicKind.DJ], funded_by=FundingParty.BRIDE_FAMILY),
        EventFunction(id="main", name="Wedding ceremony", date="2027-02-14", venue_type=VenueType.BANQUET_HALL,
                      serves_alcohol=False, funded_by=FundingParty.SHARED),
        EventFunction(id="reception", name="Reception", date="2027-02-15", venue_type=VenueType.HOTEL,
                      serves_alcohol=True, funded_by=FundingParty.GROOM_FAMILY),
    ]
    state = store.set_functions(state["request_id"], functions)

    p10 = [i for i in state["compliance_report"].items if i.entry_id == "dl.liquor.p10"]
    assert sorted(i.function_name for i in p10) == ["Reception", "Sangeet"]
    assert state["task_spec"].date == "2027-02-15"
    labels = [li.label for li in state["proposal"].line_items if li.kind == LineItemKind.COMPLIANCE]
    assert "P-10 liquor permit (Sangeet)" in labels and "P-10 liquor permit (Reception)" in labels


def test_guest_endpoints():
    client = TestClient(app)
    created = client.post("/api/requests", json={"request_text": WEDDING}).json()
    template = client.get("/api/guests/template.csv")
    assert template.status_code == 200 and template.text.startswith("name,")

    bad = client.post(f"/api/requests/{created['request_id']}/guests/csv", json={"csv": template.text})
    assert bad.status_code == 409

    csv_text = template.text.replace("sangeet;main", "main").replace(",reception,", ",main,")
    ok = client.post(f"/api/requests/{created['request_id']}/guests/csv", json={"csv": csv_text})
    assert ok.status_code == 200
    body = ok.json()
    assert len(body["guests"]) == 3
    assert body["gift_plan"]["return_gift_item"] == "return_gift"
    assert sum(body["family_totals"].values()) == pytest.approx(body["proposal"]["total_cost"])
