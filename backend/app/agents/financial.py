"""Financial Agent: validates the current proposal against the stated budget using
plain deterministic Python (app.core.financial_validator) — no LLM involvement, per
the project's hard design requirement (SRS 2.2). Approves, or rejects with structured
feedback that tells Logistics exactly which category to target next, bounded by
max_negotiation_rounds.
"""

from app.config import settings
from app.core.financial_validator import validate_budget
from app.models.schemas import HistoryEvent, PlanStatus
from app.models.state import GBAState


def financial_node(state: GBAState) -> dict:
    task_spec = state["task_spec"]
    proposal = state["proposal"]
    history = state.get("history", [])
    round_num = state.get("negotiation_round", 0) + 1
    max_rounds = state.get("max_negotiation_rounds", settings.max_negotiation_rounds)

    result = validate_budget(proposal.line_items, task_spec.budget)

    updated_proposal = proposal.model_copy(
        update={
            "total_cost": result.total_cost,
            "within_budget": result.within_budget,
            "overage": result.overage,
            "budget": result.budget,
            "total_low": result.total_low,
            "total_high": result.total_high,
            "high_end_over_budget": result.high_end_over_budget,
        }
    )

    if result.within_budget:
        msg = (
            f"Approved: total {task_spec.currency} {result.total_cost:,.2f} "
            f"is within budget {task_spec.currency} {result.budget:,.2f}."
        )
        if result.total_high != result.total_low:
            msg += (
                f" Some prices are ranges, so the plan could cost {task_spec.currency} {result.total_low:,.0f} "
                f"to {task_spec.currency} {result.total_high:,.0f}."
            )
            if result.high_end_over_budget:
                msg += " At the high end it would go over budget; confirm those quotes before booking."
        history = history + [HistoryEvent(round=round_num, actor="financial", message=msg)]
        return {
            "proposal": updated_proposal,
            "status": PlanStatus.AWAITING_APPROVAL,
            "negotiation_round": round_num,
            "history": history,
            "financial_feedback": None,
            "costliest_category": None,
            "overage": 0.0,
        }

    msg = (
        f"Rejected (round {round_num}/{max_rounds}): total {task_spec.currency} {result.total_cost:,.2f} "
        f"exceeds budget by {task_spec.currency} {result.overage:,.2f}. "
        f"Costliest category: {result.costliest_category}."
    )
    history = history + [HistoryEvent(round=round_num, actor="financial", message=msg)]

    status = PlanStatus.NEGOTIATING if round_num < max_rounds else PlanStatus.NEGOTIATION_FAILED
    failure_reason = None
    if status == PlanStatus.NEGOTIATION_FAILED:
        history = history + [
            HistoryEvent(
                round=round_num,
                actor="financial",
                message=f"Negotiation bound reached ({max_rounds} rounds) without converging on budget.",
            )
        ]
        failure_reason = (
            f"I wasn't able to find a combination that fits your budget. After {max_rounds} rounds of "
            f"negotiation, the closest option still came to {task_spec.currency} {result.total_cost:,.0f} "
            f"— {task_spec.currency} {result.overage:,.0f} over your {task_spec.currency} {result.budget:,.0f} "
            f"budget, mainly driven by {result.costliest_category}. Try again with a larger budget, fewer "
            "guests, or a different city and I'll take another pass."
        )

    return {
        "proposal": updated_proposal,
        "status": status,
        "negotiation_round": round_num,
        "history": history,
        "financial_feedback": msg,
        "failure_reason": failure_reason,
        "costliest_category": result.costliest_category,
        "overage": result.overage,
    }
