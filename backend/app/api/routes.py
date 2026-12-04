import json
from typing import Iterator

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from fastapi.responses import FileResponse, PlainTextResponse, Response, StreamingResponse

from app import store
from app.data.vendor_service import active_catalog
from app.planning.templates import categories_for, essential_for
from app.models.schemas import (
    AdjustBudgetRequest,
    CardDetails,
    CardTemplateInfo,
    ChangeCategoryRequest,
    ChooseVendorRequest,
    ClarificationReply,
    ComposerMessageRequest,
    EventDetailsRequest,
    FunctionsRequest,
    GiftPlan,
    GuestCsvRequest,
    GuestListRequest,
    PlanRequest,
    ProfileRequest,
    PlanResponse,
    SkipCategoryRequest,
    Vendor,
)
from app.models.state import GBAState

router = APIRouter(prefix="/api")


def _document_names(state: GBAState) -> list[str]:
    from app.documents.pack import list_documents

    if not state.get("documents_dir"):
        return []
    return list_documents(state["request_id"])


def _document_index(state: GBAState) -> list[dict]:
    from app.documents.pack import output_dir
    from app.documents.pdfs import index

    if not state.get("documents_dir"):
        return []
    return index(output_dir(state["request_id"]))


def _family_totals(state: GBAState) -> dict[str, float]:
    from app.planning.gifting import family_totals

    proposal = state.get("proposal")
    task_spec = state.get("task_spec")
    if not proposal or not task_spec:
        return {}
    return family_totals(proposal.line_items, task_spec)


def _kind(state: GBAState) -> str:
    task_spec = state.get("task_spec")
    return task_spec.event_kind if task_spec else "other"


def _planned_stops(state: GBAState) -> list[str]:
    """Every stop on the route, as keys ("venue", or "venue@sangeet" when the event has
    several functions; see app/planning/slots.py)."""
    task_spec = state.get("task_spec")
    if task_spec is None:
        return [c.value for c in categories_for(_kind(state))]
    from app.planning.slots import slots_for

    return [s.key for s in slots_for(task_spec) if s.category.value not in task_spec.provided]


def _choosing(state: GBAState) -> tuple[int | None, int]:
    """Guest count and number of days the stop on screen is priced for: a function's own
    guests, and a photographer's day rate times the event's days."""
    task_spec, key = state.get("task_spec"), state.get("choosing_category")
    if task_spec is None or not key:
        return None, 1
    from app.planning.slots import Slot, multiplier, slot_spec

    try:
        slot = Slot.parse(key)
    except ValueError:
        return task_spec.guest_count, 1
    return slot_spec(task_spec, slot).guest_count, multiplier(task_spec, slot)


def _to_response(state: GBAState) -> PlanResponse:
    return PlanResponse(
        request_id=state["request_id"],
        status=state["status"],
        task_spec=state.get("task_spec"),
        proposal=state.get("proposal"),
        negotiation_round=state.get("negotiation_round", 0),
        max_negotiation_rounds=state.get("max_negotiation_rounds", 0),
        financial_feedback=state.get("financial_feedback"),
        clarifying_question=state.get("clarifying_question"),
        missing_fields=state.get("missing_fields", []),
        budget_suggestion=state.get("budget_suggestion"),
        budget_suggestion_tier=state.get("budget_suggestion_tier"),
        used_mock_llm=state.get("used_mock_llm", False),
        failure_reason=state.get("failure_reason"),
        choosing_category=state.get("choosing_category"),
        category_options=state.get("category_options"),
        planned_categories=_planned_stops(state),
        choosing_guests=_choosing(state)[0],
        choosing_days=_choosing(state)[1],
        essential_categories=sorted(c.value for c in essential_for(_kind(state))),
        final_document=state.get("final_document"),
        compliance_report=state.get("compliance_report"),
        guests=state.get("guests") or [],
        gift_plan=state.get("gift_plan"),
        family_totals=_family_totals(state),
        documents=_document_names(state),
        documents_index=_document_index(state),
        card=state.get("card"),
        history=state.get("history", []),
    )


@router.post("/requests", response_model=PlanResponse)
def create_request(payload: PlanRequest) -> PlanResponse:
    state = store.create_plan(payload.request_text)
    return _to_response(state)


def _sse_stream(states: Iterator[GBAState]):
    """Turns a stream of GBAState snapshots into a Server-Sent Events body — one
    `data:` line per graph step, so the client can render real per-agent progress
    instead of a client-timed simulation. A failure mid-stream can't become an HTTP
    error status any more (headers are already sent), so it's signaled in-band as
    `{"error": "..."}` and the stream ends there."""
    try:
        for state in states:
            yield f"data: {_to_response(state).model_dump_json()}\n\n"
    except Exception as exc:
        yield f"data: {json.dumps({'error': str(exc)})}\n\n"


def _single_event_stream(response: PlanResponse) -> Iterator[str]:
    """A one-event SSE body for a "question" or "unclear" ComposerReply outcome —
    the plan itself hasn't changed, this just carries the reply back through the
    same streaming shape every state-changing action already uses, so the frontend
    needs only one code path regardless of which kind of outcome it gets."""
    yield f"data: {response.model_dump_json()}\n\n"


def _reply_response(state: GBAState, reply) -> PlanResponse:
    """A question's structured answer, or (for an unclear message) a plain reply."""
    if isinstance(reply, str):
        return _to_response(state).model_copy(update={"assistant_reply": reply})
    return _to_response(state).model_copy(update={"answer": reply.model_dump()})


class AskRequest(BaseModel):
    message: str


class CalculatorRequest(BaseModel):
    values: dict = {}
    question: str = ""


@router.post("/requests/{request_id}/ask", response_model=PlanResponse)
def ask_question(request_id: str, payload: AskRequest) -> PlanResponse:
    # A question at any step after the event is understood, including after approval.
    try:
        state, answer = store.ask(request_id, payload.message)
    except store.PlanNotFoundError:
        raise HTTPException(status_code=404, detail="Plan not found")
    except store.InvalidPlanStateError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    return _reply_response(state, answer)


@router.post("/calculators/{calculator_id}")
def recalculate(calculator_id: str, payload: CalculatorRequest) -> dict:
    # Recomputes a quantity answer with the reader's own assumptions; plain arithmetic.
    from app.qa.answer import recalculate as run
    from app.qa.calculators import CALCULATORS

    if calculator_id not in CALCULATORS:
        raise HTTPException(status_code=404, detail="Unknown calculator")
    return run(calculator_id, payload.values, payload.question).model_dump()


@router.post("/requests/stream")
def create_request_stream(payload: PlanRequest) -> StreamingResponse:
    return StreamingResponse(_sse_stream(store.create_plan_stream(payload.request_text)), media_type="text/event-stream")


@router.get("/requests", response_model=list[PlanResponse])
def list_requests() -> list[PlanResponse]:
    return [_to_response(s) for s in store.list_plans()]


@router.get("/requests/{request_id}", response_model=PlanResponse)
def get_request(request_id: str) -> PlanResponse:
    try:
        state = store.get_plan(request_id)
    except store.PlanNotFoundError:
        raise HTTPException(status_code=404, detail="Plan not found")
    return _to_response(state)


@router.post("/requests/{request_id}/approve", response_model=PlanResponse)
def approve_request(request_id: str) -> PlanResponse:
    try:
        state = store.approve_plan(request_id)
    except store.PlanNotFoundError:
        raise HTTPException(status_code=404, detail="Plan not found")
    except store.InvalidPlanStateError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    return _to_response(state)


@router.post("/requests/{request_id}/change-category/stream")
def change_category_stream(request_id: str, payload: ChangeCategoryRequest) -> StreamingResponse:
    # The awaiting-approval "Change" button — reopens exactly one category, directly,
    # no LLM classification involved (see store.prepare_change_category's docstring).
    try:
        resumed_state = store.prepare_change_category(request_id, payload.category)
    except store.PlanNotFoundError:
        raise HTTPException(status_code=404, detail="Plan not found")
    except store.InvalidPlanStateError as exc:
        raise HTTPException(status_code=409, detail=str(exc))

    return StreamingResponse(
        _sse_stream(store.stream_chosen_graph(request_id, resumed_state)), media_type="text/event-stream"
    )


@router.post("/requests/{request_id}/revise-message/stream")
def revise_message_stream(request_id: str, payload: ComposerMessageRequest) -> StreamingResponse:
    # Free text typed on the awaiting-approval screen — may turn out to be a
    # question, a change request (reopens whichever categories it identified), or
    # genuinely unclear (asks a follow-up rather than guessing). See
    # store.prepare_revise_message's docstring for the (state, reply) contract.
    try:
        state, reply = store.prepare_revise_message(request_id, payload.message)
    except store.PlanNotFoundError:
        raise HTTPException(status_code=404, detail="Plan not found")
    except store.InvalidPlanStateError as exc:
        raise HTTPException(status_code=409, detail=str(exc))

    if reply is not None:
        response = _reply_response(state, reply)
        return StreamingResponse(_single_event_stream(response), media_type="text/event-stream")

    return StreamingResponse(
        _sse_stream(store.stream_chosen_graph(request_id, state)), media_type="text/event-stream"
    )


@router.post("/requests/{request_id}/continue/stream")
def continue_clarification_stream(request_id: str, payload: ClarificationReply) -> StreamingResponse:
    # Same synchronous-validate-then-stream shape as change_category_stream.
    try:
        resumed_state = store.prepare_continue_clarification(request_id, payload.reply)
    except store.PlanNotFoundError:
        raise HTTPException(status_code=404, detail="Plan not found")
    except store.InvalidPlanStateError as exc:
        raise HTTPException(status_code=409, detail=str(exc))

    return StreamingResponse(
        _sse_stream(store.stream_continued_graph(request_id, resumed_state)), media_type="text/event-stream"
    )


@router.post("/requests/{request_id}/retry/stream")
def retry_after_failure_stream(request_id: str, payload: ClarificationReply) -> StreamingResponse:
    """A message after the plan stopped: continues the same conversation (see
    store.prepare_retry_after_failure) rather than starting a blank request."""
    try:
        resumed_state = store.prepare_retry_after_failure(request_id, payload.reply)
    except store.PlanNotFoundError:
        raise HTTPException(status_code=404, detail="Plan not found")
    except store.InvalidPlanStateError as exc:
        raise HTTPException(status_code=409, detail=str(exc))

    return StreamingResponse(
        _sse_stream(store.stream_continued_graph(request_id, resumed_state)), media_type="text/event-stream"
    )


@router.post("/requests/{request_id}/suggest-budget", response_model=PlanResponse)
def suggest_budget_request(request_id: str) -> PlanResponse:
    # Not streamed — this is a single deterministic computation, not a graph re-entry
    # (see store.suggest_budget's docstring).
    try:
        state = store.suggest_budget(request_id)
    except store.PlanNotFoundError:
        raise HTTPException(status_code=404, detail="Plan not found")
    except store.InvalidPlanStateError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    return _to_response(state)


@router.post("/requests/{request_id}/adjust-budget", response_model=PlanResponse)
def adjust_budget_request(request_id: str, payload: AdjustBudgetRequest) -> PlanResponse:
    try:
        state = store.adjust_budget_suggestion(request_id, payload.direction)
    except store.PlanNotFoundError:
        raise HTTPException(status_code=404, detail="Plan not found")
    except store.InvalidPlanStateError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    return _to_response(state)


@router.post("/requests/{request_id}/choose/stream")
def choose_vendor_stream(request_id: str, payload: ChooseVendorRequest) -> StreamingResponse:
    # Same synchronous-validate-then-stream shape as reject/continue.
    try:
        resumed_state = store.prepare_choose_vendor(request_id, payload.category, payload.vendor_id, payload.apply_to_all)
    except store.PlanNotFoundError:
        raise HTTPException(status_code=404, detail="Plan not found")
    except store.InvalidPlanStateError as exc:
        raise HTTPException(status_code=409, detail=str(exc))

    return StreamingResponse(
        _sse_stream(store.stream_chosen_graph(request_id, resumed_state)), media_type="text/event-stream"
    )


@router.post("/requests/{request_id}/skip/stream")
def skip_category_stream(request_id: str, payload: SkipCategoryRequest) -> StreamingResponse:
    try:
        resumed_state = store.prepare_skip_category(request_id, payload.category)
    except store.PlanNotFoundError:
        raise HTTPException(status_code=404, detail="Plan not found")
    except store.InvalidPlanStateError as exc:
        raise HTTPException(status_code=409, detail=str(exc))

    return StreamingResponse(
        _sse_stream(store.stream_chosen_graph(request_id, resumed_state)), media_type="text/event-stream"
    )


class ReportClosedRequest(BaseModel):
    vendor_id: str


@router.post("/requests/{request_id}/report-closed/stream")
def report_closed_stream(request_id: str, payload: ReportClosedRequest) -> StreamingResponse:
    """An offered vendor has shut down: never offer it again, re-offer this category."""
    try:
        resumed_state = store.prepare_report_closed(request_id, payload.vendor_id)
    except store.PlanNotFoundError:
        raise HTTPException(status_code=404, detail="Plan not found")
    except store.InvalidPlanStateError as exc:
        raise HTTPException(status_code=409, detail=str(exc))

    return StreamingResponse(
        _sse_stream(store.stream_chosen_graph(request_id, resumed_state)), media_type="text/event-stream"
    )


@router.post("/requests/{request_id}/picker-message/stream")
def picker_message_stream(request_id: str, payload: ComposerMessageRequest) -> StreamingResponse:
    # Free text typed while options are on screen — a question, "show me different
    # options" (rerolls just the current category), or genuinely unclear. Same
    # (state, reply) contract as revise-message — see store.prepare_picker_message.
    try:
        state, reply = store.prepare_picker_message(request_id, payload.message)
    except store.PlanNotFoundError:
        raise HTTPException(status_code=404, detail="Plan not found")
    except store.InvalidPlanStateError as exc:
        raise HTTPException(status_code=409, detail=str(exc))

    if reply is not None:
        response = _reply_response(state, reply)
        return StreamingResponse(_single_event_stream(response), media_type="text/event-stream")

    return StreamingResponse(
        _sse_stream(store.stream_chosen_graph(request_id, state)), media_type="text/event-stream"
    )


@router.get("/evidence")
def search_evidence(q: str, kind: str | None = None, city: str | None = None, category: str | None = None,
                    limit: int = 5) -> list[dict]:
    """Retrieval over vendors, price ranges and permit rules, each with its source link."""
    from app.data.places import find_place_in_text
    from app.rag.index import search

    if city is None:
        place = find_place_in_text(q)
        city = place.city if place else None
    hits = search(q, kind=kind, city=city, category=category, limit=max(1, min(limit, 20)))
    if not hits and city:
        hits = search(q, kind=kind, category=category, limit=max(1, min(limit, 20)))
    return hits


@router.get("/vendors", response_model=list[Vendor])
def list_vendors() -> list[Vendor]:
    return active_catalog()


def _planning_call(fn, request_id: str, *args) -> PlanResponse:
    try:
        return _to_response(fn(request_id, *args))
    except store.PlanNotFoundError:
        raise HTTPException(status_code=404, detail="Plan not found")
    except store.InvalidPlanStateError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@router.get("/guests/template.csv", response_class=PlainTextResponse)
def guest_csv_template() -> str:
    from app.planning.guests import template_csv

    return template_csv()


@router.get("/guests/sample.csv", response_class=PlainTextResponse)
def guest_csv_sample() -> str:
    from app.planning.guests import sample_csv

    return sample_csv()


@router.put("/requests/{request_id}/guests", response_model=PlanResponse)
def put_guests(request_id: str, payload: GuestListRequest) -> PlanResponse:
    return _planning_call(store.set_guests, request_id, payload.households)


@router.post("/requests/{request_id}/guests/csv", response_model=PlanResponse)
def post_guests_csv(request_id: str, payload: GuestCsvRequest) -> PlanResponse:
    from app.planning.guests import GuestCsvError, parse_guest_csv

    try:
        households = parse_guest_csv(payload.csv)
    except GuestCsvError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    return _planning_call(store.set_guests, request_id, households)


@router.put("/requests/{request_id}/gift-plan", response_model=PlanResponse)
def put_gift_plan(request_id: str, payload: GiftPlan) -> PlanResponse:
    return _planning_call(store.set_gift_plan, request_id, payload)


@router.put("/requests/{request_id}/functions", response_model=PlanResponse)
def put_functions(request_id: str, payload: FunctionsRequest) -> PlanResponse:
    return _planning_call(store.set_functions, request_id, payload.functions)


def _guarded(fn, *args):
    try:
        return fn(*args)
    except store.PlanNotFoundError:
        raise HTTPException(status_code=404, detail="Plan not found")
    except store.InvalidPlanStateError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@router.get("/requests/{request_id}/documents/requirements")
def get_document_requirements(request_id: str) -> dict:
    return _guarded(store.document_requirements, request_id)


@router.post("/requests/{request_id}/profile")
def post_profile(request_id: str, payload: ProfileRequest) -> dict:
    from app.pii.profile import ProfileValidationError

    try:
        return _guarded(store.save_profile, request_id, payload.values)
    except ProfileValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@router.delete("/requests/{request_id}/profile", status_code=204)
def delete_profile(request_id: str) -> Response:
    _guarded(store.delete_profile, request_id)
    return Response(status_code=204)


@router.post("/requests/{request_id}/documents", response_model=PlanResponse)
def post_documents(request_id: str) -> PlanResponse:
    return _to_response(_guarded(store.generate_documents, request_id))


INLINE_TYPES = {".pdf": "application/pdf", ".png": "image/png", ".html": "text/html; charset=utf-8",
                ".md": "text/plain; charset=utf-8", ".csv": "text/plain; charset=utf-8"}


@router.get("/requests/{request_id}/documents/file")
def get_document_file(request_id: str, name: str, download: bool = False) -> FileResponse:
    from app.documents.pack import document_path

    _guarded(store.get_plan, request_id)
    path = document_path(request_id, name)
    if path is None:
        raise HTTPException(status_code=404, detail="Document not found")
    return FileResponse(path, filename=path.name, media_type=INLINE_TYPES.get(path.suffix),
                        content_disposition_type="attachment" if download else "inline")


@router.get("/requests/{request_id}/documents.zip")
def get_documents_zip(request_id: str) -> Response:
    from app.documents.pack import list_documents, zip_documents

    _guarded(store.get_plan, request_id)
    if not list_documents(request_id):
        raise HTTPException(status_code=404, detail="No documents generated yet")
    return Response(zip_documents(request_id), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="gep_{request_id[:8]}_documents.zip"'})


@router.get("/cards/templates", response_model=list[CardTemplateInfo])
def card_templates(kind: str | None = None) -> list[CardTemplateInfo]:
    # ?kind=conference lists only the designs made for that kind of event.
    from app.cards.templates import TEMPLATES, templates_for

    return [t.info() for t in (templates_for(kind) if kind else TEMPLATES)]


@router.get("/cards/templates/{template_id}/thumbnail.png")
def card_template_thumbnail(template_id: str) -> Response:
    from app.cards.service import CardError, thumbnail

    try:
        return Response(thumbnail(template_id), media_type="image/png", headers={"Cache-Control": "max-age=86400"})
    except CardError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.put("/requests/{request_id}/card", response_model=PlanResponse)
def put_card(request_id: str, payload: CardDetails) -> PlanResponse:
    return _to_response(_guarded(store.save_card, request_id, payload))


@router.get("/requests/{request_id}/card/preview.png")
def get_card_preview(request_id: str, kind: str = "main", function: str | None = None) -> Response:
    return Response(_guarded(store.card_preview, request_id, kind, function), media_type="image/png",
                    headers={"Cache-Control": "no-store"})


@router.post("/requests/{request_id}/card/approve", response_model=PlanResponse)
def post_card_approve(request_id: str) -> PlanResponse:
    return _to_response(_guarded(store.approve_card, request_id))


@router.post("/requests/{request_id}/details/stream")
def post_event_details_stream(request_id: str, payload: EventDetailsRequest) -> StreamingResponse:
    resumed_state = _guarded(store.submit_event_details, request_id,
                                   {**payload.answers, **({"functions": payload.functions} if payload.functions else {})},
                                   payload.guests_csv)
    return StreamingResponse(
        _sse_stream(store.stream_chosen_graph(request_id, resumed_state)), media_type="text/event-stream"
    )
