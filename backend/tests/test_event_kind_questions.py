"""Event-details questions depend on the kind of event: a conference or product reveal is
never asked about a baraat, a marriage act or a wedding date; a wedding still is."""

from app.agents.orchestrator import with_event_kind, with_place
from app.compliance.engine import evaluate_compliance
from app.llm.heuristics import parse_task_spec_or_missing


def questions(text):
    spec, _ = parse_task_spec_or_missing(text)
    report = evaluate_compliance(with_event_kind(with_place(spec)))
    return {q.fact: q.question for q in report.questions}, report


def test_conference_and_product_reveal_get_no_wedding_questions():
    for text in ["Product reveal for 150 people in Delhi, budget 10 lakh",
                 "IEEE convention for 100 people at Thapar University, budget 4.05 lakh"]:
        asked, _ = questions(text)
        joined = " ".join(asked.values()).lower()
        assert "baraat" not in joined and "marriage" not in joined and "wedding" not in joined
        assert "public_road_procession" not in asked and "marriage_act" not in asked
        assert "temporary_structure" not in asked  # an indoor conference has no pandal
        assert "ticketed" in asked and "serves_alcohol" in asked


def test_wedding_still_gets_its_questions():
    asked, _ = questions("Wedding for 300 guests in Delhi, budget 12 lakhs")
    assert "baraat" in asked["public_road_procession"].lower()
    assert {"marriage_act", "serves_alcohol", "temporary_structure"} <= set(asked)
    assert "ticketed" not in asked
    assert asked["date"] == "What is the date of the wedding?"


def test_puja_asks_about_a_shobha_yatra_not_alcohol():
    asked, _ = questions("Satyanarayan puja for 80 guests in Varanasi, budget 1.5 lakh")
    assert "shobha yatra" in asked["public_road_procession"].lower()
    assert "serves_alcohol" not in asked
    assert asked["date"] == "What is the date of the puja?"


def test_a_stated_fact_still_counts_when_its_question_is_skipped():
    asked, report = questions("Corporate dinner with cocktails for 120 people in Delhi, budget 6 lakh")
    assert "serves_alcohol" not in asked
    assert any("liquor" in item.name.lower() for item in report.items)
    assert asked["date"] == "What is the date of the event?"
