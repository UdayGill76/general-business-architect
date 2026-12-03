import time

import pytest
from google.genai import errors

from app.config import settings
from app.llm import provider as llm
from app.llm.provider import _MODEL_COOLDOWN, GEMINI_BREAKER, GeminiProvider, GeminiUnavailable, _FallbackWrappedProvider, _RulesFirstProvider


def _api_error(code: int) -> errors.APIError:
    return errors.APIError(code, {"error": {"code": code, "message": "fake", "status": "FAKE"}})


class ScriptedGemini(GeminiProvider):
    """Answers each (key, model) call from a script instead of the network."""

    def __init__(self, script, keys=("k1", "k2"), models=("big", "lite"), delay=0.0):
        super().__init__(keys=list(keys), models=list(models))
        self.script = script
        self.delay = delay
        self.calls = []

    def _call(self, key, model, prompt, timeout_s, json_mode=False):
        self.calls.append((key, model))
        time.sleep(min(self.delay, timeout_s))
        outcome = self.script.get((key, model), "ok")
        if isinstance(outcome, int):
            raise _api_error(outcome)
        return '{"answer": "ok"}'


@pytest.fixture(autouse=True)
def fresh_breaker():
    GEMINI_BREAKER.reset()
    _MODEL_COOLDOWN.clear()
    original = (settings.llm_time_budget_seconds, settings.llm_cooldown_seconds)
    yield
    settings.llm_time_budget_seconds, settings.llm_cooldown_seconds = original
    GEMINI_BREAKER.reset()
    _MODEL_COOLDOWN.clear()


def test_overloaded_model_skips_other_keys_and_tries_the_lighter_model():
    gemini = ScriptedGemini({("k1", "big"): 503})
    assert gemini._chat("s", "u")
    assert gemini.calls == [("k1", "big"), ("k1", "lite")]


def test_quota_error_moves_to_the_next_key_on_the_same_model():
    gemini = ScriptedGemini({("k1", "big"): 429})
    assert gemini._chat("s", "u")
    assert gemini.calls == [("k1", "big"), ("k2", "big")]


def test_total_time_is_capped_by_the_budget():
    settings.llm_time_budget_seconds = 3
    gemini = ScriptedGemini({k: 429 for k in [("k1", "big"), ("k2", "big"), ("k1", "lite"), ("k2", "lite")]}, delay=1.2)
    started = time.monotonic()
    with pytest.raises(GeminiUnavailable):
        gemini._chat("s", "u")
    assert time.monotonic() - started < 3.5


def test_after_a_failure_gemini_is_skipped_during_cooldown():
    gemini = ScriptedGemini({("k1", "big"): 503, ("k1", "lite"): 503})
    with pytest.raises(GeminiUnavailable):
        gemini._chat("s", "u")
    calls_before = len(gemini.calls)
    with pytest.raises(GeminiUnavailable):
        gemini._chat("s", "u")
    assert len(gemini.calls) == calls_before


def test_failure_falls_back_to_rule_based_parsing_quickly():
    gemini = ScriptedGemini({("k1", "big"): 503, ("k1", "lite"): 503})
    result = _FallbackWrappedProvider(gemini).parse_intent("Wedding in Patiala for 200 guests, budget 10 lakh")
    assert result.used_mock and result.task_spec.city == "Patiala"


class _MustNotBeCalled(llm.MockLLMProvider):
    def parse_intent(self, raw_request):
        raise AssertionError("LLM was called for a simple request")


def test_simple_complete_request_skips_the_llm():
    result = _RulesFirstProvider(_MustNotBeCalled()).parse_intent("Wedding in Lucknow for 300 guests, budget 20 lakh")
    assert not result.used_mock and result.task_spec.guest_count == 300


def test_request_missing_a_city_still_goes_to_the_llm():
    called = []

    class Recorder(llm.MockLLMProvider):
        def parse_intent(self, raw_request):
            called.append(raw_request)
            return super().parse_intent(raw_request)

    _RulesFirstProvider(Recorder()).parse_intent("Wedding for 300 guests, budget 20 lakh")
    assert called


def test_short_json_jobs_try_the_fast_model_first_and_writing_the_big_one():
    gemini = ScriptedGemini({}, keys=("k1",), models=("big", "lite"))
    gemini._fast_models = ["lite", "big"]
    gemini._chat("s", "u")
    gemini._chat("s", "u", json_mode=False)
    assert gemini.calls == [("k1", "lite"), ("k1", "big")]


def test_an_overloaded_big_model_does_not_block_fast_jobs():
    gemini = ScriptedGemini({("k1", "big"): 503}, keys=("k1",), models=("big", "lite"))
    gemini._fast_models = ["lite", "big"]
    assert gemini._chat("s", "u")
    assert gemini.calls == [("k1", "lite")]


def test_a_timed_out_model_is_skipped_but_the_lite_models_keep_answering():
    """The large model timing out must not send the next request to the rule-based
    fallback: only that model cools down, and the lighter ones still answer."""
    calls = []

    class Flaky(GeminiProvider):
        def _call(self, key, model, prompt, timeout_s, json_mode=False):
            calls.append((model, round(timeout_s)))
            if model == "big":
                raise TimeoutError("deadline")
            return '{"answer": "ok"}'

    provider = Flaky(keys=["k"], models=["big", "lite"], fast_models=["lite", "big"])
    assert provider._chat("s", "u", json_mode=False) == '{"answer": "ok"}'
    assert calls[0] == ("big", round(settings.llm_attempt_seconds))
    calls.clear()
    # Next narrative call goes straight to the lite model while "big" cools down.
    assert provider._chat("s", "u", json_mode=False) == '{"answer": "ok"}'
    assert calls == [("lite", calls[0][1])]
    assert not GEMINI_BREAKER.is_open()
