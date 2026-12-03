"""LLM provider abstraction. Every agent that needs language-model reasoning talks to
this interface only, never to a specific SDK — this is what makes the mock-first /
real-API-later split possible without touching agent code (cost-priority
order: Gemini primary, Groq/OpenRouter fallback, Anthropic used sparingly).

Selected via settings.llm_provider ("mock" | "gemini" | "groq" | "openrouter").
Falls back to the mock provider automatically if a real provider errors out (missing
key, network issue, bad response) so the pipeline never hard-fails on an LLM hiccup.
"""

import json
import logging
import time
from datetime import date
from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from app.config import settings
from app.llm.heuristics import (
    event_type_for,
    parse_budget,
    parse_date,
    parse_event_facts,
    parse_guest_count,
    parse_marriage_act,
    parse_preferences,
    parse_task_spec_or_missing,
    parse_venue_type,
)
from app.models.schemas import (
    CategoryOption,
    MarriageAct,
    MusicKind,
    TaskSpec,
    VendorCategory,
    VenueType,
    main_function,
)
from app.models.state import GBAState

logger = logging.getLogger(__name__)


@dataclass
class IntentParse:
    """The result of parse_intent. task_spec is None when required fields (occasion,
    guest_count, budget) weren't actually stated — Orchestrator asks instead of
    proceeding on a guess in that case. clarifying_question is the provider's own
    wording for that ask; only real LLM providers fill it in (they can react to what
    *was* said), the mock provider leaves it None and Orchestrator falls back to a
    deterministic template."""

    task_spec: TaskSpec | None
    missing_fields: list[str] = field(default_factory=list)
    clarifying_question: str | None = None
    # True only when MockLLMProvider actually produced this result — including when
    # it was reached at the end of a real provider's fallback chain (every key
    # exhausted/erroring). _FallbackWrappedProvider passes this straight through
    # unmodified, so it naturally reflects whichever provider really answered.
    # Surfaced to the user (PlanResponse.used_mock_llm) instead of degrading
    # silently — see orchestrator_node.
    used_mock: bool = False


@dataclass
class ComposerReply:
    """Classification + extraction for a free-text message typed either mid-picker
    (looking at one category's options) or while reviewing an awaiting-approval plan
    — the same three-way question covers both:

    - "question": the client is asking about a fact regarding something already on
      offer/locked. `reply` carries a grounded answer — only the vendor fields
      actually given, never invented (see the two *_SYSTEM_PROMPT constants below).
    - "change": the client wants something different. `categories` (revision context
      only — a picker-context reply always implies just the category it was asked
      about, so the caller fills that in itself), `price_direction`, and
      `preferences` describe what to change.
    - "unclear": can't confidently tell which of the above. `reply` carries a short
      clarifying question. This is the deliberate default over guessing — silently
      answering nothing, or silently changing the wrong thing, are both worse than
      asking (same "ask, don't guess" principle the clarification flow already
      follows).

    Same used_mock convention as IntentParse — surfaced to the user rather than
    silently degrading when every real provider is unavailable."""

    kind: str  # "question" | "change" | "unclear"
    reply: str | None = None
    categories: list[str] = field(default_factory=list)
    price_direction: str | None = None  # "cheaper" | "pricier" | None
    preferences: list[str] = field(default_factory=list)
    used_mock: bool = False


_NARRATIVE_SYSTEM_PROMPT = (
    "You are the Documentation Agent of an event-planning system. Given a finalized, "
    "budget-approved event plan as structured JSON, write a polished, warm, professional "
    "proposal summary in Markdown for the client. Do not invent costs or vendors beyond "
    "what is given, and do not perform any arithmetic — all totals are already computed. "
    "Line items of kind 'compliance' are permit or licence fees and 'buffer' is a contingency reserve: you may "
    "name them, but never describe legal requirements, never claim the plan is legally compliant or complete, "
    "and never add permits, fees, authorities or deadlines. Say that permits and licences are detailed in the "
    "compliance section that follows, which must be confirmed with the issuing authorities. "
    "Amounts are already written in Indian rupees (for example ₹4,05,000); copy them exactly as given. "
    "Keep it to 3-5 short paragraphs plus a closing line."
)

_INTENT_SYSTEM_PROMPT = (
    "You are the Orchestrator Agent of an event-planning system, talking directly to the "
    "client. Extract structured event-planning details from their natural-language message. "
    "Respond with ONLY a JSON object with these exact keys: "
    "occasion (string or null), guest_count (integer or null), "
    "budget (number in INR, convert lakh/crore/k to plain numbers, or null), "
    "city (string or null), date (the event date as YYYY-MM-DD, or null if no specific date is stated), "
    "venue_type (one of hotel, banquet_hall, farmhouse, residence, open_ground, community_centre, other, "
    "or null if the kind of venue is not stated), "
    "serves_alcohol, public_road_procession, temporary_structure, generator, drone, ticketed (each true, false, "
    "or null when the message does not say; public_road_procession means a baraat or procession on public roads, "
    "temporary_structure means a pandal, tent or shamiana), "
    "music (array drawn from dj, live_band, recorded; empty if not stated), "
    "marriage_act (hindu, special, anand, other, or null if not stated), "
    "preferences (array of short lowercase strings), "
    "clarifying_question (string or null). "
    "occasion, guest_count, and budget are required to plan anything — if the message does "
    "not actually state one of them, you MUST return null for it rather than inventing or "
    "assuming a plausible value (do not default to a generic occasion, a round guest count, "
    "or a typical budget). city and preferences are optional; leave them null/empty if unstated. "
    "If occasion, guest_count, or budget is null, also set clarifying_question to one short, "
    "warm, specific sentence asking only for what's missing, written the way an experienced "
    "event planner would ask a client — acknowledge anything they did already tell you, name "
    "exactly what you still need, and nothing more. If all three are present, set "
    "clarifying_question to null. No prose, no markdown fences, just the JSON object."
)

_PICKER_MESSAGE_SYSTEM_PROMPT = (
    "You are the Logistics Agent of an event-planning system. The client is looking at a batch of "
    "options for one category and just sent a message. Vendor data for the current options will be given "
    "as JSON — rating, tags, price, pricing unit, and capacity (venues only) are the ONLY facts you "
    "actually know about each listing. Classify the message as exactly one of: "
    "'question' — they're asking about a fact regarding one of these options. Answer using ONLY the given "
    "data; if it's not covered, say so plainly and suggest confirming directly with the vendor, never guess. "
    "'change' — they want to see different options for this category (e.g. cheaper, pricier, a different "
    "style or preference). Extract price_direction ('cheaper', 'pricier', or null) and any short lowercase "
    "preference tags (e.g. 'outdoor', 'traditional', 'vegetarian'). "
    "'unclear' — you cannot confidently tell which of the above they mean. Write one short, warm clarifying "
    "question. "
    'Respond with ONLY a JSON object: {"kind": ..., "reply": string or null, '
    '"price_direction": string or null, "preferences": array of strings}. No prose, no markdown fences.'
)

_REVISION_MESSAGE_SYSTEM_PROMPT = (
    "You are the Logistics Agent of an event-planning system. The client has an event plan awaiting their "
    "approval and just sent a message. The plan's current picks will be given as JSON — vendor name, "
    "rating, tags, price, pricing unit, and capacity (venues only) are the ONLY facts you actually know "
    "about each one. The possible categories are exactly the 'category' values of the current picks; this "
    "plan has no others (a conference has no decor or entertainment unless it is listed). Classify the message as exactly one of: "
    "'question' — asking about a fact regarding one of the already-chosen vendors above. Answer using ONLY "
    "the given data; if it's not covered, say so plainly rather than guessing. "
    "'change' — they want to revise part of the plan. Extract exactly which category name(s), from those "
    "above, are actually mentioned or clearly implied — do not include ones they didn't reference. If they "
    "clearly mean the whole plan (e.g. 'let's start over'), include all of them. Also extract price_direction "
    "('cheaper', 'pricier', or null) and any short lowercase preference tags. "
    "'unclear' — you cannot confidently tell which category(ies) or what they want changed. Write one short "
    "clarifying question that names this plan's categories as options. "
    'Respond with ONLY a JSON object: {"kind": ..., "reply": string or null, "categories": array of '
    'strings, "price_direction": string or null, "preferences": array of strings}. No prose, no markdown fences.'
)

_REQUIRED_FIELDS = ("occasion", "guest_count", "budget")

# ---- Deterministic mock-provider heuristics for ComposerReply -------------------
# Mirrors the spirit of llm/heuristics.py: no LLM, small fixed vocabularies, honest
# about what it can't tell rather than guessing. Weaker than the real providers by
# nature (free text is inherently open-ended, a keyword list can't generalize the
# way language understanding can) — that's expected of a fallback, not hidden from
# the user (see used_mock / the "Rule-based parsing" badge convention).

_QUESTION_WORDS = ("does", "do", "is", "are", "can", "will", "what", "how", "where", "who", "which", "has", "have")


def _looks_like_question(message: str) -> bool:
    stripped = message.strip().lower()
    if stripped.endswith("?"):
        return True
    first_word = stripped.split(" ", 1)[0].strip(",.!") if stripped else ""
    return first_word in _QUESTION_WORDS


_PRICE_DOWN_WORDS = (
    "cheaper", "less expensive", "lower cost", "lower price", "more affordable",
    "affordable", "budget-friendly", "budget friendly", "cheap",
)
_PRICE_UP_WORDS = (
    "pricier", "more expensive", "higher end", "high end", "premium", "luxury",
    "fancier", "nicer", "upscale", "better quality",
)


def _detect_price_direction(message: str) -> str | None:
    lower = message.lower()
    if any(w in lower for w in _PRICE_DOWN_WORDS):
        return "cheaper"
    if any(w in lower for w in _PRICE_UP_WORDS):
        return "pricier"
    return None


_CATEGORY_SYNONYMS = {
    "venue": ("venue", "hall", "location", "place"),
    "catering": ("catering", "caterer", "food", "menu", "cuisine"),
    "decor": ("decor", "décor", "decoration", "flowers", "florals"),
    "photography": ("photography", "photographer", "photos", "pictures", "camera"),
    "entertainment": ("entertainment", "dj", "band", "music"),
    "av_sound": ("sound", "speaker", "mic", "audio", "projector", "av setup"),
    "cake": ("cake",),
    "pandit": ("pandit", "priest", "purohit", "samagri"),
    "security": ("security", "guard", "bouncer"),
    "printing": ("printing", "delegate kit", "badges", "banner", "standee"),
}
_WHOLE_PLAN_WORDS = ("everything", "whole plan", "entire plan", "start over", "from scratch", "redo it all", "all of it")


def which_part_question(locked: list[dict]) -> str:
    """Asks which stop to change, naming only the stops this plan actually has."""
    names = list(dict.fromkeys(item["category"].replace("_", " & ").replace("av & sound", "sound & AV")
                               for item in locked if item.get("category")))
    if not names:
        return "Which part would you like to change?"
    listed = names[0] if len(names) == 1 else ", ".join(names[:-1]) + f" or {names[-1]}"
    return f"Which part would you like to change: {listed}? If it all looks right, you can approve the plan."


def _detect_categories(message: str) -> list[str]:
    lower = message.lower()
    if any(w in lower for w in _WHOLE_PLAN_WORDS):
        return [c.value for c in VendorCategory]
    return [name for name, synonyms in _CATEGORY_SYNONYMS.items() if any(s in lower for s in synonyms)]


def price_evidence(vendor) -> dict:
    """Where a vendor's price comes from, for grounding an answer: the structured
    source fields, plus the retrieved range evidence when the price is a range."""
    from app.rag.index import search

    evidence = {
        "price_basis": vendor.price_basis,
        "price_note": vendor.price_note,
        "price_source": vendor.price_source,
        "price_source_url": vendor.price_source_url,
    }
    if vendor.price_basis == "range":
        hits = search(f"price range for {vendor.category.value} in {vendor.city}", kind="range",
                      category=vendor.category.value, limit=1)
        if hits:
            evidence["range_evidence"] = hits[0]["text"]
    return evidence


class LLMProvider(ABC):
    @abstractmethod
    def parse_intent(self, raw_request: str) -> IntentParse: ...

    @abstractmethod
    def write_proposal_narrative(self, state: GBAState) -> str: ...

    @abstractmethod
    def interpret_picker_message(self, message: str, category: str, options: list[CategoryOption]) -> ComposerReply: ...

    @abstractmethod
    def interpret_revision_message(self, message: str, locked: list[dict]) -> ComposerReply: ...

    def complete(self, system_prompt: str, user_prompt: str, json_mode: bool = True) -> str | None:
        """A free-form call for the question system (app/qa). None means no real model
        is available (mock mode, or every model failed); callers then answer without one."""
        return None


class MockLLMProvider(LLMProvider):
    """Rule-based, zero-dependency provider. Default and always-available fallback."""

    def parse_intent(self, raw_request: str) -> IntentParse:
        task_spec, missing = parse_task_spec_or_missing(raw_request)
        return IntentParse(task_spec=task_spec, missing_fields=missing, used_mock=True)

    def write_proposal_narrative(self, state: GBAState) -> str:
        from app.agents.documentation import render_template_narrative

        return render_template_narrative(state)

    def interpret_picker_message(self, message: str, category: str, options: list[CategoryOption]) -> ComposerReply:
        from app.llm.descriptions import describe_vendor

        if _looks_like_question(message):
            facts = "; ".join(
                f"{opt.vendor.name} — {describe_vendor(opt.vendor)}"
                + (f" (price source: {opt.vendor.price_source_url})" if opt.vendor.price_source_url else "")
                for opt in options
            )
            reply = (
                f"I can't reason about the question itself right now, but here's everything on file: {facts}. "
                "That's the full extent of what's listed — rating, tags, price, and capacity for venues — so "
                "anything else (parking, menu specifics, policies) is worth confirming directly with the vendor."
            )
            return ComposerReply(kind="question", reply=reply, used_mock=True)

        price_direction = _detect_price_direction(message)
        preferences = parse_preferences(message)
        if price_direction or preferences:
            return ComposerReply(kind="change", price_direction=price_direction, preferences=preferences, used_mock=True)

        return ComposerReply(
            kind="unclear",
            reply=f"Not sure what you'd like different about the {category} options — cheaper, pricier, or a different style?",
            used_mock=True,
        )

    def interpret_revision_message(self, message: str, locked: list[dict]) -> ComposerReply:
        if _looks_like_question(message):
            facts = "; ".join(f"{item['category']} — {item['vendor_name']}: {item['facts']}" for item in locked)
            reply = (
                f"I can't reason about the question itself right now, but here's everything on file: {facts}. "
                "Anything beyond that (parking, menu specifics, policies) is worth confirming directly with the vendor."
            )
            return ComposerReply(kind="question", reply=reply, used_mock=True)

        categories = _detect_categories(message)
        price_direction = _detect_price_direction(message)
        preferences = parse_preferences(message)
        if categories:
            return ComposerReply(
                kind="change", categories=categories, price_direction=price_direction, preferences=preferences, used_mock=True
            )

        return ComposerReply(kind="unclear", reply=which_part_question(locked), used_mock=True)


class _JSONChatLLMProvider(LLMProvider):
    """Shared JSON-in/JSON-out logic for real chat-completion backends. Subclasses
    only need to implement _chat()."""

    @abstractmethod
    def _chat(self, system_prompt: str, user_prompt: str, json_mode: bool = True) -> str: ...

    def complete(self, system_prompt: str, user_prompt: str, json_mode: bool = True) -> str | None:
        return self._chat(system_prompt, user_prompt, json_mode=json_mode)

    def parse_intent(self, raw_request: str) -> IntentParse:
        raw_json = self._chat(_INTENT_SYSTEM_PROMPT, raw_request)
        data = json.loads(_strip_code_fence(raw_json))

        # Money and head counts come from the deterministic reader whenever it finds them:
        # it reads Indian units ("5L", "2 cr") exactly and prefers the latest correction,
        # where a model can turn "5L" into 5. A model figure under INR 1,000 is treated as
        # a misread and asked about rather than planned on.
        rule_budget, rule_guests = parse_budget(raw_request), parse_guest_count(raw_request)
        question = data.get("clarifying_question")
        if rule_budget is not None:
            data["budget"] = rule_budget
        elif _number(data.get("budget")) is not None and _number(data["budget"]) < 1000:
            data["budget"] = None
            question = None  # the model thought it had a budget; the Orchestrator asks instead
        if rule_guests is not None:
            data["guest_count"] = rule_guests

        missing = [name for name in _REQUIRED_FIELDS if data.get(name) in (None, "")]
        if missing:
            return IntentParse(task_spec=None, missing_fields=missing, clarifying_question=question)

        event_date = _valid_iso_date(data.get("date")) or parse_date(raw_request)
        venue_type = _valid_venue_type(data.get("venue_type")) or parse_venue_type(raw_request)
        guest_count = int(data["guest_count"])
        return IntentParse(
            task_spec=TaskSpec(
                raw_request=raw_request,
                occasion=data["occasion"],
                event_type=event_type_for(data["occasion"]),
                guest_count=guest_count,
                budget=float(data["budget"]),
                city=data.get("city"),
                date=event_date,
                venue_type=venue_type,
                marriage_act=_valid_enum(MarriageAct, data.get("marriage_act")) or parse_marriage_act(raw_request),
                preferences=list(data.get("preferences") or []),
                functions=[
                    main_function(data["occasion"], event_date, venue_type, guest_count, **_merged_facts(data, raw_request))
                ],
            )
        )

    def write_proposal_narrative(self, state: GBAState) -> str:
        from app.money import inr, tidy_rupees

        # Amounts go in already written the Indian way (₹4,05,000) so the model copies them
        # instead of echoing raw floats like 405000.0; anything it still writes another way
        # is rewritten on the way out.
        money_keys = {"unit_cost", "subtotal", "subtotal_low", "subtotal_high", "total_cost", "total_low",
                      "total_high", "budget", "overage", "non_veg_unit_cost"}

        def rupees(value):
            if isinstance(value, dict):
                return {k: (inr(v) if k in money_keys and isinstance(v, (int, float)) else rupees(v)) for k, v in value.items()}
            if isinstance(value, list):
                return [rupees(v) for v in value]
            return value

        payload = {
            "task_spec": rupees(state["task_spec"].model_dump()),
            "proposal": rupees(state["proposal"].model_dump()),
            "negotiation_round": state.get("negotiation_round", 0),
        }
        text = self._chat(_NARRATIVE_SYSTEM_PROMPT, json.dumps(payload, default=str, ensure_ascii=False), json_mode=False)
        return tidy_rupees(text)

    def interpret_picker_message(self, message: str, category: str, options: list[CategoryOption]) -> ComposerReply:
        vendor_data = [
            {
                "name": opt.vendor.name,
                "rating": opt.vendor.rating,
                "tags": opt.vendor.tags,
                "price": opt.vendor.unit_cost,
                "pricing_unit": opt.vendor.pricing_unit,
                "capacity": opt.vendor.capacity,
                **price_evidence(opt.vendor),
            }
            for opt in options
        ]
        user_prompt = f"Category: {category}\nCurrent options: {json.dumps(vendor_data)}\n\nMessage: {message}"
        raw = self._chat(_PICKER_MESSAGE_SYSTEM_PROMPT, user_prompt)
        data = json.loads(_strip_code_fence(raw))
        return ComposerReply(
            kind=data.get("kind") or "unclear",
            reply=data.get("reply"),
            price_direction=data.get("price_direction"),
            preferences=list(data.get("preferences") or []),
        )

    def interpret_revision_message(self, message: str, locked: list[dict]) -> ComposerReply:
        user_prompt = f"Current plan: {json.dumps(locked)}\n\nMessage: {message}"
        raw = self._chat(_REVISION_MESSAGE_SYSTEM_PROMPT, user_prompt)
        data = json.loads(_strip_code_fence(raw))
        return ComposerReply(
            kind=data.get("kind") or "unclear",
            reply=data.get("reply"),
            categories=list(data.get("categories") or []),
            price_direction=data.get("price_direction"),
            preferences=list(data.get("preferences") or []),
        )


def _valid_iso_date(value) -> str | None:
    if not isinstance(value, str):
        return None
    from app.llm.heuristics import event_date_problem

    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        return None
    # A past or implausibly distant date is dropped, as in heuristics.parse_date.
    return None if event_date_problem(parsed) else parsed.isoformat()


def _valid_venue_type(value) -> VenueType | None:
    return _valid_enum(VenueType, value)


def _number(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _valid_enum(enum_cls, value):
    try:
        return enum_cls(value)
    except ValueError:
        return None


_LLM_BOOLEAN_FACTS = ("serves_alcohol", "public_road_procession", "temporary_structure", "generator", "drone", "ticketed")


def _merged_facts(data: dict, raw_request: str) -> dict:
    facts = parse_event_facts(raw_request)
    for fact in _LLM_BOOLEAN_FACTS:
        if isinstance(data.get(fact), bool):
            facts[fact] = data[fact]
    music = [m for m in (_valid_enum(MusicKind, v) for v in data.get("music") or []) if m]
    if music:
        facts["music"] = music
    return facts


def _strip_code_fence(text: str) -> str:
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.lower().startswith("json"):
            text = text[4:]
    return text.strip()


class GeminiUnavailable(RuntimeError):
    pass


class _GeminiBreaker:
    """After Gemini fails, skip it for `cooldown` seconds so the next requests go
    straight to the rule-based fallback instead of each waiting out the same outage."""

    def __init__(self) -> None:
        self.open_until = 0.0

    def is_open(self) -> bool:
        return time.monotonic() < self.open_until

    def trip(self, cooldown: float) -> None:
        self.open_until = time.monotonic() + cooldown

    def reset(self) -> None:
        self.open_until = 0.0


GEMINI_BREAKER = _GeminiBreaker()
# Per-model cooldowns. One model timing out (the large one often does under load) must not
# take the lite models down with it, so only that model is skipped for the cooldown; the
# whole-Gemini breaker above trips only when every model has failed.
_MODEL_COOLDOWN: dict[str, float] = {}
_OVERLOADED = {500, 502, 503, 504}
_KEY_SPECIFIC = {401, 403, 429}


class GeminiProvider(_JSONChatLLMProvider):
    """Every key and model under one time budget (settings.llm_time_budget_seconds).
    A 503 means the model itself is overloaded, so other keys on the same model are
    skipped and the next, lighter model is tried; a 429 (that key's free quota is
    spent) or an auth error moves on to the next key. Nothing here retries on its
    own: the SDK's retries are switched off so the budget is a hard cap."""

    def __init__(self, keys: list[str] | None = None, models: list[str] | None = None,
                 fast_models: list[str] | None = None):
        self._keys = [k for k in (keys or [settings.gemini_api_key]) if k]
        # Writing (the proposal narrative) tries the larger model first; short JSON jobs
        # (reading a request, interpreting a message) try the fast lite models first,
        # which answer in a second or two and are usually up when the large model is busy.
        self._models = models or [settings.gemini_model]
        self._fast_models = fast_models or self._models

    def _call(self, key: str, model: str, prompt: str, timeout_s: float, json_mode: bool = False) -> str:
        from google import genai
        from google.genai import types

        client = genai.Client(
            api_key=key,
            http_options=types.HttpOptions(
                timeout=max(1000, int(timeout_s * 1000)),
                retry_options=types.HttpRetryOptions(attempts=1),
            ),
        )
        config = types.GenerateContentConfig(response_mime_type="application/json") if json_mode else None
        return client.models.generate_content(model=model, contents=prompt, config=config).text

    def complete(self, system_prompt: str, user_prompt: str, json_mode: bool = True) -> str | None:
        # Chat answers are short, so they always try the fast lite models first, even
        # for prose; only the proposal narrative leads with the larger model.
        return self._chat(system_prompt, user_prompt, json_mode=json_mode, fast=True)

    def _chat(self, system_prompt: str, user_prompt: str, json_mode: bool = True, fast: bool | None = None) -> str:
        from google.genai import errors

        if GEMINI_BREAKER.is_open():
            raise GeminiUnavailable("Gemini skipped: it failed recently and is cooling down.")
        prompt = f"{system_prompt}\n\n{user_prompt}"
        deadline = time.monotonic() + settings.llm_time_budget_seconds
        last_error: Exception | None = None
        models = self._fast_models if (json_mode if fast is None else fast) else self._models
        now = time.monotonic()
        usable = [m for m in models if _MODEL_COOLDOWN.get(m, 0.0) <= now] or list(models)
        for index, model in enumerate(usable):
            for key in self._keys:
                remaining = deadline - time.monotonic()
                if remaining < 2:
                    break
                # Leave time for the models after this one: a single attempt gets at most
                # llm_attempt_seconds unless it is the last model in line.
                attempt = remaining if index == len(usable) - 1 else min(remaining, settings.llm_attempt_seconds)
                started = time.monotonic()
                try:
                    text = self._call(key, model, prompt, attempt, json_mode)
                    _MODEL_COOLDOWN.pop(model, None)
                    GEMINI_BREAKER.reset()
                    logger.info("Gemini %s answered in %.1fs", model, time.monotonic() - started)
                    return text
                except errors.APIError as exc:
                    last_error = exc
                    logger.warning("Gemini %s failed with %s after %.1fs: %s", model, exc.code,
                                   time.monotonic() - started, str(exc)[:160])
                    if exc.code in _KEY_SPECIFIC:
                        continue
                    if exc.code in _OVERLOADED:
                        _MODEL_COOLDOWN[model] = time.monotonic() + settings.llm_cooldown_seconds
                        break
                    raise
                except Exception as exc:
                    last_error = exc
                    logger.warning("Gemini %s failed after %.1fs: %s", model, time.monotonic() - started, str(exc)[:160])
                    _MODEL_COOLDOWN[model] = time.monotonic() + settings.llm_cooldown_seconds
                    break
        GEMINI_BREAKER.trip(settings.llm_cooldown_seconds)
        raise GeminiUnavailable(f"Gemini unavailable within {settings.llm_time_budget_seconds:.0f}s: {last_error}")


class _RulesFirstProvider(LLMProvider):
    """Short requests that the rule-based parser reads completely (occasion, guests,
    budget and city all found) skip the LLM entirely; everything else goes to it."""

    def __init__(self, inner: LLMProvider):
        self._inner = inner

    def parse_intent(self, raw_request: str) -> IntentParse:
        if settings.llm_rules_first and len(raw_request.split()) <= settings.llm_rules_first_max_words:
            task_spec, missing = parse_task_spec_or_missing(raw_request)
            if task_spec is not None and not missing and task_spec.city:
                return IntentParse(task_spec=task_spec, missing_fields=[], used_mock=False)
        return self._inner.parse_intent(raw_request)

    def write_proposal_narrative(self, state: GBAState) -> str:
        return self._inner.write_proposal_narrative(state)

    def interpret_picker_message(self, message: str, category: str, options: list[CategoryOption]) -> ComposerReply:
        return self._inner.interpret_picker_message(message, category, options)

    def interpret_revision_message(self, message: str, locked: list[dict]) -> ComposerReply:
        return self._inner.interpret_revision_message(message, locked)

    def complete(self, system_prompt: str, user_prompt: str, json_mode: bool = True) -> str | None:
        return self._inner.complete(system_prompt, user_prompt, json_mode)


class OpenAICompatProvider(_JSONChatLLMProvider):
    """Groq and OpenRouter both expose OpenAI-compatible chat endpoints, so one
    implementation covers both — just different base_url/api_key/model."""

    def __init__(self, base_url: str, api_key: str, model: str):
        from openai import OpenAI

        self._client = OpenAI(base_url=base_url, api_key=api_key)
        self._model = model

    def _chat(self, system_prompt: str, user_prompt: str, json_mode: bool = True) -> str:
        completion = self._client.chat.completions.create(
            model=self._model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        )
        return completion.choices[0].message.content


class _FallbackWrappedProvider(LLMProvider):
    """Wraps a real provider; on any error, transparently falls back to another
    provider (Mock by default) so a misconfigured/unreachable/rate-limited LLM never
    breaks the pipeline. The fallback can itself be a _FallbackWrappedProvider, which
    is how a second API key gets chained in — see get_llm_provider()'s "gemini"
    branch: primary key -> secondary key -> Mock, each hop triggered by any error
    from the one before it (not rate-limit-specific detection, the same catch-all
    that already existed for a single key)."""

    def __init__(self, primary: LLMProvider, fallback: LLMProvider | None = None):
        self._primary = primary
        self._fallback = fallback or MockLLMProvider()

    def parse_intent(self, raw_request: str) -> IntentParse:
        try:
            return self._primary.parse_intent(raw_request)
        except Exception:
            logger.exception(
                "LLM provider %s failed on parse_intent; falling back to %s.",
                type(self._primary).__name__,
                type(self._fallback).__name__,
            )
            return self._fallback.parse_intent(raw_request)

    def write_proposal_narrative(self, state: GBAState) -> str:
        try:
            return self._primary.write_proposal_narrative(state)
        except Exception:
            logger.exception(
                "LLM provider %s failed on write_proposal_narrative; falling back to %s.",
                type(self._primary).__name__,
                type(self._fallback).__name__,
            )
            return self._fallback.write_proposal_narrative(state)

    def interpret_picker_message(self, message: str, category: str, options: list[CategoryOption]) -> ComposerReply:
        try:
            return self._primary.interpret_picker_message(message, category, options)
        except Exception:
            logger.exception(
                "LLM provider %s failed on interpret_picker_message; falling back to %s.",
                type(self._primary).__name__,
                type(self._fallback).__name__,
            )
            return self._fallback.interpret_picker_message(message, category, options)

    def interpret_revision_message(self, message: str, locked: list[dict]) -> ComposerReply:
        try:
            return self._primary.interpret_revision_message(message, locked)
        except Exception:
            logger.exception(
                "LLM provider %s failed on interpret_revision_message; falling back to %s.",
                type(self._primary).__name__,
                type(self._fallback).__name__,
            )
            return self._fallback.interpret_revision_message(message, locked)

    def complete(self, system_prompt: str, user_prompt: str, json_mode: bool = True) -> str | None:
        try:
            return self._primary.complete(system_prompt, user_prompt, json_mode)
        except Exception:
            logger.warning("LLM provider %s failed on complete; trying %s.", type(self._primary).__name__,
                           type(self._fallback).__name__)
            return self._fallback.complete(system_prompt, user_prompt, json_mode)


def get_llm_provider() -> LLMProvider:
    provider = settings.llm_provider.lower()

    if provider == "mock":
        return MockLLMProvider()

    if provider == "gemini":
        fallback_keys = [k.strip() for k in settings.gemini_api_key_fallbacks.split(",") if k.strip()]
        fallback_models = [m.strip() for m in settings.gemini_fallback_models.split(",") if m.strip()]
        fast_models = [m.strip() for m in settings.gemini_fast_models.split(",") if m.strip()]
        gemini = GeminiProvider(
            keys=[settings.gemini_api_key, *fallback_keys],
            models=[settings.gemini_model, *fallback_models],
            fast_models=[*fast_models, settings.gemini_model],
        )
        return _RulesFirstProvider(_FallbackWrappedProvider(gemini))

    if provider == "groq":
        return _FallbackWrappedProvider(
            OpenAICompatProvider(
                base_url="https://api.groq.com/openai/v1",
                api_key=settings.groq_api_key,
                model=settings.groq_model,
            )
        )

    if provider == "openrouter":
        return _FallbackWrappedProvider(
            OpenAICompatProvider(
                base_url="https://openrouter.ai/api/v1",
                api_key=settings.openrouter_api_key,
                model=settings.openrouter_model,
            )
        )

    raise ValueError(f"Unknown LLM_PROVIDER: {settings.llm_provider!r}")
