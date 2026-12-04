"""Outside catering at a venue whose listed price includes food.

A banquet's per-plate price covers the hall and the food together, so GEP does not buy
catering separately (logistics._remaining_categories). When the client wants their own
caterer, GEP first reads the venue's own page for its catering policy. If outside
catering is allowed, the venue is re-planned as hall only and catering is reopened for
the client to pick. The venue's hall-only price is not published (its listed price
includes food), so the hall is planned at the cited hall-hire range for public halls,
labelled as a range; Financial then checks the whole plan as usual."""

import json
import re

from app.models.schemas import ProposalLineItem, VendorCategory
from app.qa.models import Answer, AnswerAction
from app.qa.vendor_pages import page_text

WANTS_OUTSIDE = re.compile(
    r"\b(outside|external|own|separate|different|another|third[- ]party)\s+(catering|caterers?|food)\b|"
    r"\bbring (our|my) (own )?(caterer|food)\b|"
    r"\b(don'?t|do not|not|no)\s+(use|want|need)?\s*(the\s+)?(venue'?s?|in-?house|their)\s+(food|catering)\b",
    re.I)
FORCE = re.compile(r"\banyway\b|\beven if\b|\bregardless\b", re.I)
ALLOWED = re.compile(r"outside catering (is )?(allowed|permitted)|outside caterers? (are )?(allowed|permitted)|"
                     r"external catering (is )?(allowed|permitted)|in-?house\s*(&|and)\s*outside catering allowed", re.I)
NOT_ALLOWED = re.compile(r"outside catering (is )?not (allowed|permitted)|outside caterers? (are )?not (allowed|permitted)|"
                         r"no outside catering|only in-?house catering|in-?house catering only", re.I)


def wants_outside_catering(message: str) -> bool:
    return bool(WANTS_OUTSIDE.search(message))


def _venue_line(state) -> ProposalLineItem | None:
    proposal = state.get("proposal")
    for li in proposal.line_items if proposal else []:
        if li.is_vendor and li.category == VendorCategory.VENUE:
            return li
    return None


def policy(url: str) -> tuple[str, str | None, str | None]:
    """("allowed" | "not_allowed" | "unknown", the page's own words, checked_on)."""
    text, checked = page_text(url or "")
    if not text:
        return "unknown", None, None
    for pattern, verdict in ((NOT_ALLOWED, "not_allowed"), (ALLOWED, "allowed")):
        m = pattern.search(text)
        if m:
            start = max(0, m.start() - 60)
            return verdict, text[start:m.end() + 40].strip(), checked
    try:
        from app.llm.provider import get_llm_provider

        raw = get_llm_provider().complete(
            'From this venue page, does the venue allow outside caterers? Reply as JSON: {"verdict": "allowed" | '
            '"not_allowed" | "unknown", "quote": the exact words that say so, or ""}',
            text[:6000], json_mode=True)
        data = json.loads(re.sub(r"^```(?:json)?|```$", "", (raw or "").strip()).strip() or "{}")
        verdict = data.get("verdict") if data.get("verdict") in ("allowed", "not_allowed") else "unknown"
        return verdict, data.get("quote") or None, checked
    except Exception:
        return "unknown", None, checked


def hall_only(line: ProposalLineItem, state) -> ProposalLineItem:
    from app.data.places import resolve_place
    from app.data.vendor_service import price_ranges

    spec = state["task_spec"]
    place = resolve_place(spec.city) if spec.city else None
    ranges = price_ranges()
    rng = ranges.get(f"{place.tier if place else 3}:venue_hire") or ranges["*:venue_hire"]
    low, high = float(rng["low"]), float(rng["high"])
    mid = round((low + high) / 2 / 1000) * 1000
    return line.model_copy(update={
        "unit_cost": mid, "pricing_unit": "flat", "quantity": 1, "subtotal": mid, "price_basis": "range",
        "subtotal_low": low, "subtotal_high": high, "includes_catering": False,
        "price_note": "hall only, with outside catering; the venue's listed price includes food and its hall-only "
                      "price is not published, so this is the range for hall hire",
    })


def apply(state):
    """The plan with the venue as hall only and catering reopened for the client to pick."""
    from app.agents.logistics import with_running_total
    from app.models.schemas import PlanStatus

    proposal = state["proposal"]
    items = [hall_only(li, state) if li.is_vendor and li.category == VendorCategory.VENUE else li
             for li in proposal.line_items]
    skipped = [c for c in state.get("skipped_categories", []) if c != VendorCategory.CATERING.value]
    return {
        **state,
        "proposal": with_running_total(proposal.model_copy(update={"line_items": items})),
        "skipped_categories": skipped,
        "status": PlanStatus.NEGOTIATING,
        "choosing_category": None,
        "category_options": None,
        "interaction_count": 0,
    }


def handle(message: str, state, can_change: bool):
    """(new_state, None) when the plan changes and should stream on; (state, Answer) when
    the answer is to stay put (not allowed, policy unclear, or no venue chosen yet)."""
    line = _venue_line(state)

    def answer(text, actions=None, url=None, checked=None):
        return state, Answer(question=message, group="vendor", agent="logistics", source_kind="vendor_page" if url else "plan",
                             source_url=url, checked_on=checked, text=text, actions=actions or [])

    if line is None:
        return answer("Pick the venue first. Then I'll check its own page to see whether it allows outside caterers.")
    if not line.includes_catering:
        return answer(f"{line.vendor_name} is already planned without food, so catering is chosen separately.")
    if not can_change:
        return answer("This plan is finalized, so it can't change now. Start a new event, or ask the venue directly "
                      f"whether {line.vendor_name} allows outside catering.")
    verdict, quote, checked = policy(line.price_source_url)
    url = line.price_source_url
    if verdict == "not_allowed":
        return answer(f"{line.vendor_name}'s own page says outside catering is not allowed"
                      + (f": “{quote}”." if quote else ".") + " To use your own caterer, pick a different venue.",
                      [AnswerAction(kind="change_category", label="Choose a different venue", category="venue")], url, checked)
    if verdict == "unknown" and not FORCE.search(message):
        return answer(f"{line.vendor_name}'s page doesn't say whether outside caterers are allowed. Confirm with the "
                      "venue first; if they agree, I'll plan the hall without food and you can pick a caterer.",
                      [AnswerAction(kind="message", label="They allow it, plan outside catering",
                                    message="Plan outside catering anyway")], url, checked)
    return apply(state), None
