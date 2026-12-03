import struct
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader

from app import store
from app.cards.render import BLEED, MAIN_SIZE, SLUG, format_date
from app.cards.templates import TEMPLATES
from app.main import app
from app.models.schemas import CardDetails, CardFunctionDetail, CardLanguage, EventFunction, Household, InviteMode

WEDDING = "Wedding for 120 guests in Delhi on 2027-02-14, budget 60 lakh. Hindu Marriage Act."


def _png_size(data: bytes) -> tuple[int, int]:
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    return struct.unpack(">II", data[16:24])


def _details(**overrides) -> CardDetails:
    base = dict(template_id="royal", bride_name="Simran", groom_name="Arjun", bride_name_hi="सिमरन", groom_name_hi="अर्जुन",
                bride_parents="Shri Harjeet Singh & Smt. Manpreet Kaur", venue_name="Aravalli Farmhouse",
                functions={"main": CardFunctionDetail(time="7:00 PM"), "sangeet": CardFunctionDetail(name_hi="संगीत")})
    base.update(overrides)
    return CardDetails(**base)


def _plan_with_functions():
    state = store.create_plan(WEDDING)
    rid = state["request_id"]
    store.set_functions(rid, [EventFunction(id="sangeet", name="Sangeet", date="2027-02-13"),
                              EventFunction(id="main", name="Wedding", date="2027-02-14")])
    store.set_guests(rid, [
        Household(id="h1", name="Sharma family", salutation="Shri Ramesh Sharma & Family", members=4, functions=["main"]),
        Household(id="h2", name="Office", members=5, invite_mode=InviteMode.DIGITAL),
    ])
    return rid


def test_at_least_seven_distinct_templates():
    ids = [t.id for t in TEMPLATES]
    assert len(ids) >= 7 and len(set(ids)) == len(ids)
    assert {t.style for t in TEMPLATES} >= {"Traditional", "Modern"}


def test_template_listing_and_thumbnails():
    client = TestClient(app)
    listed = client.get("/api/cards/templates").json()
    assert len(listed) == len(TEMPLATES)
    thumb = client.get(f"/api/cards/templates/{listed[0]['id']}/thumbnail.png")
    assert thumb.status_code == 200 and _png_size(thumb.content) == (480, 600)
    assert client.get("/api/cards/templates/nope/thumbnail.png").status_code == 404


def test_hindi_date_formatting():
    assert format_date("2027-02-14", "en") == "Sunday, 14 February 2027"
    assert format_date("2027-02-14", "hi") == "रविवार, 14 फ़रवरी 2027"
    assert format_date(None, "en") == "Date to be announced"


def test_card_validation():
    rid = _plan_with_functions()
    with pytest.raises(store.InvalidPlanStateError, match="Unknown template"):
        store.save_card(rid, _details(template_id="nope"))
    with pytest.raises(store.InvalidPlanStateError, match="Unknown function"):
        store.save_card(rid, _details(functions={"haldi": CardFunctionDetail()}))
    party = store.create_plan("Birthday party for 30 guests in Delhi, budget 3 lakh")
    with pytest.raises(store.InvalidPlanStateError, match="not offered for this event"):
        store.save_card(party["request_id"], _details())


@pytest.mark.parametrize("language", list(CardLanguage))
def test_preview_renders_in_each_language(language):
    rid = _plan_with_functions()
    store.save_card(rid, _details(language=language))
    assert _png_size(store.card_preview(rid, "main", None)) == (1080, 1350)
    assert _png_size(store.card_preview(rid, "insert", "sangeet")) == (1080, 765)


def test_card_must_be_chosen_before_preview_or_approval():
    rid = store.create_plan(WEDDING)["request_id"]
    with pytest.raises(store.InvalidPlanStateError, match="pick a template"):
        store.approve_card(rid)


def test_approval_renders_print_whatsapp_and_per_guest_files():
    rid = _plan_with_functions()
    store.save_card(rid, _details(template_id="marigold"))
    state = store.approve_card(rid)
    files = set(state["card"].files)

    assert state["card"].approved is True
    assert {"card/print/invitation_print.pdf", "card/print/function_inserts_print.pdf", "card/whatsapp/invitation.png",
            "card/whatsapp/insert_sangeet.png", "card/whatsapp/insert_main.png",
            "card/guests/sharma_family_invitation.pdf", "card/guests/sharma_family_inserts.pdf",
            "card/guests/office_whatsapp.png", "card/guests/office_insert_main.png",
            "card/guests/office_insert_sangeet.png"} <= files

    from app.documents.pack import output_dir

    root = output_dir(rid)
    reader = PdfReader(BytesIO((root / "card/print/invitation_print.pdf").read_bytes()))
    box = reader.pages[0].mediabox
    assert float(box.width) / 72 * 25.4 == pytest.approx(MAIN_SIZE[0] + 2 * (BLEED + SLUG), abs=0.3)
    assert float(box.height) / 72 * 25.4 == pytest.approx(MAIN_SIZE[1] + 2 * (BLEED + SLUG), abs=0.3)
    inserts = PdfReader(BytesIO((root / "card/guests/sharma_family_inserts.pdf").read_bytes()))
    assert len(inserts.pages) == 1
    personal = PdfReader(BytesIO((root / "card/guests/sharma_family_invitation.pdf").read_bytes())).pages[0].extract_text()
    assert "Shri Ramesh Sharma & Family" in personal
    fonts = str(reader.pages[0]["/Resources"]["/Font"])
    assert fonts
    assert _png_size((root / "card/whatsapp/invitation.png").read_bytes()) == (1080, 1350)


def test_card_files_survive_document_regeneration():
    rid = _plan_with_functions()
    store.save_card(rid, _details())
    store.approve_card(rid)
    from tests.helpers import walk_to_approval

    walk_to_approval(store.get_plan(rid))
    state = store.approve_plan(rid)
    client = TestClient(app)
    docs = client.get(f"/api/requests/{rid}").json()["documents"]
    assert "card/print/invitation_print.pdf" in docs and "03_roadmap.md" in docs
    assert state["card"].approved


def test_rendering_works_under_a_selector_event_loop_policy_like_uvicorn_reload():
    import asyncio
    import sys

    if sys.platform != "win32":
        pytest.skip("Windows-specific event loop policy")
    original = asyncio.get_event_loop_policy()
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    try:
        rid = _plan_with_functions()
        store.save_card(rid, _details())
        assert _png_size(store.card_preview(rid, "main", None)) == (1080, 1350)
    finally:
        asyncio.set_event_loop_policy(original)
