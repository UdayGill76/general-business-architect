"""In-memory plan store + the entry points that drive the graph: create (new
request), answer a clarifying question, pick/skip/reroll a category, and revise a
category after approval (directly via the "Change" button, or via a free-text
message — see prepare_change_category / prepare_revise_message / prepare_picker_
message). Plans live in memory and every write is also saved, encrypted, to
SQLite (app/plan_persistence.py) so they survive a restart. No concurrency control —
sufficient for a single-process demo.
"""

import uuid
from typing import Iterator

from app.config import settings
from app.graph.workflow import choose_graph, creation_graph
from app.models.schemas import HistoryEvent, PlanStatus, VendorCategory
from app.models.state import GBAState

from app.plan_persistence import PersistentPlans

_PLANS: PersistentPlans = PersistentPlans()


def _provided_in(raw_request: str) -> dict:
    from app.planning.provided import detect

    return detect(raw_request)


def _kind_of(raw_request: str) -> str:
    from app.planning.templates import event_kind_for

    return event_kind_for(raw_request).value


def load_saved_plans() -> int:
    return _PLANS.load()


class PlanNotFoundError(Exception):
    pass


class InvalidPlanStateError(Exception):
    pass


def create_plan(request_text: str) -> GBAState:
    request_id = str(uuid.uuid4())
    initial_state: GBAState = {
        "request_id": request_id,
        "raw_request": request_text,
        "negotiation_round": 0,
        "max_negotiation_rounds": settings.max_negotiation_rounds,
        "tried_vendor_ids": {},
        "skipped_categories": [],
        "interaction_count": 0,
        "status": PlanStatus.DRAFTING,
        "history": [],
    }
    result = creation_graph.invoke(initial_state)
    _PLANS[request_id] = result
    return result


def create_plan_stream(request_text: str) -> Iterator[GBAState]:
    """Same as create_plan, but yields the state after every graph step (LangGraph's
    stream_mode="values" gives the full accumulated state each time, not a diff) so a
    caller can show real per-agent progress instead of guessing at it client-side.
    Kept separate from create_plan rather than having one call the other, so the
    existing blocking path can't be affected by this addition."""
    request_id = str(uuid.uuid4())
    initial_state: GBAState = {
        "request_id": request_id,
        "raw_request": request_text,
        "negotiation_round": 0,
        "max_negotiation_rounds": settings.max_negotiation_rounds,
        "tried_vendor_ids": {},
        "skipped_categories": [],
        "interaction_count": 0,
        "status": PlanStatus.DRAFTING,
        "history": [],
    }
    _PLANS[request_id] = initial_state
    for state in creation_graph.stream(initial_state, stream_mode="values"):
        _PLANS[request_id] = state
        yield state


def get_plan(request_id: str) -> GBAState:
    if request_id not in _PLANS:
        raise PlanNotFoundError(request_id)
    return _PLANS[request_id]


def list_plans() -> list[GBAState]:
    return list(_PLANS.values())


def approve_plan(request_id: str) -> GBAState:
    from app.agents.documentation import finalize

    state = get_plan(request_id)
    if state["status"] != PlanStatus.AWAITING_APPROVAL:
        raise InvalidPlanStateError(f"Plan {request_id} is not awaiting approval (status={state['status']}).")

    update = finalize(state)
    new_state: GBAState = {**state, **update}
    _PLANS[request_id] = new_state
    return generate_documents(request_id)


def _reopen_categories_from_state(
    state: GBAState, category_names: list[str], price_direction: str | None, extra_preferences: list[str]
) -> GBAState:
    """The shared "reopen exactly these categories, leave everything else untouched"
    primitive — used both by a post-approval revision (any subset of categories) and
    by the "Change" button (always a single category). Removes each named category's
    locked line item (or un-skips it, if it had been voluntarily dropped earlier) and
    nothing else; offer_next_category already offers whatever's not in line_items and
    not in skipped_categories, so trimming just these from both sets is the entire
    mechanism — no separate "reopen" logic needed in logistics.py itself. Each
    reopened category's tried_vendor_ids is reset to just the vendor it's replacing
    (so that one specific option doesn't get re-offered) rather than the full history
    of everything ever tried during the original build."""
    from app.agents.logistics import with_running_total

    task_spec = state["task_spec"]
    categories = set(category_names)

    merged_prefs = list(dict.fromkeys(task_spec.preferences + extra_preferences))
    updated_task_spec = task_spec.model_copy(update={"preferences": merged_prefs})

    from app.planning.slots import Slot, matches, slot_of

    proposal = state["proposal"]
    reopened_tried: dict[str, list[str]] = {c: [] for c in categories}
    kept_items = []
    for li in proposal.line_items:
        key = slot_of(li, task_spec).key if li.is_vendor else None
        if key and matches(key, categories):
            reopened_tried[key] = [li.vendor_id]  # don't re-offer the one just replaced
        else:
            kept_items.append(li)
    new_proposal = with_running_total(proposal.model_copy(update={"line_items": kept_items}))

    skipped = [c for c in state.get("skipped_categories", []) if not matches(c, categories)]
    # A changed stop is a fresh choice: stop reusing the earlier "every function" pick there.
    standing = {c: v for c, v in (state.get("standing_picks") or {}).items() if c not in categories
                and not any(Slot.parse(k).category.value == c for k in categories if "@" in k)}
    tried = state.get("tried_vendor_ids", {})

    return {
        **state,
        "task_spec": updated_task_spec,
        "proposal": new_proposal,
        "skipped_categories": skipped,
        "standing_picks": standing,
        "tried_vendor_ids": {**tried, **reopened_tried},
        "status": PlanStatus.NEGOTIATING,
        "choosing_category": None,
        "category_options": None,
        "price_bias": price_direction,
        # A revision is a fresh round of picking, not a continuation of the interaction
        # cap the original build session already used up — matches the previous
        # full-reopen behavior this replaces.
        "interaction_count": 0,
    }


def prepare_change_category(request_id: str, category: str) -> GBAState:
    """Reopens exactly one category directly — the awaiting-approval screen's
    per-line-item "Change" button. No LLM call, no classification: the button
    already knows unambiguously which category it means, so this is the zero-
    ambiguity counterpart to prepare_revise_message's "change" branch."""
    state = get_plan(request_id)
    if state["status"] != PlanStatus.AWAITING_APPROVAL:
        raise InvalidPlanStateError(f"Plan {request_id} is not awaiting approval (status={state['status']}).")

    from app.planning.slots import slot_of

    spec = state["task_spec"]
    vendor_items = [li for li in state["proposal"].line_items if li.is_vendor]
    # The Change button sends a stop's key ("decor@sangeet"); a bare category still works.
    locked = {slot_of(li, spec).key for li in vendor_items} | {li.category.value for li in vendor_items}
    skipped = set(state.get("skipped_categories", []))
    if category not in locked and category not in skipped:
        raise InvalidPlanStateError(f"{category!r} isn't part of this plan.")

    history = state.get("history", []) + [HistoryEvent(round=0, actor="user", message=f"Asked to change {category}.")]
    resumed_state = _reopen_categories_from_state({**state, "history": history}, [category], None, [])
    _PLANS[request_id] = resumed_state
    return resumed_state


def _locked_vendor_facts(state: GBAState) -> list[dict]:
    """Rebuilds a fact sheet (rating/tags/price/capacity) for every currently locked
    line item, by looking the full Vendor back up from the catalog — ProposalLineItem
    only carries id/name/cost, not enough to ground a Q&A answer about it."""
    from app.data.vendor_service import get_vendor_by_id
    from app.llm.descriptions import describe_vendor

    proposal = state.get("proposal")
    if not proposal:
        return []
    facts = []
    for li in proposal.line_items:
        if not li.is_vendor:
            continue
        vendor = get_vendor_by_id(li.vendor_id)
        description = (
            describe_vendor(vendor, state["task_spec"].currency)
            if vendor
            else f"{state['task_spec'].currency} {li.subtotal:,.0f}"
        )
        facts.append({"category": li.category.value, "vendor_name": li.vendor_name, "facts": description})
    return facts


def _ready_to_approve(state: GBAState, message: str):
    """The person accepted the plan as it is ("looks good, proceed"). Nothing changes
    and nothing is approved yet: the reply restates the total and offers the Approve
    button, so approval stays an explicit click (the HITL checkpoint)."""
    from app.money import inr
    from app.qa.models import Answer, AnswerAction, AnswerRow

    proposal = state["proposal"]
    budget = proposal.budget or state["task_spec"].budget
    left = budget - proposal.total_cost
    answer = Answer(
        question=message,
        group="plan",
        agent="financial",
        text=("Nothing to change, then. The plan is within your budget. Approve it and the Documentation agent "
              "writes the proposal, the permit pack and the other documents. Until then you can still ask a "
              "question or change a stop."),
        source_kind="plan",
        rows=[
            AnswerRow(label="Plan total", value=inr(proposal.total_cost)),
            AnswerRow(label="Your budget", value=inr(budget)),
            AnswerRow(label="Left over", value=inr(left)),
        ],
        actions=[AnswerAction(kind="approve", label="Approve the plan")],
    )
    history = state.get("history", []) + [HistoryEvent(round=0, actor="user", message=message)]
    new_state: GBAState = {**state, "history": history}
    _PLANS[state["request_id"]] = new_state
    return new_state, answer


def _answer(state: GBAState, message: str):
    """A question answered by the question system (app/qa), recorded in the plan's
    history; the plan itself is unchanged."""
    from app.qa.answer import answer_question

    answer = answer_question(message, state)
    # Only the question is recorded: an answer is not a planning step, and recording it
    # under an agent would light that agent's station on the network diagram.
    history = state.get("history", []) + [HistoryEvent(round=0, actor="user", message=message)]
    new_state: GBAState = {**state, "history": history}
    _PLANS[state["request_id"]] = new_state
    return new_state, answer


def _outside_catering(state: GBAState, message: str, can_change: bool):
    """The client wants their own caterer instead of the venue's food (app/qa/catering.py).
    Returns (state, None) when the plan changed and should stream on to the caterer
    choice, or (state, Answer) when it stays as it is."""
    from app.qa import catering

    new_state, answer = catering.handle(message, state, can_change)
    history = state.get("history", []) + [HistoryEvent(round=0, actor="user", message=message)]
    if answer is not None:
        new_state = {**state, "history": history}
        _PLANS[state["request_id"]] = new_state
        return new_state, answer
    venue = next((li for li in new_state["proposal"].line_items if li.is_vendor and li.category.value == "venue"), None)
    history = history + [HistoryEvent(round=0, actor="logistics", message=(
        f"{venue.vendor_name if venue else 'The venue'}'s page allows outside catering, so it is now planned as hall "
        "only (at the hall-hire range, since its hall-only price is not published) and catering is open to choose."))]
    new_state = {**new_state, "history": history}
    _PLANS[state["request_id"]] = new_state
    return new_state, None


def _mark_provided(state: GBAState, message: str, found: dict):
    """The client says they already have a service, or don't want it ("we have our own
    photographer", "no need for decor"): that stop is skipped, any vendor already picked
    for it is dropped, and planning carries on with what's left."""
    from app.agents.logistics import with_running_total
    from app.planning.provided import NOT_NEEDED

    spec = state["task_spec"]
    new_spec = spec.model_copy(update={"provided": {**spec.provided, **found}})
    proposal = state.get("proposal")
    if proposal is not None:
        items = [li for li in proposal.line_items if not (li.is_vendor and li.category.value in found)]
        proposal = with_running_total(proposal.model_copy(update={"line_items": items}))
    noted = ", ".join(f"{c.replace('_', ' ')} ({'not needed' if n == NOT_NEEDED else n})" for c, n in found.items())
    history = state.get("history", []) + [
        HistoryEvent(round=0, actor="user", message=message),
        HistoryEvent(round=0, actor="logistics", message=f"Noted: {noted}. Skipping {'it' if len(found) == 1 else 'them'}."),
    ]
    new_state: GBAState = {
        **state, "task_spec": new_spec, "proposal": proposal, "history": history,
        "status": PlanStatus.NEGOTIATING, "choosing_category": None, "category_options": None,
        "interaction_count": 0,
    }
    _PLANS[state["request_id"]] = new_state
    return new_state, None


def ask(request_id: str, message: str):
    """A question at any point after the event is understood, including after approval."""
    state = get_plan(request_id)
    if state.get("task_spec") is None:
        raise InvalidPlanStateError("Describe the event first, then ask about it.")
    from app.qa.catering import wants_outside_catering
    from app.qa.router import looks_like_question

    if wants_outside_catering(message) and not looks_like_question(message):
        return _outside_catering(state, message, can_change=False)
    return _answer(state, message)


def prepare_revise_message(request_id: str, message: str) -> tuple[GBAState, str | None]:
    """Interprets a free-text message typed on the awaiting-approval screen.
    Returns (state, reply): reply is None when the message was a change request and
    `state` is ready to stream through choose_graph (offer_category re-entry for
    whichever categories were identified) — same as prepare_change_category's
    result. reply is set when it was a question or genuinely unclear what to change;
    `state` in that case is the SAME plan, unchanged except for the exchange being
    recorded in history, and the caller should NOT stream it — it's a direct reply,
    not a state transition."""
    from app.llm.provider import get_llm_provider

    state = get_plan(request_id)
    if state["status"] != PlanStatus.AWAITING_APPROVAL:
        raise InvalidPlanStateError(f"Plan {request_id} is not awaiting approval (status={state['status']}).")

    from app.planning.proceed import wants_to_proceed

    if wants_to_proceed(message):
        return _ready_to_approve(state, message)

    from app.qa.catering import wants_outside_catering
    from app.qa.router import looks_like_question

    if wants_outside_catering(message) and not looks_like_question(message):
        return _outside_catering(state, message, can_change=True)
    from app.planning.provided import detect as detect_provided

    found = detect_provided(message) if not looks_like_question(message) else {}
    if found:
        return _mark_provided(state, message, found)
    if looks_like_question(message):
        return _answer(state, message)
    result = get_llm_provider().interpret_revision_message(message, _locked_vendor_facts(state))
    if result.kind == "question":
        return _answer(state, message)
    history = state.get("history", []) + [HistoryEvent(round=0, actor="user", message=message)]

    if result.kind == "change":
        reopened_state = _reopen_categories_from_state(
            {**state, "history": history}, result.categories, result.price_direction, result.preferences
        )
        reopened_state["used_mock_llm"] = result.used_mock
        _PLANS[request_id] = reopened_state
        return reopened_state, None

    history = history + [HistoryEvent(round=0, actor="logistics", message=result.reply or "")]
    new_state: GBAState = {**state, "history": history, "used_mock_llm": result.used_mock}
    _PLANS[request_id] = new_state
    return new_state, result.reply


def prepare_continue_clarification(request_id: str, reply_text: str) -> GBAState:
    """The validating, state-building half of answering a clarifying question — same
    split-for-streaming reason as prepare_change_category. Unlike a category reopen
    (which re-enters straight at the picker, since the task_spec is already known),
    this re-enters at Orchestrator: the reply gets appended to the accumulated raw_request
    and re-parsed from scratch, so Orchestrator can decide whether it now has enough
    (and if not, ask again, naturally narrowed to whatever's still missing) rather
    than this module trying to track which fields are filled."""
    state = get_plan(request_id)
    if state["status"] != PlanStatus.NEEDS_CLARIFICATION:
        raise InvalidPlanStateError(f"Plan {request_id} is not awaiting clarification (status={state['status']}).")

    combined_request = f"{state.get('raw_request', '')}\n{reply_text}"
    history = state.get("history", []) + [HistoryEvent(round=0, actor="user", message=reply_text)]

    resumed_state: GBAState = {
        **state,
        "raw_request": combined_request,
        "status": PlanStatus.DRAFTING,
        "clarifying_question": None,
        "history": history,
    }
    _PLANS[request_id] = resumed_state
    return resumed_state


def prepare_retry_after_failure(request_id: str, message: str) -> GBAState:
    """A message sent after the plan stopped (NEGOTIATION_FAILED), such as a corrected
    budget ("i said 5L not 5") or a dropped requirement. It continues the same
    conversation instead of starting a blank request: the message is appended to
    everything said so far and the Orchestrator re-reads the whole of it (the latest
    figure wins, see heuristics.parse_budget), while event-detail answers already given
    are carried over (orchestrator.with_earlier_details) so they are not asked again.
    Vendor picks are cleared, since a different budget changes which options fit."""
    state = get_plan(request_id)
    if state["status"] != PlanStatus.NEGOTIATION_FAILED:
        raise InvalidPlanStateError(f"Plan {request_id} has not stopped (status={state['status']}).")
    previous = state.get("task_spec")
    earlier_text = previous.raw_request if previous else state.get("raw_request", "")
    history = state.get("history", []) + [HistoryEvent(round=0, actor="user", message=message)]
    resumed: GBAState = {
        **state,
        "raw_request": f"{earlier_text}\n{message}",
        "previous_task_spec": previous,
        "tried_vendor_ids": {},
        "skipped_categories": [],
        "interaction_count": 0,
        "negotiation_round": 0,
        "choosing_category": None,
        "category_options": None,
        "failure_reason": None,
        "financial_feedback": None,
        "status": PlanStatus.DRAFTING,
        "history": history,
    }
    resumed.pop("proposal", None)  # a fresh one is built from the re-read request
    _PLANS[request_id] = resumed
    return resumed


def stream_continued_graph(request_id: str, resumed_state: GBAState) -> Iterator[GBAState]:
    """Pure streaming half: re-runs creation_graph (starts at Orchestrator again) from
    the state prepare_continue_clarification built."""
    for state in creation_graph.stream(resumed_state, stream_mode="values"):
        _PLANS[request_id] = state
        yield state


def suggest_budget(request_id: str) -> GBAState:
    """Computes a starting-budget estimate for someone who hasn't decided on one —
    only callable while occasion/guest_count are already known and budget is the
    (or a) missing field; the frontend gates the "suggest one for me" affordance on
    exactly that (missing_fields includes "budget" but not "guest_count"). Doesn't
    touch task_spec or re-enter the graph: the estimate is only a proposal shown for
    confirmation (see adjust_budget_suggestion), never silently adopted."""
    from app.agents.logistics import estimate_starting_budget
    from app.llm.heuristics import parse_city, parse_guest_count

    state = get_plan(request_id)
    if state["status"] != PlanStatus.NEEDS_CLARIFICATION:
        raise InvalidPlanStateError(f"Plan {request_id} is not awaiting clarification (status={state['status']}).")

    raw_request = state.get("raw_request", "")
    guest_count = parse_guest_count(raw_request)
    if guest_count is None:
        raise InvalidPlanStateError("Need a guest count before a budget can be estimated.")

    amount = estimate_starting_budget(guest_count, parse_city(raw_request), tier="mid", event_kind=_kind_of(raw_request),
                                      provided=_provided_in(raw_request))
    history = state.get("history", []) + [
        HistoryEvent(
            round=0,
            actor="logistics",
            message=f"Estimated a starting budget of INR {amount:,.0f} for {guest_count} guests, based on typical costs.",
        )
    ]
    new_state: GBAState = {**state, "budget_suggestion": amount, "budget_suggestion_tier": "mid", "history": history}
    _PLANS[request_id] = new_state
    return new_state


def adjust_budget_suggestion(request_id: str, direction: str) -> GBAState:
    """Re-estimates one tier up or down from the current suggestion — only callable
    after suggest_budget has run at least once."""
    from app.agents.logistics import estimate_starting_budget, shift_tier
    from app.llm.heuristics import parse_city, parse_guest_count

    state = get_plan(request_id)
    if state["status"] != PlanStatus.NEEDS_CLARIFICATION or not state.get("budget_suggestion_tier"):
        raise InvalidPlanStateError(f"Plan {request_id} has no active budget suggestion to adjust.")

    raw_request = state.get("raw_request", "")
    guest_count = parse_guest_count(raw_request)
    if guest_count is None:
        raise InvalidPlanStateError("Need a guest count before a budget can be estimated.")

    new_tier = shift_tier(state["budget_suggestion_tier"], direction)
    amount = estimate_starting_budget(guest_count, parse_city(raw_request), tier=new_tier, event_kind=_kind_of(raw_request),
                                      provided=_provided_in(raw_request))
    history = state.get("history", []) + [
        HistoryEvent(round=0, actor="logistics", message=f"Adjusted the estimate to INR {amount:,.0f} ({new_tier} tier).")
    ]
    new_state: GBAState = {**state, "budget_suggestion": amount, "budget_suggestion_tier": new_tier, "history": history}
    _PLANS[request_id] = new_state
    return new_state


def prepare_choose_vendor(request_id: str, category: str, vendor_id: str, apply_to_all: bool = False) -> GBAState:
    """The validating, state-building half of picking a category's vendor — same
    split-for-streaming reason as prepare_change_category/prepare_continue_clarification.
    Locks the chosen vendor into proposal.line_items, then hands off to choose_graph
    (entry point: offer_category) to offer the next category or, once everything's
    settled, run Financial's final check."""
    from app.agents.logistics import line_item_for, with_running_total

    state = get_plan(request_id)
    if state["status"] != PlanStatus.CHOOSING_VENDOR:
        raise InvalidPlanStateError(f"Plan {request_id} is not awaiting a vendor choice (status={state['status']}).")
    if state.get("choosing_category") != category:
        raise InvalidPlanStateError(
            f"Plan {request_id} is currently choosing {state.get('choosing_category')!r}, not {category!r}."
        )

    options = state.get("category_options") or []
    chosen = next((opt for opt in options if opt.vendor.id == vendor_id), None)
    if chosen is None:
        raise InvalidPlanStateError(f"{vendor_id!r} is not one of the offered options for {category}.")

    task_spec = state["task_spec"]
    proposal = state["proposal"]
    from app.planning.slots import Slot

    slot = Slot.parse(category)
    new_line_items = [*proposal.line_items, line_item_for(chosen.vendor, task_spec, slot)]
    new_proposal = with_running_total(proposal.model_copy(update={"line_items": new_line_items}))

    history = state.get("history", []) + [
        HistoryEvent(round=0, actor="user", message=f"Chose {chosen.vendor.name} for {category}.")
    ]
    standing = dict(state.get("standing_picks") or {})
    if apply_to_all and slot.function_id:
        # Booked at each later function when its turn comes (logistics.offer_next_category),
        # not now: by then that function's venue may already include food, and the reserve
        # check runs with everything picked in between.
        standing[slot.category.value] = chosen.vendor.id
        history = history + [HistoryEvent(round=0, actor="logistics", message=(
            f"Will use {chosen.vendor.name} for the other functions too, wherever it still fits."))]

    resumed_state: GBAState = {
        **state,
        "proposal": new_proposal,
        "standing_picks": standing,
        "status": PlanStatus.NEGOTIATING,
        "choosing_category": None,
        "category_options": None,
        "interaction_count": state.get("interaction_count", 0) + 1,
        "history": history,
    }
    _PLANS[request_id] = resumed_state
    return resumed_state


def prepare_skip_category(request_id: str, category: str) -> GBAState:
    """Same validate-then-build split as prepare_choose_vendor, for voluntarily
    skipping the category currently being offered (only allowed when it isn't
    essential for this event kind — see app/planning/templates.py)."""
    state = get_plan(request_id)
    if state["status"] != PlanStatus.CHOOSING_VENDOR:
        raise InvalidPlanStateError(f"Plan {request_id} is not awaiting a vendor choice (status={state['status']}).")
    if state.get("choosing_category") != category:
        raise InvalidPlanStateError(
            f"Plan {request_id} is currently choosing {state.get('choosing_category')!r}, not {category!r}."
        )

    from app.planning.templates import essential_for

    from app.planning.slots import Slot

    if Slot.parse(category).category in essential_for(state["task_spec"].event_kind):
        raise InvalidPlanStateError(f"{category} is required and can't be skipped.")

    history = state.get("history", []) + [HistoryEvent(round=0, actor="user", message=f"Skipped {category}.")]
    resumed_state: GBAState = {
        **state,
        "status": PlanStatus.NEGOTIATING,
        "choosing_category": None,
        "category_options": None,
        "skipped_categories": state.get("skipped_categories", []) + [category],
        "interaction_count": state.get("interaction_count", 0) + 1,
        "history": history,
    }
    _PLANS[request_id] = resumed_state
    return resumed_state


def _reroll_current_category(state: GBAState, price_direction: str | None, extra_preferences: list[str]) -> GBAState:
    """The mid-picker half of "show me different options" — re-offers the SAME
    category currently on screen, excluding the options already shown (folded into
    tried_vendor_ids, additive rather than reset — earlier reopens/rerolls in this
    same category still stay excluded too) and optionally steered by a price
    direction or extra preference tags. Never touches any other category."""
    task_spec = state["task_spec"]
    category = state["choosing_category"]
    shown_ids = [opt.vendor.id for opt in (state.get("category_options") or [])]
    tried = state.get("tried_vendor_ids", {})
    new_tried = {**tried, category: [*tried.get(category, []), *shown_ids]}

    merged_prefs = list(dict.fromkeys(task_spec.preferences + extra_preferences))
    updated_task_spec = task_spec.model_copy(update={"preferences": merged_prefs})

    return {
        **state,
        "task_spec": updated_task_spec,
        "tried_vendor_ids": new_tried,
        "status": PlanStatus.NEGOTIATING,
        "choosing_category": None,
        "category_options": None,
        "price_bias": price_direction,
        # A reroll is a real interaction, same as a pick or skip — counts toward
        # the same bound so "show me different options" can't be spammed forever.
        "interaction_count": state.get("interaction_count", 0) + 1,
    }


def prepare_report_closed(request_id: str, vendor_id: str) -> GBAState:
    """The user found that an offered vendor has shut down. Records the closure
    (app/data/closed_vendors.py) so it is never offered again, in any plan or city,
    and re-offers the same category without it. Unlike "show me different options",
    the other options on screen stay eligible, and this does not count toward the
    interaction cap, since the user did nothing wrong."""
    from app.data.closed_vendors import report_closed

    state = get_plan(request_id)
    if state["status"] != PlanStatus.CHOOSING_VENDOR:
        raise InvalidPlanStateError(f"Plan {request_id} is not awaiting a vendor choice (status={state['status']}).")
    options = state.get("category_options") or []
    shown = next((opt.vendor for opt in options if opt.vendor.id == vendor_id), None)
    if shown is None:
        raise InvalidPlanStateError(f"{vendor_id!r} is not one of the options on screen.")
    if shown.price_basis == "range" and not shown.price_source_url:
        raise InvalidPlanStateError("That option is a price range, not a named business.")

    report_closed(shown)
    category = state["choosing_category"]
    tried = state.get("tried_vendor_ids", {})
    history = state.get("history", []) + [
        HistoryEvent(round=0, actor="user", message=f"Reported {shown.name} as permanently closed."),
        HistoryEvent(round=0, actor="logistics", message=f"Removed {shown.name} from every future offer."),
    ]
    resumed: GBAState = {
        **state,
        "tried_vendor_ids": {**tried, category: [*tried.get(category, []), shown.id]},
        "status": PlanStatus.NEGOTIATING,
        "choosing_category": None,
        "category_options": None,
        "history": history,
    }
    _PLANS[request_id] = resumed
    return resumed


def prepare_picker_message(request_id: str, message: str) -> tuple[GBAState, str | None]:
    """Interprets a free-text message typed while options are on screen. Returns
    (state, reply) with the same contract as prepare_revise_message: reply is None
    when the message asked for different options and `state` is ready to stream
    through choose_graph; reply is set (question or unclear) and `state` is the
    unchanged plan, just with the exchange recorded, when the caller should not
    stream at all — it's a direct reply, not a state transition."""
    from app.llm.provider import get_llm_provider

    state = get_plan(request_id)
    if state["status"] != PlanStatus.CHOOSING_VENDOR:
        raise InvalidPlanStateError(f"Plan {request_id} is not awaiting a vendor choice (status={state['status']}).")

    from app.qa.catering import wants_outside_catering
    from app.qa.router import looks_like_question

    if wants_outside_catering(message) and not looks_like_question(message):
        return _outside_catering(state, message, can_change=True)
    from app.planning.provided import detect as detect_provided

    found = detect_provided(message) if not looks_like_question(message) else {}
    if found:
        return _mark_provided(state, message, found)
    if looks_like_question(message):
        return _answer(state, message)
    category = state["choosing_category"]
    options = state.get("category_options") or []
    result = get_llm_provider().interpret_picker_message(message, category, options)
    if result.kind == "question":
        return _answer(state, message)
    history = state.get("history", []) + [HistoryEvent(round=0, actor="user", message=message)]

    if result.kind == "change":
        reopened_state = _reroll_current_category({**state, "history": history}, result.price_direction, result.preferences)
        reopened_state["used_mock_llm"] = result.used_mock
        _PLANS[request_id] = reopened_state
        return reopened_state, None

    history = history + [HistoryEvent(round=0, actor="logistics", message=result.reply or "")]
    new_state: GBAState = {**state, "history": history, "used_mock_llm": result.used_mock}
    _PLANS[request_id] = new_state
    return new_state, result.reply


def stream_chosen_graph(request_id: str, resumed_state: GBAState) -> Iterator[GBAState]:
    """Pure streaming half shared by choose, skip, a category reopen (button or
    revision message), and a mid-picker reroll: all of them hand off to choose_graph
    (entry point: offer_category) once their state is built."""
    for state in choose_graph.stream(resumed_state, stream_mode="values"):
        _PLANS[request_id] = state
        yield state


EDITABLE_STATUSES = {PlanStatus.CHOOSING_VENDOR, PlanStatus.AWAITING_APPROVAL, PlanStatus.NEGOTIATING, PlanStatus.NEGOTIATION_FAILED}


def _editable_plan(request_id: str) -> GBAState:
    state = get_plan(request_id)
    if state.get("task_spec") is None:
        raise InvalidPlanStateError("Describe the event first; guests and gifts attach to a planned event.")
    if state["status"] not in EDITABLE_STATUSES:
        raise InvalidPlanStateError(f"Plan {request_id} can't be changed in status {state['status'].value}.")
    return state


def _recompute(request_id: str, state: GBAState, message: str) -> GBAState:
    history = state.get("history", []) + [HistoryEvent(round=0, actor="user", message=message)]
    resumed: GBAState = {
        **state,
        "history": history,
        "status": PlanStatus.NEGOTIATING,
        "choosing_category": None,
        "category_options": None,
        "failure_reason": None,
        "interaction_count": 0,
    }
    result = choose_graph.invoke(resumed)
    _PLANS[request_id] = result
    return result


def set_guests(request_id: str, households) -> GBAState:
    from app.planning.gifting import default_gift_plan

    state = get_plan(request_id)
    if state["status"] != PlanStatus.FINALIZED:
        state = _editable_plan(request_id)
    ids = [h.id for h in households]
    if len(ids) != len(set(ids)):
        raise InvalidPlanStateError("Each household needs a unique id.")
    function_ids = {f.id for f in state["task_spec"].functions}
    unknown = sorted({f for h in households for f in h.functions if f not in function_ids})
    if unknown:
        raise InvalidPlanStateError(
            f"Unknown function id(s) {', '.join(unknown)}. Known functions: {', '.join(sorted(function_ids))}."
        )
    gift_plan = state.get("gift_plan") or default_gift_plan(state["task_spec"])
    updated = {**state, "guests": list(households), "gift_plan": gift_plan}
    total = sum(h.members for h in households)
    message = f"Updated the guest list: {len(households)} households, {total} people."
    if state["status"] == PlanStatus.FINALIZED:
        history = state.get("history", []) + [HistoryEvent(round=0, actor="user", message=message + " The approved budget was not changed.")]
        _PLANS[request_id] = {**updated, "history": history}
        return generate_documents(request_id)
    return _recompute(request_id, updated, message)


def set_gift_plan(request_id: str, gift_plan) -> GBAState:
    state = _editable_plan(request_id)
    missing = sorted({k for keys in gift_plan.tier_items.values() for k in keys if k not in gift_plan.catalog})
    if gift_plan.return_gift_item and gift_plan.return_gift_item not in gift_plan.catalog:
        missing.append(gift_plan.return_gift_item)
    if missing:
        raise InvalidPlanStateError(f"Gift plan refers to items not in its catalog: {', '.join(missing)}.")
    return _recompute(request_id, {**state, "gift_plan": gift_plan}, "Updated the gift and mithai plan.")


def set_functions(request_id: str, functions) -> GBAState:
    state = _editable_plan(request_id)
    ids = [f.id for f in functions]
    if len(ids) != len(set(ids)):
        raise InvalidPlanStateError("Each function needs a unique id.")
    task_spec = state["task_spec"]
    dates = sorted(f.date for f in functions if f.date)
    updated_spec = task_spec.model_copy(update={"functions": list(functions), "date": dates[-1] if dates else task_spec.date})
    known = set(ids)
    guests = [h.model_copy(update={"functions": [f for f in h.functions if f in known]}) for h in state.get("guests") or []]
    gift_plan = state.get("gift_plan")
    if gift_plan is not None:
        kept = [f for f in gift_plan.return_gift_functions if f in known] or [ids[0]]
        gift_plan = gift_plan.model_copy(update={"return_gift_functions": kept})
    names = ", ".join(f.name for f in functions)
    return _recompute(request_id, {**state, "task_spec": updated_spec, "guests": guests, "gift_plan": gift_plan},
                      f"Set the event's functions: {names}.")


def generate_documents(request_id: str) -> GBAState:
    from app.documents.pack import generate, output_dir

    state = get_plan(request_id)
    if state["status"] != PlanStatus.FINALIZED:
        raise InvalidPlanStateError("Documents are generated after you approve the plan.")
    generate(state)
    new_state: GBAState = {**state, "documents_dir": str(output_dir(request_id))}
    _PLANS[request_id] = new_state
    return new_state


def _planned(request_id: str) -> GBAState:
    state = get_plan(request_id)
    if state.get("task_spec") is None:
        raise InvalidPlanStateError("Describe the event first.")
    return state


def document_requirements(request_id: str) -> dict:
    from app.documents.pack import requirements

    return requirements(_planned(request_id))


def save_profile(request_id: str, values: dict[str, str]) -> dict:
    from app.documents.pack import save_profile as save

    state = _planned(request_id)
    result = save(state, values)
    if state["status"] == PlanStatus.FINALIZED:
        generate_documents(request_id)
    return result


def delete_profile(request_id: str) -> None:
    from app.pii.vault import get_vault

    get_plan(request_id)
    get_vault().delete(request_id)
    state = _PLANS[request_id]
    _PLANS[request_id] = {**state, "documents_dir": None}


def save_card(request_id: str, details) -> GBAState:
    from app.cards.service import CardError, validate
    from app.models.schemas import CardState

    state = _planned(request_id)
    try:
        validate(details, state["task_spec"])
    except CardError as exc:
        raise InvalidPlanStateError(str(exc))
    task_spec = state["task_spec"]
    functions = [
        f.model_copy(update={"date": details.functions[f.id].date})
        if not f.date and f.id in details.functions and details.functions[f.id].date else f
        for f in task_spec.functions
    ]
    dates = sorted(f.date for f in functions if f.date)
    updated_spec = task_spec.model_copy(update={"functions": functions, "date": task_spec.date or (dates[-1] if dates else None)})
    new_state: GBAState = {**state, "task_spec": updated_spec, "card": CardState(details=details)}
    _PLANS[request_id] = new_state
    return new_state


def card_preview(request_id: str, kind: str, function_id: str | None) -> bytes:
    from app.cards.service import CardError, preview

    state = _planned(request_id)
    card = state.get("card")
    if card is None:
        raise InvalidPlanStateError("Save the card details and pick a template first.")
    try:
        return preview(state, card.details, kind, function_id)
    except CardError as exc:
        raise InvalidPlanStateError(str(exc))


def approve_card(request_id: str) -> GBAState:
    from app.cards.service import CardError, approve
    from app.documents.pack import output_dir

    state = _planned(request_id)
    try:
        card = approve(state, output_dir(request_id) / "card")
    except CardError as exc:
        raise InvalidPlanStateError(str(exc))
    history = state.get("history", []) + [HistoryEvent(round=0, actor="documentation",
                                                       message=f"Rendered the approved invitation card ({card.details.template_id}).")]
    new_state: GBAState = {**state, "card": card, "history": history, "documents_dir": str(output_dir(request_id))}
    _PLANS[request_id] = new_state
    return new_state


_BOOLEAN_DETAIL_FACTS = {"serves_alcohol", "public_road_procession", "temporary_structure", "generator", "drone", "ticketed"}


MAX_FUNCTIONS = 8


def _parse_functions(value, task_spec):
    """The event-details card's function list: [{name, date?, guest_count?, venue_type?}].
    Each becomes an EventFunction carrying the event's existing facts, so permits, the
    roadmap, invitations and the route are worked out per function."""
    import re
    from datetime import date as _date

    from app.llm.heuristics import event_date_problem
    from app.models.schemas import VenueType

    if not isinstance(value, list) or not value:
        raise InvalidPlanStateError("functions must be a non-empty list.")
    if len(value) > MAX_FUNCTIONS:
        raise InvalidPlanStateError(f"An event can have at most {MAX_FUNCTIONS} functions.")
    template = task_spec.functions[0]
    out, seen = [], set()
    for i, raw in enumerate(value):
        if not isinstance(raw, dict) or not str(raw.get("name") or "").strip():
            raise InvalidPlanStateError("Every function needs a name.")
        name = str(raw["name"]).strip()[:40]
        fid = str(raw.get("id") or "").strip() or re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or f"f{i + 1}"
        if i == 0 and len(value) == 1:
            fid = template.id  # a single function keeps its id, so guest lists still match
        base, n = fid, 2
        while fid in seen:
            fid, n = f"{base}_{n}", n + 1
        seen.add(fid)
        update = {"id": fid, "name": name}
        if raw.get("date"):
            try:
                parsed = _date.fromisoformat(str(raw["date"]))
            except ValueError:
                raise InvalidPlanStateError(f"{name}: date must be in the format YYYY-MM-DD.")
            problem = event_date_problem(parsed)
            if problem:
                raise InvalidPlanStateError(f"{name}: {problem}")
            update["date"] = str(raw["date"])
        else:
            update["date"] = None
        guests = raw.get("guest_count")
        if guests not in (None, ""):
            if not isinstance(guests, int) or isinstance(guests, bool) or not 1 <= guests <= 100_000:
                raise InvalidPlanStateError(f"{name}: guest count must be a whole number from 1 to 100000.")
            update["guest_count"] = guests
        else:
            update["guest_count"] = task_spec.guest_count
        if raw.get("venue_type"):
            try:
                update["venue_type"] = VenueType(raw["venue_type"])
            except ValueError:
                raise InvalidPlanStateError(f"{name}: unknown venue type.")
        out.append(template.model_copy(update=update))
    return out


def submit_event_details(request_id: str, answers: dict, guests_csv: str | None) -> GBAState:
    from app.models.schemas import MarriageAct, MusicKind, VenueType
    from app.planning.gifting import default_gift_plan
    from app.planning.guests import GuestCsvError, parse_guest_csv

    state = get_plan(request_id)
    if state["status"] != PlanStatus.NEEDS_DETAILS:
        raise InvalidPlanStateError("This plan is not waiting for event details.")
    task_spec = state["task_spec"]
    function_updates: dict = {}
    spec_updates: dict = {}
    base_functions = task_spec.functions
    for fact, value in answers.items():
        if fact == "functions":
            base_functions = _parse_functions(value, task_spec)
        elif fact in _BOOLEAN_DETAIL_FACTS:
            if not isinstance(value, bool):
                raise InvalidPlanStateError(f"{fact} needs a yes or no answer.")
            function_updates[fact] = value
        elif fact == "music":
            values = value if isinstance(value, list) else []
            try:
                function_updates["music"] = [MusicKind(v) for v in values]
            except ValueError:
                raise InvalidPlanStateError("music must be a list drawn from dj, live_band, recorded.")
        elif fact == "marriage_act":
            try:
                spec_updates["marriage_act"] = MarriageAct(value)
            except ValueError:
                raise InvalidPlanStateError("marriage_act must be one of hindu, special, anand, other.")
        elif fact == "date":
            from datetime import date as _date

            from app.llm.heuristics import event_date_problem

            try:
                parsed = _date.fromisoformat(str(value))
            except ValueError:
                raise InvalidPlanStateError("date must be in the format YYYY-MM-DD.")
            problem = event_date_problem(parsed)
            if problem:
                raise InvalidPlanStateError(problem)
            spec_updates["date"] = str(value)
            if "functions" not in answers:
                function_updates["date"] = str(value)
        elif fact == "venue_type":
            try:
                venue_type = VenueType(value)
            except ValueError:
                raise InvalidPlanStateError("Unknown venue type.")
            spec_updates["venue_type"] = venue_type
            if "functions" not in answers:
                function_updates["venue_type"] = venue_type
        else:
            raise InvalidPlanStateError(f"Unknown detail {fact!r}.")
    # The event-wide answers (music, alcohol, a pandal...) apply to every function; each
    # function keeps its own name, date, guest count and venue type.
    functions = [f.model_copy(update=function_updates) for f in base_functions]
    if "functions" in answers:
        dates = sorted(f.date for f in functions if f.date)
        if dates:
            spec_updates["date"] = dates[-1]
    updated_spec = task_spec.model_copy(update={**spec_updates, "functions": functions})

    guests = state.get("guests") or []
    gift_plan = state.get("gift_plan")
    if guests_csv and guests_csv.strip():
        try:
            guests = parse_guest_csv(guests_csv)
        except GuestCsvError as exc:
            raise InvalidPlanStateError(str(exc))
        known = {f.id for f in functions}
        guests = [h.model_copy(update={"functions": [f for f in h.functions if f in known]}) for h in guests]
        gift_plan = gift_plan or default_gift_plan(updated_spec)

    summary = ", ".join(f"{k}={v}" for k, v in answers.items()) or "no changes"
    history = state.get("history", []) + [HistoryEvent(round=0, actor="user", message=f"Event details: {summary}.")]
    resumed: GBAState = {
        **state,
        "task_spec": updated_spec,
        "guests": guests,
        "gift_plan": gift_plan,
        "details_confirmed": True,
        "history": history,
        "status": PlanStatus.NEGOTIATING,
    }
    _PLANS[request_id] = resumed
    return resumed
