"""Orchestrator Agent: parses the raw natural-language request into the structured
TaskSpec that every downstream agent operates against, and seeds the shared state.
Runs once at the start of the graph, and again each time the user answers a
clarifying question (see workflow.py's conditional edge and store.py's
prepare_continue_clarification) — the graph always re-enters here, never straight at
Logistics, since only Orchestrator knows how to decide whether enough is known yet.
"""

from app.models.schemas import HistoryEvent, PlanStatus, TaskSpec
from app.models.state import GBAState

# occasion/guest_count/budget are the fields required before Logistics/Financial can
# do anything meaningful; city and preferences stay optional (vendor_service.py
# already searches across all cities gracefully when city is unset).
_FIELD_ASK = {
    "occasion": "what kind of event this is",
    "guest_count": "roughly how many guests",
    "budget": "your budget",
}


def compose_clarifying_question(missing_fields: list[str]) -> str:
    """Deterministic fallback voice, used when the active provider doesn't write its
    own (the mock provider never does — see llm/provider.py's IntentParse)."""
    asks = [_FIELD_ASK[f] for f in missing_fields if f in _FIELD_ASK]
    if not asks:
        return "Could you share a few more details about the event?"
    if len(asks) == 1:
        joined = asks[0]
    elif len(asks) == 2:
        joined = f"{asks[0]} and {asks[1]}"
    else:
        joined = ", ".join(asks[:-1]) + f", and {asks[-1]}"
    question = f"Happy to help plan this! Before I put a proposal together, could you tell me {joined}?"
    if "budget" in missing_fields and "guest_count" not in missing_fields:
        question += " If you're not sure about the budget, I can suggest one from local prices."
    return question


def with_place(task_spec: TaskSpec) -> TaskSpec:
    """Fills state and price tier from the city, deterministically (app/data/places.py),
    whichever parser produced the city. The LLM may name a city; it never sets the tier."""
    from app.data.places import find_place_in_text, resolve_place

    place = resolve_place(task_spec.city, context=task_spec.raw_request) if task_spec.city else None
    if place is None:
        place = find_place_in_text(task_spec.raw_request)
    if place is None:
        return task_spec
    return task_spec.model_copy(update={"city": task_spec.city or place.city, "state": place.state, "city_tier": place.tier})


def with_provided(task_spec: TaskSpec) -> TaskSpec:
    """Marks what the client already has or doesn't want, deterministically, from the
    request text ("at Thapar University" is the venue; "our own photographer")."""
    from app.planning.provided import detect

    found = detect(task_spec.raw_request)
    if not found:
        return task_spec
    return task_spec.model_copy(update={"provided": {**found, **task_spec.provided}})


def with_event_kind(task_spec: TaskSpec) -> TaskSpec:
    """Picks the vendor template from the occasion and request text, deterministically;
    a wedding keeps its original compliance event type, other kinds get theirs here."""
    from app.planning.templates import COMPLIANCE_TYPE, event_kind_for

    kind = event_kind_for(task_spec.occasion, task_spec.raw_request)
    return task_spec.model_copy(update={"event_kind": kind.value, "event_type": COMPLIANCE_TYPE[kind]})


_DETAIL_FIELDS = ("date", "venue_type", "serves_alcohol", "public_road_procession", "temporary_structure",
                  "generator", "drone", "ticketed", "music")


def with_earlier_details(task_spec: TaskSpec, previous: TaskSpec | None) -> TaskSpec:
    """After a stopped plan is continued, keeps every event-detail answer the user
    already gave (drone, ticketed, date, venue type...) wherever the re-read request
    leaves it unstated, so the details card does not ask them again. Anything the new
    text does state wins."""
    if previous is None or not previous.functions or not task_spec.functions:
        return task_spec
    old, new = previous.functions[0], task_spec.functions[0]
    updates = {f: getattr(old, f) for f in _DETAIL_FIELDS if getattr(new, f) in (None, []) and getattr(old, f) not in (None, [])}
    spec_updates = {}
    if task_spec.marriage_act is None and previous.marriage_act is not None:
        spec_updates["marriage_act"] = previous.marriage_act
    for field in ("date", "venue_type"):
        if field in updates and getattr(task_spec, field) is None:
            spec_updates[field] = updates[field]
    functions = [new.model_copy(update=updates)] + list(task_spec.functions[1:])
    return task_spec.model_copy(update={**spec_updates, "functions": functions})


def _place_note(task_spec: TaskSpec) -> str:
    if not task_spec.city_tier:
        return ""
    return f" ({task_spec.state or 'state unknown'}, tier {task_spec.city_tier})"


def orchestrator_node(state: GBAState) -> dict:
    from app.llm.provider import get_llm_provider  # lazy: avoid import cycle at module load

    raw_request = state.get("raw_request", "")
    provider = get_llm_provider()
    result = provider.parse_intent(raw_request)

    if result.task_spec is None:
        question = result.clarifying_question or compose_clarifying_question(result.missing_fields)
        history = state.get("history", []) + [HistoryEvent(round=0, actor="orchestrator", message=question)]
        return {
            "status": PlanStatus.NEEDS_CLARIFICATION,
            "clarifying_question": question,
            "missing_fields": result.missing_fields,
            # A fresh parse invalidates any earlier suggestion — the missing fields
            # (and therefore what a new estimate would even be based on) may have
            # changed, so don't carry a stale number forward silently.
            "budget_suggestion": None,
            "budget_suggestion_tier": None,
            "used_mock_llm": result.used_mock,
            "history": history,
        }

    task_spec = with_earlier_details(with_provided(with_event_kind(with_place(result.task_spec))),
                                     state.get("previous_task_spec"))
    history = state.get("history", []) + [
        HistoryEvent(
            round=0,
            actor="orchestrator",
            message=(
                f"Parsed request -> occasion={task_spec.occasion}, "
                f"guests={task_spec.guest_count}, budget={task_spec.currency} {task_spec.budget:,.0f}, "
                f"city={task_spec.city or 'unspecified'}{_place_note(task_spec)}, "
                f"preferences={task_spec.preferences or 'none'}."
            ),
        )
    ]

    return {
        "task_spec": task_spec,
        "status": PlanStatus.NEGOTIATING,
        "clarifying_question": None,
        "missing_fields": [],
        "budget_suggestion": None,
        "budget_suggestion_tier": None,
        "used_mock_llm": result.used_mock,
        "history": history,
    }
