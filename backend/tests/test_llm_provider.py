from app.llm.provider import ComposerReply, IntentParse, MockLLMProvider, _FallbackWrappedProvider
from app.models.schemas import CategoryOption, Vendor


class _FakeAlwaysFailsProvider:
    """Stands in for a real provider whose key is exhausted/unreachable — every call
    raises, forcing _FallbackWrappedProvider down to its fallback."""

    def parse_intent(self, raw_request: str) -> IntentParse:
        raise RuntimeError("simulated provider outage")

    def write_proposal_narrative(self, state) -> str:
        raise RuntimeError("simulated provider outage")

    def interpret_picker_message(self, message: str, category: str, options) -> ComposerReply:
        raise RuntimeError("simulated provider outage")

    def interpret_revision_message(self, message: str, locked) -> ComposerReply:
        raise RuntimeError("simulated provider outage")


class _FakeWorkingProvider:
    """Stands in for a real provider that succeeds — used_mock must stay False."""

    def parse_intent(self, raw_request: str) -> IntentParse:
        return IntentParse(task_spec=None, missing_fields=["budget"], clarifying_question="What's your budget?")

    def write_proposal_narrative(self, state) -> str:
        return "a real narrative"

    def interpret_picker_message(self, message: str, category: str, options) -> ComposerReply:
        return ComposerReply(kind="question", reply="a real, grounded answer")

    def interpret_revision_message(self, message: str, locked) -> ComposerReply:
        return ComposerReply(kind="change", categories=["venue"])


def _venue_option() -> CategoryOption:
    vendor = Vendor(
        id="v-test-01",
        name="Test Venue",
        category="venue",
        city="Patiala",
        rating=4.5,
        tags=["outdoor", "garden"],
        unit_cost=180000,
        pricing_unit="flat",
        capacity=400,
    )
    return CategoryOption(vendor=vendor, description="4.5★ · outdoor, garden · seats up to 400 · ₹1,80,000 flat")


def test_mock_provider_reports_used_mock_true():
    result = MockLLMProvider().parse_intent("Wedding for 50 guests in Patiala, budget 10 lakhs.")
    assert result.used_mock is True


def test_fallback_wrapper_propagates_used_mock_true_when_it_falls_through_to_mock():
    provider = _FallbackWrappedProvider(_FakeAlwaysFailsProvider())
    result = provider.parse_intent("hello")
    assert result.used_mock is True


def test_fallback_wrapper_reports_used_mock_false_when_the_primary_succeeds():
    provider = _FallbackWrappedProvider(_FakeWorkingProvider())
    result = provider.parse_intent("hello")
    assert result.used_mock is False


def test_fallback_wrapper_chains_through_multiple_failed_keys_to_mock():
    # Mirrors get_llm_provider()'s gemini branch: primary -> secondary -> Mock, each
    # hop triggered by the one before it failing.
    inner = _FallbackWrappedProvider(_FakeAlwaysFailsProvider())  # secondary key, also fails -> Mock
    outer = _FallbackWrappedProvider(_FakeAlwaysFailsProvider(), fallback=inner)  # primary key
    result = outer.parse_intent("hello")
    assert result.used_mock is True


# ---- interpret_picker_message (mid-picker) ---------------------------------------


def test_mock_picker_question_grounds_its_answer_in_the_actual_listed_facts():
    result = MockLLMProvider().interpret_picker_message("Does it have parking?", "venue", [_venue_option()])
    assert result.kind == "question"
    assert result.used_mock is True
    assert "Test Venue" in result.reply
    assert "outdoor" in result.reply  # a real known fact actually gets surfaced


def test_mock_picker_question_admits_it_cannot_answer_freeform_questions():
    result = MockLLMProvider().interpret_picker_message("Does it have parking?", "venue", [_venue_option()])
    # Must not claim an answer to something outside the vendor data — it can name
    # parking as an example of what it doesn't know, but never assert it has parking
    # (or doesn't). This is the honesty guarantee the whole feature depends on.
    assert "yes" not in result.reply.lower()
    assert "no parking" not in result.reply.lower()
    assert "confirming directly with the vendor" in result.reply.lower()


def test_mock_picker_detects_a_change_request_with_price_direction():
    result = MockLLMProvider().interpret_picker_message("show me cheaper options", "venue", [_venue_option()])
    assert result.kind == "change"
    assert result.price_direction == "cheaper"
    assert result.used_mock is True


def test_mock_picker_asks_instead_of_guessing_when_unclear():
    result = MockLLMProvider().interpret_picker_message("hmm not sure", "venue", [_venue_option()])
    assert result.kind == "unclear"
    assert result.reply  # a real clarifying question, not empty
    assert result.used_mock is True


def test_fallback_wrapper_reports_used_mock_false_for_picker_when_the_primary_succeeds():
    provider = _FallbackWrappedProvider(_FakeWorkingProvider())
    result = provider.interpret_picker_message("Any doubts?", "venue", [_venue_option()])
    assert result.used_mock is False
    assert result.kind == "question"
    assert result.reply == "a real, grounded answer"


def test_fallback_wrapper_falls_through_to_mock_for_picker_too():
    provider = _FallbackWrappedProvider(_FakeAlwaysFailsProvider())
    result = provider.interpret_picker_message("Any doubts?", "venue", [_venue_option()])
    assert result.used_mock is True


# ---- interpret_revision_message (post-approval) -----------------------------------


def _locked_venue() -> list[dict]:
    return [{"category": "venue", "vendor_name": "Test Venue", "facts": "4.5★ · outdoor, garden · ₹1,80,000 flat"}]


def test_mock_revision_detects_the_mentioned_category_and_price_direction():
    result = MockLLMProvider().interpret_revision_message("I want a cheaper venue instead", _locked_venue())
    assert result.kind == "change"
    assert result.categories == ["venue"]
    assert result.price_direction == "cheaper"
    assert result.used_mock is True


def test_mock_revision_detects_whole_plan_requests():
    result = MockLLMProvider().interpret_revision_message("let's start over", _locked_venue())
    assert result.kind == "change"
    assert {"venue", "catering", "decor", "photography", "entertainment"} <= set(result.categories)


def test_mock_revision_question_grounds_its_answer_in_locked_vendor_facts():
    result = MockLLMProvider().interpret_revision_message("Does the venue have parking?", _locked_venue())
    assert result.kind == "question"
    assert "Test Venue" in result.reply
    assert "confirming directly with the vendor" in result.reply.lower()


def test_mock_revision_asks_instead_of_guessing_when_no_category_is_named():
    result = MockLLMProvider().interpret_revision_message("make it feel more special", _locked_venue())
    assert result.kind == "unclear"
    assert result.reply
    assert "venue" in result.reply.lower()  # names the options rather than guessing one


def test_fallback_wrapper_falls_through_to_mock_for_revision_too():
    provider = _FallbackWrappedProvider(_FakeAlwaysFailsProvider())
    result = provider.interpret_revision_message("cheaper catering", _locked_venue())
    assert result.used_mock is True
