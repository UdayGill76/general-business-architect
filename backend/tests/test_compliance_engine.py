from datetime import date

import pytest

from app.compliance.conditions import evaluate
from app.compliance.engine import evaluate_compliance, resolve_fee
from app.compliance.models import Condition, FeeRule
from app.compliance.registry import jurisdiction_for_city, load_registry
from app.compliance.render import render_compliance_markdown
from app.data.vendor_service import get_vendor_by_id
from app.models.schemas import (
    ComplianceStatus,
    EventType,
    MarriageAct,
    MusicKind,
    TaskSpec,
    VenueType,
    main_function,
)

TODAY = date(2026, 11, 15)


def _spec(city="Delhi", event_type=EventType.WEDDING, marriage_act=None, venue_type=None,
          event_date="2027-02-14", guests=300, **facts):
    return TaskSpec(
        raw_request="",
        occasion="wedding" if event_type == EventType.WEDDING else "party",
        event_type=event_type,
        guest_count=guests,
        budget=4_000_000,
        city=city,
        date=event_date,
        venue_type=venue_type,
        marriage_act=marriage_act,
        functions=[main_function("main", event_date, venue_type, guests, **facts)],
    )


def _items(report):
    return {item.entry_id: item for item in report.items}


def test_conditions_are_tri_state():
    alcohol = Condition(fact="serves_alcohol", eq=True)
    assert evaluate(alcohol, {"serves_alcohol": True}) is True
    assert evaluate(alcohol, {"serves_alcohol": False}) is False
    assert evaluate(alcohol, {"serves_alcohol": None}) is None

    both = Condition(all=[Condition(fact="event_type", eq="wedding"), Condition(fact="marriage_act", eq="special")])
    assert evaluate(both, {"event_type": EventType.CORPORATE, "marriage_act": None}) is False
    assert evaluate(both, {"event_type": EventType.WEDDING, "marriage_act": None}) is None
    assert evaluate(Condition(), {}) is True


def test_music_condition_on_lists():
    music = Condition(fact="music", not_empty=True)
    assert evaluate(music, {"music": [MusicKind.DJ]}) is True
    assert evaluate(music, {"music": []}) is False
    assert evaluate(Condition(fact="music", contains_any=["live_band"]), {"music": [MusicKind.LIVE_BAND]}) is True


@pytest.mark.parametrize(
    "city, code",
    [("Delhi", "IN-DL"), ("New Delhi", "IN-DL"), ("Chandigarh", "IN-CH"), ("Patiala", "IN-PB"), ("Mumbai", "IN-MH"), ("Kolkata", None), (None, None)],
)
def test_jurisdiction_for_city(city, code):
    assert jurisdiction_for_city(city)[0] == code


def test_registry_integrity():
    for jurisdiction in load_registry().values():
        for entry in jurisdiction.entries:
            if entry.status in ("verified", "conflict"):
                assert entry.verified_on and entry.review_after, entry.id
                assert any(s.official for s in entry.sources), entry.id
            if entry.status == "conflict":
                assert entry.conflicts, entry.id
                for conflict in entry.conflicts:
                    assert len(conflict.values) >= 2 and conflict.contact, entry.id
            if entry.status == "unverified" and entry.fee.has_amount():
                assert entry.fee.source is not None, entry.id


def test_farmhouse_wedding_identifies_every_permit():
    spec = _spec(marriage_act=MarriageAct.SPECIAL, venue_type=VenueType.FARMHOUSE, serves_alcohol=True,
                 music=[MusicKind.DJ, MusicKind.LIVE_BAND], public_road_procession=True,
                 temporary_structure=True, generator=True, drone=False)
    items = _items(evaluate_compliance(spec, today=TODAY))

    assert items["dl.marriage.sma"].status == ComplianceStatus.REQUIRED
    assert "dl.marriage.hma" not in items
    assert items["dl.liquor.p10"].status == ComplianceStatus.REQUIRED
    assert items["dl.liquor.p10"].fee_reserved == 15_000
    assert items["dl.fire.pandal"].status == ComplianceStatus.REQUIRED
    assert items["dl.fire.pandal"].fee_reserved == 0
    assert items["dl.sound.loudspeaker"].status == ComplianceStatus.REQUIRED
    assert items["dl.traffic.procession"].status == ComplianceStatus.REQUIRED
    assert items["in.music.wedding"].status == ComplianceStatus.ADVISORY
    assert items["in.music.wedding"].fee_reserved == 0
    assert items["in.fssai.caterer"].status == ComplianceStatus.REQUIRED
    assert "in.drone.airspace" not in items


def test_sma_deadline_uses_recommended_lead_time_and_shows_conflict():
    report = evaluate_compliance(_spec(marriage_act=MarriageAct.SPECIAL), today=TODAY)
    sma = _items(report)["dl.marriage.sma"]

    assert sma.deadline == "2026-12-31"
    assert sma.fee_low == 15 and sma.fee_high == 150 and sma.fee_reserved == 150
    assert sma.conflicts and {v.value.split(",")[0] for v in sma.conflicts[0].values} == {"Rs 15", "Rs 150 for solemnisation"}


def test_hotel_with_liquor_licence_exempts_p10():
    hotel = get_vendor_by_id("v-del-03")
    spec = _spec(marriage_act=MarriageAct.HINDU, venue_type=VenueType.HOTEL, serves_alcohol=True)
    items = _items(evaluate_compliance(spec, venue=hotel, today=TODAY))

    assert items["dl.liquor.p10"].status == ComplianceStatus.EXEMPT
    assert items["dl.liquor.p10"].fee_reserved == 0
    assert "proof" in items["dl.liquor.p10"].reason


def test_p10_fee_depends_on_venue_type():
    farmhouse = get_vendor_by_id("v-del-02")
    spec = _spec(serves_alcohol=True)
    unknown = _items(evaluate_compliance(spec, today=TODAY))["dl.liquor.p10"]
    at_farmhouse = _items(evaluate_compliance(spec, venue=farmhouse, today=TODAY))["dl.liquor.p10"]
    at_home = _items(evaluate_compliance(_spec(serves_alcohol=True, venue_type=VenueType.RESIDENCE), today=TODAY))["dl.liquor.p10"]

    assert (unknown.fee_low, unknown.fee_high, unknown.fee_reserved) == (7_500, 15_000, 15_000)
    assert at_farmhouse.fee_reserved == 15_000
    assert at_home.fee_reserved == 7_500


def test_unknown_booleans_are_assumed_no_and_asked():
    report = evaluate_compliance(_spec(marriage_act=MarriageAct.HINDU), today=TODAY)
    items = _items(report)
    asked = {q.fact: q for q in report.questions}

    assert "dl.liquor.p10" not in items
    assert asked["serves_alcohol"].assumed == "no alcohol"
    assert "music" in asked and "drone" in asked


def test_unknown_marriage_act_is_undetermined_and_reserved_provisionally():
    report = evaluate_compliance(_spec(), today=TODAY)
    items = _items(report)

    assert items["dl.marriage.hma"].status == ComplianceStatus.UNDETERMINED
    assert items["dl.marriage.sma"].status == ComplianceStatus.UNDETERMINED
    assert report.reserved_total == 250
    assert any(q.fact == "marriage_act" and q.assumed is None for q in report.questions)


def test_non_wedding_event_skips_marriage_and_wedding_music_entries():
    spec = _spec(event_type=EventType.PRIVATE_PARTY, venue_type=VenueType.RESIDENCE, serves_alcohol=True, music=[MusicKind.DJ])
    items = _items(evaluate_compliance(spec, today=TODAY))

    assert not any(k.startswith("dl.marriage") for k in items)
    assert "in.music.wedding" not in items
    assert items["dl.liquor.p10"].fee_reserved == 7_500
    assert items["dl.sound.loudspeaker"].status == ComplianceStatus.REQUIRED


def test_uncovered_jurisdictions_fall_back_to_national_items():
    report = evaluate_compliance(_spec(city="Kolkata", serves_alcohol=True), today=TODAY)

    assert "no state or city registry for Kolkata" in report.coverage_note
    assert all(item.entry_id.startswith(("in.", "gen.")) for item in report.items)
    assert "gen.liquor.occasional" in _items(report)


def test_entries_past_review_date_are_flagged_stale():
    report = evaluate_compliance(_spec(serves_alcohol=True), today=date(2027, 6, 1))
    assert _items(report)["dl.liquor.p10"].stale is True


def test_attendance_band_fee_for_hotel_music():
    rule = load_registry()["IN"].entries[0].fee
    assert resolve_fee(rule, VenueType.HOTEL, 300) == (18_750, 25_000, None)
    assert resolve_fee(rule, VenueType.FARMHOUSE, 300)[0] is None
    assert resolve_fee(rule, VenueType.HOTEL, 5_000)[0] is None
    assert resolve_fee(FeeRule(), None, None) == (None, None, None)


def test_rendered_section_carries_notice_sources_and_conflicts():
    spec = _spec(marriage_act=MarriageAct.SPECIAL, serves_alcohol=True)
    text = render_compliance_markdown(evaluate_compliance(spec, today=TODAY))

    assert "This is not legal advice" in text
    assert "Official sources disagree" in text
    assert "https://excise.delhi.gov.in/hi/node/1065" in text
    assert "Verified against official source(s) on 2026-11-15" in text
    assert "Will a drone be used" in text


def test_p10a_replaces_p10_for_ticketed_events_and_is_seasonal():
    spec = _spec(event_type=EventType.CORPORATE, serves_alcohol=True, ticketed=True, event_date="2027-03-10")
    items = _items(evaluate_compliance(spec, today=TODAY))
    assert "dl.liquor.p10" not in items
    assert items["dl.liquor.p10a"].fee_reserved == 100_000
    december = _items(evaluate_compliance(_spec(event_type=EventType.CORPORATE, serves_alcohol=True, ticketed=True,
                                                event_date="2026-12-31"), today=TODAY))
    assert december["dl.liquor.p10a"].fee_reserved == 200_000
    assert items["dl.public_amusement"].registry_status == "unverified"


def test_corporate_music_uses_ppl_base_tariff_bands():
    items = _items(evaluate_compliance(_spec(event_type=EventType.CORPORATE, guests=250, music=[MusicKind.DJ]), today=TODAY))
    ppl = items["in.music.ppl_event"]
    assert (ppl.fee_low, ppl.fee_high, ppl.fee_reserved) == (109_480, 115_920, 115_920)
    assert items["in.music.iprs_event"].fee_reserved == 40_000 and items["in.music.iprs_event"].fee_basis == "secondary"
    assert "in.music.wedding" not in items


def test_private_party_music_is_advisory_only():
    items = _items(evaluate_compliance(_spec(event_type=EventType.PRIVATE_PARTY, venue_type=VenueType.RESIDENCE,
                                             music=[MusicKind.DJ]), today=TODAY))
    assert items["in.music.private_party"].status == ComplianceStatus.ADVISORY
    assert items["in.music.private_party"].fee_reserved == 0


def test_chandigarh_l42_is_unverified_but_reserved_with_cited_source():
    report = evaluate_compliance(_spec(city="Chandigarh", venue_type=VenueType.BANQUET_HALL, serves_alcohol=True), today=TODAY)
    l42 = _items(report)["ch.liquor.l42"]
    assert l42.fee_reserved == 10_000 and l42.registry_status == "unverified"
    assert "secondary" in l42.verification and "teamleaseregtech" in l42.fee_note
    assert "mostly unverified" in report.coverage_note
    farm = _items(evaluate_compliance(_spec(city="Chandigarh", venue_type=VenueType.FARMHOUSE, serves_alcohol=True), today=TODAY))
    assert farm["ch.liquor.l42"].fee_reserved == 0 and "No published rate" in farm["ch.liquor.l42"].fee_note


def test_punjab_entries_and_district_note():
    report = evaluate_compliance(_spec(city="Patiala", serves_alcohol=True, music=[MusicKind.DJ], temporary_structure=True,
                                       marriage_act=MarriageAct.HINDU), today=TODAY)
    items = _items(report)
    assert {"pb.marriage.registration", "pb.sound.dj", "pb.fire.event", "pb.liquor.l50a"} <= set(items)
    assert "district by district" in report.coverage_note

    at_home = _items(evaluate_compliance(_spec(city="Patiala", serves_alcohol=True, venue_type=VenueType.RESIDENCE), today=TODAY))
    at_banquet = _items(evaluate_compliance(_spec(city="Patiala", serves_alcohol=True, venue_type=VenueType.BANQUET_HALL), today=TODAY))
    assert at_home["pb.liquor.l50a"].fee_reserved == 2_000
    assert at_banquet["pb.liquor.l50a"].fee_reserved == 7_500


def test_estimates_and_no_cost_items_are_labelled():
    items = _items(evaluate_compliance(_spec(music=[MusicKind.DJ], public_road_procession=True), today=TODAY))
    loud = items["dl.sound.loudspeaker"]
    assert loud.fee_reserved == 500 and loud.fee_basis == "estimate" and "planning estimate" in loud.verification
    assert items["dl.traffic.procession"].fee_low == 0 and items["dl.traffic.procession"].fee_reserved == 0
    assert items["in.fssai.caterer"].no_cost and items["in.music.wedding"].no_cost


def test_ppl_ticketed_bands_and_per_person_overflow():
    small = _items(evaluate_compliance(_spec(event_type=EventType.CORPORATE, guests=250, music=[MusicKind.DJ], ticketed=True), today=TODAY))
    assert small["in.music.ppl_ticketed"].fee_reserved == 125_000
    big = _items(evaluate_compliance(_spec(event_type=EventType.CORPORATE, guests=800, music=[MusicKind.DJ], ticketed=True), today=TODAY))
    assert big["in.music.ppl_ticketed"].fee_reserved == 270_000 + 50 * 300
