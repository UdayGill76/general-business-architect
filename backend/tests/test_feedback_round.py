import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader

from app import store
from app.config import settings
from app.documents.pack import output_dir
from app.main import app
from app.models.schemas import Household, InviteMode, PlanStatus
from app.planning.guests import parse_guest_csv, sample_csv
from tests.helpers import walk_to_approval

VAGUE_WEDDING = "Wedding for 150 guests in Delhi on 2027-02-14, budget 50 lakh"


@pytest.fixture
def ask_details():
    settings.ask_event_details = True
    yield
    settings.ask_event_details = False


@pytest.fixture
def render_pdfs():
    settings.render_document_pdfs = True
    yield
    settings.render_document_pdfs = False


def _finish_stream(request_id, state):
    for state in store.stream_chosen_graph(request_id, state):
        pass
    return state


def test_questions_are_asked_before_any_vendor_is_offered(ask_details):
    state = store.create_plan(VAGUE_WEDDING)

    assert state["status"] == PlanStatus.NEEDS_DETAILS
    assert state.get("category_options") is None
    questions = {q.fact: q for q in state["compliance_report"].questions}
    assert questions["marriage_act"].kind == "choice" and "special" in questions["marriage_act"].choices
    assert questions["music"].kind == "multi"
    assert questions["serves_alcohol"].kind == "boolean"


def test_answers_apply_to_permits_and_then_planning_starts(ask_details):
    state = store.create_plan(VAGUE_WEDDING)
    answers = {q.fact: False for q in state["compliance_report"].questions if q.kind == "boolean"}
    answers.update({"marriage_act": "special", "serves_alcohol": True, "music": ["dj"]})
    resumed = store.submit_event_details(state["request_id"], answers, sample_csv())
    state = _finish_stream(state["request_id"], resumed)

    assert state["status"] == PlanStatus.CHOOSING_VENDOR
    ids = {i.entry_id for i in state["compliance_report"].items}
    assert {"dl.marriage.sma", "dl.liquor.p10", "dl.sound.loudspeaker"} <= ids
    assert "dl.marriage.hma" not in ids
    assert len(state["guests"]) == 24
    assert any(li.kind == "gifting" for li in state["proposal"].line_items)
    assert {q.fact for q in state["compliance_report"].questions} <= {"generator"}


def test_invalid_details_are_rejected(ask_details):
    state = store.create_plan(VAGUE_WEDDING)
    with pytest.raises(store.InvalidPlanStateError, match="yes or no"):
        store.submit_event_details(state["request_id"], {"serves_alcohol": "maybe"}, None)
    with pytest.raises(store.InvalidPlanStateError, match="marriage_act"):
        store.submit_event_details(state["request_id"], {"marriage_act": "civil"}, None)


def test_details_endpoint_streams_the_next_step(ask_details):
    client = TestClient(app)
    created = client.post("/api/requests", json={"request_text": VAGUE_WEDDING}).json()
    assert created["status"] == "needs_details"
    response = client.post(f"/api/requests/{created['request_id']}/details/stream",
                           json={"answers": {"marriage_act": "hindu"}})
    assert response.status_code == 200 and '"status":"choosing_vendor"' in response.text


def test_sample_and_template_csv_open_as_text():
    client = TestClient(app)
    sample = client.get("/api/guests/sample.csv")
    assert sample.status_code == 200 and sample.headers["content-type"].startswith("text/plain")
    households = parse_guest_csv(sample.text)
    assert len(households) == 24
    assert any(h.invite_mode == InviteMode.DIGITAL for h in households) and any(h.vip for h in households)


def test_guests_can_be_added_after_approval_without_changing_the_budget():
    state = walk_to_approval(store.create_plan(VAGUE_WEDDING + ". Hindu Marriage Act."))
    state = store.approve_plan(state["request_id"])
    total = state["proposal"].total_cost
    state = store.set_guests(state["request_id"], [Household(id="h1", name="Sharma", members=4)])

    assert state["status"] == PlanStatus.FINALIZED
    assert state["proposal"].total_cost == total
    assert (output_dir(state["request_id"]) / "06_guest_list.csv").exists()


def test_documents_render_to_pdfs_with_thumbnails_and_open_inline(render_pdfs):
    state = walk_to_approval(store.create_plan(VAGUE_WEDDING + ". Special Marriage Act, alcohol will be served."))
    state = store.approve_plan(state["request_id"])
    client = TestClient(app)
    body = client.get(f"/api/requests/{state['request_id']}").json()
    index = {d["title"]: d for d in body["documents_index"]}

    roadmap = index["Execution roadmap"]
    assert roadmap["open"].endswith(".pdf") and roadmap["thumbnail"].endswith(".png")
    assert "Companion sheet: notice of intended marriage (Special Marriage Act) (husband / bridegroom)" in index
    pdf = client.get(f"/api/requests/{state['request_id']}/documents/file", params={"name": roadmap["open"]})
    assert pdf.status_code == 200 and pdf.headers["content-type"] == "application/pdf"
    assert pdf.headers["content-disposition"].startswith("inline")
    from io import BytesIO

    assert "Executionroadmap" in PdfReader(BytesIO(pdf.content)).pages[0].extract_text().replace(" ", "")
    thumb = client.get(f"/api/requests/{state['request_id']}/documents/file", params={"name": roadmap["thumbnail"]})
    assert thumb.content[:8] == b"\x89PNG\r\n\x1a\n"
    download = client.get(f"/api/requests/{state['request_id']}/documents/file",
                          params={"name": roadmap["open"], "download": True})
    assert download.headers["content-disposition"].startswith("attachment")


def test_final_document_keeps_compliance_compact():
    state = walk_to_approval(store.create_plan(VAGUE_WEDDING + ". Hindu Marriage Act."))
    final = store.approve_plan(state["request_id"])["final_document"]
    assert "## Permits and licences" in final
    assert "Official sources disagree" not in final


def test_requirements_link_to_the_filled_forms(render_pdfs):
    state = walk_to_approval(store.create_plan(VAGUE_WEDDING + ". Hindu Marriage Act."))
    store.approve_plan(state["request_id"])
    req = store.document_requirements(state["request_id"])
    files = {f["form_id"]: f["files"] for f in req["forms"]}

    assert [f["open"] for f in files["dl.anx16"]] == [
        "05_permits/official_form_dl_anx16.pdf", "pdf/05_permits__form_dl_anx16.pdf"]
    assert [f["title"] for f in files["dl.marraff"]] == [
        "Official form, filled: affidavit (husband / bridegroom)", "Companion sheet: affidavit (husband / bridegroom)",
        "Official form, filled: affidavit (wife / bride)", "Companion sheet: affidavit (wife / bride)"]


def test_event_date_is_asked_when_missing_and_applied(ask_details):
    state = store.create_plan("Wedding for 150 guests in Delhi, budget 50 lakh")
    question = next(q for q in state["compliance_report"].questions if q.fact == "date")
    assert question.kind == "date"
    resumed = store.submit_event_details(state["request_id"], {"date": "2027-03-07", "marriage_act": "hindu"}, None)
    state = _finish_stream(state["request_id"], resumed)
    assert state["task_spec"].date == "2027-03-07"
    assert state["task_spec"].functions[0].date == "2027-03-07"
    with pytest.raises(store.InvalidPlanStateError):
        store.submit_event_details(store.create_plan("Wedding for 150 guests in Delhi, budget 50 lakh")["request_id"],
                                   {"date": "7 March"}, None)


def test_card_date_overrides_to_be_announced():
    from app.cards.render import Guest, main_card_body
    from app.models.schemas import CardDetails, CardFunctionDetail

    state = store.create_plan("Wedding for 150 guests in Delhi, budget 50 lakh. Hindu Marriage Act.")
    details = CardDetails(bride_name="Simran", groom_name="Arjun", functions={"main": CardFunctionDetail(date="2027-03-07")})
    state = store.save_card(state["request_id"], details)

    body = main_card_body(details, state["task_spec"], Guest(), "")
    assert "Sunday, 7 March 2027" in body and "to be announced" not in body
    assert state["task_spec"].functions[0].date == "2027-03-07"
    with pytest.raises(Exception):
        CardFunctionDetail(date="March 7")
