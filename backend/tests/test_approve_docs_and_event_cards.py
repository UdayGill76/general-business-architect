"""Accepting the plan in chat offers the Approve button; the permit pack and attachments
checklist always say something; non-wedding events get their own invitation designs."""

import pytest

from app import store
from app.cards.render import main_card_body, Guest
from app.cards.templates import TEMPLATES_BY_ID, templates_for
from app.documents.pack import output_dir
from app.models.schemas import CardDetails, CardFunctionDetail, PlanStatus
from app.planning.proceed import wants_to_proceed
from tests.helpers import walk_to_approval

CONVENTION = "IEEE convention at Thapar University Patiala for 100 guests, budget 5 lakh"


def _awaiting_convention():
    state = walk_to_approval(store.create_plan(CONVENTION))
    assert state["status"] == PlanStatus.AWAITING_APPROVAL
    return state


@pytest.mark.parametrize("message", [
    "oh then its cool bro", "nothing anymore proceed", "looks good", "ok approve it", "yes", "no more changes",
    "that works, go ahead",
])
def test_acceptance_is_recognised(message):
    assert wants_to_proceed(message)


@pytest.mark.parametrize("message", [
    "change the venue", "cheaper catering", "is the venue fine?", "not happy with the photographer",
    "fine but cheaper decor", "i want a different photographer", "more food please",
])
def test_change_requests_are_not_acceptance(message):
    assert not wants_to_proceed(message)


def test_accepting_offers_approve_without_approving():
    state = _awaiting_convention()
    after, answer = store.prepare_revise_message(state["request_id"], "nothing anymore proceed")

    assert after["status"] == PlanStatus.AWAITING_APPROVAL  # approval stays an explicit click
    assert [a.kind for a in answer.actions] == ["approve"]
    assert "Which part" not in answer.text


def test_which_part_question_names_only_this_plans_stops():
    from app.llm.provider import MockLLMProvider

    locked = [{"category": "catering", "vendor_name": "A", "facts": ""},
              {"category": "av_sound", "vendor_name": "B", "facts": ""}]
    reply = MockLLMProvider().interpret_revision_message("hmm", locked).reply
    assert "catering" in reply and "sound & AV" in reply
    assert "decor" not in reply and "entertainment" not in reply


def test_permit_pack_and_attachments_are_never_empty():
    state = _awaiting_convention()
    store.approve_plan(state["request_id"])
    permits = output_dir(state["request_id"]) / "05_permits"

    index = (permits / "README.md").read_text(encoding="utf-8")
    assert "Caterer FSSAI licence check" in index
    assert "Not needed for this event" in index and "not using a drone" in index.lower()

    checklist = (permits / "attachments_checklist.md").read_text(encoding="utf-8")
    assert "Written permission from Thapar University" in checklist
    assert "FSSAI licence" in checklist
    assert checklist.count("- [ ]") >= 4


def test_each_event_kind_has_its_own_designs():
    conference = {t.id for t in templates_for("conference")}
    assert {"summit", "keynote", "campus"} <= conference
    assert not conference & {"marigold", "royal", "mehendi"}
    assert "diya" in {t.id for t in templates_for("religious")}
    assert {"confetti", "balloons"} <= {t.id for t in templates_for("birthday")}
    assert "stage" in {t.id for t in templates_for("concert")}
    assert "royal" not in {t.id for t in templates_for("conference")}
    assert templates_for("unknown-kind")  # falls back to the general designs


def test_conference_card_has_no_wedding_wording():
    state = _awaiting_convention()
    details = CardDetails(template_id="summit", language="en", title="IEEE Convention 2027",
                          host_line="IEEE Student Branch, TIET", featuring="Dr. A. Sharma",
                          functions={"main": CardFunctionDetail(time="10:00 AM")})
    body = main_card_body(details, state["task_spec"], Guest("Dear ____", "____"), "Main Auditorium")

    assert "IEEE Convention 2027" in body and "cordially invites you to" in body
    assert "In the presence of" in body
    for word in ("marriage", "Wedding", "bride", "&amp; Family"):
        assert word not in body


def test_conference_card_saves_and_rejects_wedding_designs():
    state = _awaiting_convention()
    rid = store.approve_plan(state["request_id"])["request_id"]
    with pytest.raises(store.InvalidPlanStateError, match="not offered"):
        store.save_card(rid, CardDetails(template_id="royal", title="IEEE Convention"))
    with pytest.raises(store.InvalidPlanStateError, match="title"):
        store.save_card(rid, CardDetails(template_id="summit"))
    saved = store.save_card(rid, CardDetails(template_id="summit", title="IEEE Convention 2027"))
    assert saved["card"].details.title == "IEEE Convention 2027"


def test_wedding_card_still_needs_both_names():
    state = store.create_plan("Wedding for 120 guests in Delhi on 2027-02-14, budget 60 lakh.")
    with pytest.raises(store.InvalidPlanStateError, match="bride"):
        store.save_card(state["request_id"], CardDetails(template_id="royal", bride_name="Simran"))
    assert "wedding" in TEMPLATES_BY_ID["royal"].kinds
