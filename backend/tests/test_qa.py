"""The question system (app/qa): routing, calculators, and answers from each source.
These run without any LLM (the test settings use the mock provider), which is also how
the app behaves when Gemini is unreachable."""

from fastapi.testclient import TestClient

from app import store
from app.main import app
from app.qa import calculators
from app.qa.answer import answer_question
from app.qa.router import looks_like_question, route


def _plan(text="Wedding for 300 guests in Delhi, budget 20 lakhs, with a DJ"):
    state = store.create_plan(text)
    rid = state["request_id"]
    if state["status"].value == "needs_details":
        state = store.submit_event_details(rid, {}, None)
        for state in store.stream_chosen_graph(rid, state):
            pass
    return state


def test_questions_and_change_requests_are_told_apart():
    assert looks_like_question("how much alcohol will I need for 500 people")
    assert looks_like_question("is the venue both indoor and outdoor?")
    assert looks_like_question("compare these options")
    assert looks_like_question("what if we drop the DJ")
    assert not looks_like_question("can you show cheaper options?")
    assert not looks_like_question("show me other venues")
    assert not looks_like_question("cheaper venue please")


def test_routing_by_pattern_needs_no_llm():
    cases = {
        "how much alcohol for 500 people": "quantities",
        "how many chairs do we need?": "quantities",
        "do I need a licence to serve alcohol?": "permits",
        "list the permits": "permits",
        "when should I book the photographer?": "timing",
        "where can I save money?": "savings",
        "is ₹1,700 a plate a fair price?": "compare",
        "how many guests are from out of town?": "guests",
        "is it hot in Jaipur in May?": "weather",
        "how much shagun is normal?": "etiquette",
        "how do I change the caterer?": "help",
        "what is my total?": "plan",
        "is the venue indoor or outdoor?": "vendor",
    }
    for question, group in cases.items():
        assert route(question) == group, question


def test_calculators_are_plain_arithmetic_and_clamp_bad_inputs():
    rows, _, assumptions = calculators.run("alcohol", {"guests": 500, "hours": 4})
    first = {r.label: r.value for r in rows}
    again = {r.label: r.value for r in calculators.run("alcohol", {"guests": 500, "hours": 4})[0]}
    assert first == again
    # 500 guests, 60% drink, 2 + 3 drinks each = 1,500 drinks; 55% spirits at 12.5 pegs a bottle.
    assert first["Spirits (whisky, rum, vodka)"] == "66 bottles"
    assert first["Beer"] == "450 bottles"
    shares = {a.key: a.value for a in assumptions}
    assert shares["drinking_share"] == 60
    clamped = {a.key: a.value for a in calculators.run("alcohol", {"guests": -5, "drinking_share": 400})[2]}
    assert clamped["guests"] == 1 and clamped["drinking_share"] == 100
    for calc in calculators.CALCULATORS:
        assert calculators.run(calc)[0]


def test_answers_name_their_source_and_agent():
    state = _plan()
    alcohol = answer_question("how much alcohol will I need for 500 people", state)
    assert alcohol.source_kind == "estimate" and alcohol.agent == "logistics" and alcohol.calculator == "alcohol"
    assert any(a.key == "guests" and a.value == 500 for a in alcohol.assumptions)
    permits = answer_question("do I need a licence for a DJ?", state)
    assert permits.source_kind == "permits" and permits.agent == "compliance"
    assert "not legal advice" in permits.text
    total = answer_question("what is my total?", state)
    assert total.source_kind == "plan" and "₹" in total.text
    help_answer = answer_question("how do I change the caterer?", state)
    assert help_answer.source_kind == "help" and "Change" in help_answer.text


def test_general_questions_say_so_when_no_model_is_available():
    state = _plan()
    answer = answer_question("how much shagun is normal?", state)
    assert answer.source_kind == "guidance" and not answer.used_llm
    assert "isn't reachable" in answer.text


def test_vendor_questions_fall_back_to_the_pages_own_lines(monkeypatch):
    state = _plan()
    assert state.get("category_options"), "expected vendor options on screen"
    page = ("Areas Available ( 2 ) indoor 300 Seating Banquet Hall. indoor & outdoor 600 Seating Banquet & Lawn. "
            "Adequate parking space is available for guests. Outside alcohol not permitted.")
    monkeypatch.setattr("app.qa.answer.page_text", lambda url: (page, "2026-12-02"))
    answer = answer_question("is the venue both indoor and outdoor?", state)
    assert answer.group == "vendor" and answer.source_kind == "vendor_page"
    joined = answer.text + " ".join(r.value for r in answer.rows)
    assert "outdoor" in joined.lower()


def test_ask_endpoint_and_calculator_endpoint():
    client = TestClient(app)
    state = _plan()
    resp = client.post(f"/api/requests/{state['request_id']}/ask", json={"message": "how many chairs for 250 guests?"})
    assert resp.status_code == 200
    answer = resp.json()["answer"]
    assert answer["calculator"] == "seating"
    recalc = client.post("/api/calculators/seating", json={"values": {"guests": 250, "seated_share": 100}})
    assert recalc.status_code == 200
    rows = {r["label"]: r["value"] for r in recalc.json()["rows"]}
    assert rows["Chairs"] == "250"
    assert client.post("/api/calculators/nope", json={}).status_code == 404


def test_asking_for_cheaper_options_is_a_change_not_a_question():
    for text in ["can you suggest cheaper options?", "any cheaper ones?", "are there other decorators?"]:
        assert not looks_like_question(text), text
    assert route("why was catering skipped?") == "plan"


def _with_food_venue(state, url="https://www.wedmegood.com/wedding-venues/x"):
    from app.models.schemas import ProposalLineItem, VendorCategory

    venue = ProposalLineItem(category=VendorCategory.VENUE, vendor_id="v-food", vendor_name="Food Farm", unit_cost=1350,
                             pricing_unit="per_guest", quantity=300, subtotal=405000, includes_catering=True,
                             price_basis="listed", price_source_url=url)
    others = [li for li in state["proposal"].line_items if not (li.is_vendor and li.category.value in ("venue", "catering"))]
    proposal = state["proposal"].model_copy(update={"line_items": [venue, *others]})
    return {**state, "proposal": proposal}


def test_why_catering_was_skipped_names_the_venue_that_includes_food():
    state = _with_food_venue(_plan())
    answer = answer_question("why was catering skipped?", state)
    assert "Food Farm" in answer.text and "includes food" in answer.text


def test_outside_catering_is_checked_on_the_venue_page_first(monkeypatch):
    from app.qa import catering

    state = _with_food_venue(_plan())
    monkeypatch.setattr(catering, "page_text", lambda url: ("Catering policy: Inhouse & outside catering allowed.", "2026-12-02"))
    new_state, answer = catering.handle("I'd like outside catering", state, can_change=True)
    assert answer is None
    venue = next(li for li in new_state["proposal"].line_items if li.is_vendor and li.category.value == "venue")
    assert not venue.includes_catering and venue.price_basis == "range" and "hall only" in venue.price_note
    from app.agents.logistics import _remaining_categories

    assert "catering" in [c.value for c in _remaining_categories(new_state)]

    monkeypatch.setattr(catering, "page_text", lambda url: ("Outside catering not permitted. Inhouse DJ available.", "2026-12-02"))
    same, refusal = catering.handle("I'd like outside catering", state, can_change=True)
    assert same is state and "not allowed" in refusal.text
    assert refusal.actions[0].kind == "change_category"

    monkeypatch.setattr(catering, "page_text", lambda url: ("Lovely lawns and a banquet hall.", "2026-12-02"))
    same, unsure = catering.handle("I'd like outside catering", state, can_change=True)
    assert unsure is not None and "doesn't say" in unsure.text
    forced, none = catering.handle("plan outside catering anyway", state, can_change=True)
    assert none is None
