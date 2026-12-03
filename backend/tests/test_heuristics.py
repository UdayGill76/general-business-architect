from app.llm.heuristics import parse_preferences, parse_task_spec_or_missing


def test_parses_budget_with_lakh_suffix():
    spec, missing = parse_task_spec_or_missing("Planning a wedding for 300 guests in Patiala, budget of 5 lakhs.")
    assert missing == []
    assert spec.budget == 500_000
    assert spec.guest_count == 300
    assert spec.city == "Patiala"
    assert spec.occasion == "wedding"


def test_parses_plain_rupee_budget():
    spec, missing = parse_task_spec_or_missing("Corporate conference for 150 people, budget ₹800000, in Bangalore.")
    assert missing == []
    assert spec.budget == 800_000
    assert spec.guest_count == 150
    assert spec.city == "Bangalore"


def test_asks_for_clarification_when_nothing_detected():
    spec, missing = parse_task_spec_or_missing("Just get something organized please.")
    assert spec is None
    assert set(missing) == {"occasion", "guest_count", "budget"}


def test_asks_only_for_what_is_actually_missing():
    # Occasion is stated ("wedding"); guest count and budget are not.
    spec, missing = parse_task_spec_or_missing("Outdoor vegetarian wedding with live music and photography.")
    assert spec is None
    assert set(missing) == {"guest_count", "budget"}


def test_parses_preferences():
    prefs = parse_preferences("Outdoor vegetarian wedding with live music and photography.")
    assert "outdoor" in prefs
    assert "vegetarian" in prefs
    assert "live music" in prefs
    assert "photography" in prefs
