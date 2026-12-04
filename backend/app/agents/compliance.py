from app.compliance.budget import (
    buffer_amount,
    buffer_line_item,
    compliance_line_items,
    minimum_feasible_budget,
)
from app.compliance.engine import evaluate_compliance
from app.config import settings
from app.data.vendor_service import get_vendor_by_id
from app.models.schemas import (
    ComplianceStatus,
    HistoryEvent,
    LineItemKind,
    PlanStatus,
    Proposal,
    VendorCategory,
)
from app.models.state import GBAState
from app.planning.gifting import gifting_line_items

RESERVED_KINDS = {LineItemKind.COMPLIANCE, LineItemKind.BUFFER, LineItemKind.GIFTING}


def _chosen_venue(proposal: Proposal):
    for item in proposal.line_items:
        if item.is_vendor and item.category == VendorCategory.VENUE:
            return get_vendor_by_id(item.vendor_id)
    return None


def _format(amount: float, currency: str) -> str:
    if currency == "INR":
        from app.money import inr

        return inr(amount)
    return f"{currency} {amount:,.0f}"


def _infeasible_reason(report, buffer: float, gifting: float, essentials: float, task_spec) -> str:
    """Plain-text message in a small fixed shape the plan card renders as sections:
    a line wrapped in ** is a heading, a line starting "- " is a bullet, a blank line
    separates blocks. Kept short: the minimum first, then where the money goes, then
    what the user can change."""
    currency = task_spec.currency
    fixed = report.reserved_total + buffer + gifting
    minimum = minimum_feasible_budget(report.reserved_total + gifting, essentials, task_spec.buffer_pct)
    lines = [
        f"Your budget of {_format(task_spec.budget, currency)} is below what this event needs.",
        f"Minimum budget that works: about {_format(minimum, currency)}.",
        "",
        "**Where the minimum goes**",
        f"- Fees, permits and buffer set aside first: {_format(fixed, currency)}",
        f"- Cheapest suitable venue and catering: {_format(essentials, currency)}",
        "",
        "**Set aside first**",
    ]
    for item in report.items:
        if item.fee_reserved > 0:
            lines.append(f"- {item.name}: {_format(item.fee_reserved, currency)}")
    if gifting:
        lines.append(f"- Gifts, mithai and shagun: {_format(gifting, currency)}")
    if buffer > 0:
        lines.append(f"- Contingency buffer ({round(task_spec.buffer_pct * 100)}%): {_format(buffer, currency)}")
    avoidable = [i for i in report.items if i.fee_reserved > 0 and i.avoidable_by]
    if avoidable or gifting:
        lines += ["", "**Ways to lower it**"]
        for item in avoidable:
            lines.append(f"- Save {_format(item.fee_reserved, currency)} on the {item.name} by {item.avoidable_by}")
        if gifting:
            lines.append("- Lower gift and mithai quantities or prices in the gift plan")
    lines += ["", "Raise the budget or change one of the above and send it again. "
                  "Statutory fees are never cut to make the plan fit."]
    return "\n".join(lines)


def compliance_node(state: GBAState) -> dict:
    from app.agents.logistics import _reserve_for, with_running_total
    from app.planning.templates import essential_for

    task_spec = state["task_spec"]
    proposal = state.get("proposal") or Proposal(budget=task_spec.budget)
    venue = _chosen_venue(proposal)
    report = evaluate_compliance(task_spec, venue)

    kept = [li for li in proposal.line_items if li.kind not in RESERVED_KINDS]
    gift_lines = gifting_line_items(state.get("guests") or [], state.get("gift_plan"))
    reserved_lines = compliance_line_items(report) + gift_lines + [buffer_line_item(task_spec)]
    new_proposal = with_running_total(proposal.model_copy(update={"line_items": kept + reserved_lines}))

    buffer = buffer_amount(task_spec)
    gifting = round(sum(li.subtotal for li in gift_lines), 2)
    required = sum(1 for i in report.items if i.status == ComplianceStatus.REQUIRED)
    undetermined = sum(1 for i in report.items if i.status == ComplianceStatus.UNDETERMINED)
    message = (
        f"Compliance: {required} required, {undetermined} pending your answers; set aside "
        f"{_format(report.reserved_total, task_spec.currency)} in fees, "
        f"{_format(gifting, task_spec.currency)} for gifts and "
        f"{_format(buffer, task_spec.currency)} as buffer."
    )
    history = state.get("history", []) + [HistoryEvent(round=0, actor="compliance", message=message)]
    update = {"proposal": new_proposal, "compliance_report": report, "history": history}

    vendor_items = [li for li in kept if li.is_vendor]
    # The details card is also where an event gets its functions (Haldi, Sangeet...; Day 1,
    # Day 2), so it is shown even when no permit question is open.
    if settings.ask_event_details and not state.get("details_confirmed") and not vendor_items:
        history = history + [HistoryEvent(round=0, actor="compliance",
                                          message=(f"Asking {len(report.questions)} question(s) before planning." if report.questions
                                                   else "Asking for the functions and guest list before planning."))]
        update.update({"status": PlanStatus.NEEDS_DETAILS, "history": history})
        return update
    if not vendor_items:
        essentials = _reserve_for(sorted(essential_for(task_spec.event_kind), key=lambda c: c.value), task_spec)
        if report.reserved_total + buffer + gifting + essentials > task_spec.budget:
            reason = _infeasible_reason(report, buffer, gifting, essentials, task_spec)
            history = history + [HistoryEvent(round=0, actor="compliance", message="Mandatory costs exceed the budget.")]
            update.update({"status": PlanStatus.NEGOTIATION_FAILED, "failure_reason": reason, "history": history})
        return update

    if new_proposal.total_cost > task_spec.budget:
        negotiable = [li for li in vendor_items if li.negotiable]
        if not negotiable:
            return update
        culprit = max(negotiable, key=lambda li: li.subtotal)
        tried = state.get("tried_vendor_ids", {})
        from app.planning.slots import slot_of

        culprit_key = slot_of(culprit, task_spec).key
        new_tried = {**tried, culprit_key: [*tried.get(culprit_key, []), culprit.vendor_id]}
        trimmed = with_running_total(
            new_proposal.model_copy(update={"line_items": [li for li in new_proposal.line_items if li is not culprit]})
        )
        history = history + [
            HistoryEvent(
                round=0,
                actor="compliance",
                message=(
                    f"Reserved costs no longer fit with the current picks; reopening {culprit.category.value} "
                    f"({culprit.vendor_name}). Fees, gifts and the buffer are not cut."
                ),
            )
        ]
        update.update({
            "proposal": trimmed,
            "tried_vendor_ids": new_tried,
            "history": history,
            "status": PlanStatus.NEGOTIATING,
            "choosing_category": None,
            "category_options": None,
        })
    return update
