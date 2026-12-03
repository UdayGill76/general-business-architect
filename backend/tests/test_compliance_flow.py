from app import store
from app.llm.heuristics import parse_event_facts, parse_marriage_act
from app.models.schemas import LineItemKind, MarriageAct, MusicKind, PlanStatus
from tests.helpers import walk_to_approval

FARMHOUSE_WEDDING = (
    "Wedding for 300 guests at a farmhouse in Delhi on 2027-02-14, budget 40 lakh. DJ night and live band, "
    "alcohol will be served, baraat on the public road, big pandal with a generator. Special Marriage Act."
)
HOTEL_WEDDING = (
    "Wedding for 300 guests at a hotel in Delhi on 2027-02-14, budget 40 lakh. DJ night and live band, "
    "alcohol will be served. Special Marriage Act."
)


def _choose(state, vendor_id):
    resumed = store.prepare_choose_vendor(state["request_id"], state["choosing_category"], vendor_id)
    for state in store.stream_chosen_graph(state["request_id"], resumed):
        pass
    return state


def _reserved(state):
    return {li.source_ref or li.kind.value: li.subtotal for li in state["proposal"].line_items if not li.negotiable}


def test_fact_extraction_from_request_text():
    facts = parse_event_facts(FARMHOUSE_WEDDING)

    assert facts["serves_alcohol"] is True
    assert facts["public_road_procession"] is True
    assert facts["temporary_structure"] is True
    assert facts["generator"] is True
    assert set(facts["music"]) == {MusicKind.DJ, MusicKind.LIVE_BAND}
    assert parse_marriage_act(FARMHOUSE_WEDDING) == MarriageAct.SPECIAL


def test_negations_are_respected():
    facts = parse_event_facts("Dry wedding, no DJ, no drone, no pandal, baraat stays inside the venue")

    assert facts["serves_alcohol"] is False
    assert facts["drone"] is False
    assert facts["temporary_structure"] is False
    assert facts["public_road_procession"] is False
    assert "music" not in facts


def test_scenario_farmhouse_wedding_reserves_mandatory_costs_before_picking():
    state = store.create_plan(FARMHOUSE_WEDDING)

    assert state["status"] == PlanStatus.CHOOSING_VENDOR
    reserved = _reserved(state)
    assert reserved == {"dl.marriage.sma": 150, "dl.liquor.p10": 15_000, "dl.sound.loudspeaker": 500, "buffer": 400_000}
    assert state["proposal"].total_cost == 415_650

    ids = {i.entry_id for i in state["compliance_report"].items}
    assert {"dl.marriage.sma", "dl.liquor.p10", "dl.fire.pandal", "dl.sound.loudspeaker",
            "dl.traffic.procession", "in.music.wedding", "in.fssai.caterer"} <= ids


def test_scenario_hotel_wedding_drops_p10_once_hotel_is_chosen():
    state = store.create_plan(HOTEL_WEDDING)
    option_ids = [o.vendor.id for o in state["category_options"]]
    assert "v-del-03" in option_ids
    assert _reserved(state)["dl.liquor.p10"] == 7_500

    state = _choose(state, "v-del-03")
    assert "dl.liquor.p10" not in _reserved(state)
    p10 = next(i for i in state["compliance_report"].items if i.entry_id == "dl.liquor.p10")
    assert p10.status == "exempt"


def test_scenario_farmhouse_versus_hotel_budget_difference():
    farm = _choose(store.create_plan(FARMHOUSE_WEDDING.replace("big pandal with a generator. ", "")), "v-del-02")
    hotel = _choose(store.create_plan(HOTEL_WEDDING), "v-del-03")

    farm_fees = sum(v for k, v in _reserved(farm).items() if k != "buffer")
    hotel_fees = sum(v for k, v in _reserved(hotel).items() if k != "buffer")
    assert farm_fees - hotel_fees == 15_000


def test_scenario_tight_budget_fails_before_picker_with_minimum_and_choices():
    state = store.create_plan("Wedding for 300 guests at a farmhouse in Delhi, budget 3 lakh, alcohol will be served")

    assert state["status"] == PlanStatus.NEGOTIATION_FAILED
    reason = state["failure_reason"]
    assert "Minimum budget that works" in reason
    assert "P-10 liquor permit" in reason
    assert "not serving alcohol" in reason
    assert "never cut" in reason


def test_negotiation_never_trims_mandatory_items():
    state = walk_to_approval(store.create_plan(FARMHOUSE_WEDDING))

    assert state["status"] == PlanStatus.AWAITING_APPROVAL
    assert state["proposal"].within_budget is True
    reserved = _reserved(state)
    assert reserved["dl.liquor.p10"] == 15_000 and reserved["buffer"] == 400_000


def test_change_category_keeps_reserved_lines_and_recomputes():
    state = walk_to_approval(store.create_plan(FARMHOUSE_WEDDING))
    resumed = store.prepare_change_category(state["request_id"], "venue")
    for state in store.stream_chosen_graph(state["request_id"], resumed):
        pass

    kinds = {li.kind for li in state["proposal"].line_items}
    assert LineItemKind.BUFFER in kinds and LineItemKind.COMPLIANCE in kinds
    assert sum(1 for li in state["proposal"].line_items if li.kind == LineItemKind.BUFFER) == 1


def test_final_document_includes_compliance_section():
    state = walk_to_approval(store.create_plan(FARMHOUSE_WEDDING))
    final = store.approve_plan(state["request_id"])["final_document"]

    assert "## Permits and licences" in final
    assert "This is not legal advice" in final
    assert "Contingency buffer (10%)" in final
    assert "P-10 liquor permit" in final


def test_scenario_corporate_launch_end_to_end():
    text = ("Product launch for 250 guests at a banquet hall in Delhi on 2027-03-10, budget 50 lakh. "
            "DJ, cocktails served, sponsored and ticketed, drone shots of the stage.")
    state = walk_to_approval(store.create_plan(text))
    assert state["status"] == PlanStatus.AWAITING_APPROVAL
    ids = {i.entry_id for i in state["compliance_report"].items}
    assert {"dl.liquor.p10a", "dl.public_amusement", "in.music.ppl_ticketed", "in.music.iprs_event",
            "dl.sound.loudspeaker", "in.drone.airspace", "in.fssai.caterer"} <= ids
    assert "dl.liquor.p10" not in ids and "dl.marriage.hma" not in ids
    assert _reserved(state)["dl.liquor.p10a"] == 100_000

    final = store.approve_plan(state["request_id"])
    from app.documents.pack import output_dir

    root = output_dir(state["request_id"])
    assert (root / "05_permits" / "README.md").exists()
    assert any(p.name.startswith("portal_p_10a") for p in (root / "05_permits").iterdir())
    for item in final["compliance_report"].items:
        assert item.sources or item.registry_status == "unverified"
        assert item.verification
