"""Documentation Agent: compiles the finalized, HITL-approved plan into a polished,
human-readable proposal. Runs once, after the user approves — outside the negotiation
loop, since there's nothing left to negotiate by this point.
"""

from app.models.schemas import HistoryEvent, PlanStatus
from app.models.state import GBAState


def render_template_narrative(state: GBAState) -> str:
    """Deterministic Markdown template — used by the mock LLM provider, and as the
    always-available fallback for real providers."""

    from app.money import inr

    task_spec = state["task_spec"]
    proposal = state["proposal"]

    lines = [
        f"# Event Proposal: {task_spec.occasion.title()}",
        "",
        f"**Guests:** {task_spec.guest_count}  |  **City:** {task_spec.city or 'Not specified'}  |  "
        f"**Date:** {task_spec.date or 'TBD'}",
        "",
        "## Itemized Plan",
        "",
        "| Category | Vendor | Cost |",
        "|---|---|---|",
    ]
    names = {f.id: f.name for f in state["task_spec"].functions} if len(state["task_spec"].functions) > 1 else {}
    for item in proposal.line_items:
        group = item.group_key.replace('_', ' ').title()
        if item.is_vendor and item.function_id in names:
            group = f"{names[item.function_id]} · {group}"
        lines.append(f"| {group} | {item.display_name} | {inr(item.subtotal)} |")

    lines += [
        "",
        f"**Total Cost:** {inr(proposal.total_cost)}",
        f"**Budget:** {inr(proposal.budget)}",
        f"**Headroom:** {inr(proposal.budget - proposal.total_cost)}",
        "",
        f"Negotiated over {state.get('negotiation_round', 0)} round(s) and approved by the client.",
        "",
        f"Thank you for choosing General Event Planner to plan your {task_spec.occasion}. "
        "We look forward to making it a success.",
    ]
    return "\n".join(lines)


def render_price_sources(state: GBAState) -> str:
    proposal = state.get("proposal")
    if proposal is None:
        return ""
    lines = []
    for li in proposal.line_items:
        if not li.is_vendor or not li.price_basis or li.price_basis == "mock":
            continue
        if li.price_basis == "listed":
            lines.append(f"- {li.vendor_name}: listed price ({li.price_note or 'as published'}), {li.price_source_url}")
        else:
            where = f", {li.price_source_url}" if li.price_source_url else ""
            lines.append(
                f"- {li.vendor_name}: no published price; planned at the midpoint of "
                f"{li.subtotal_low:,.0f}-{li.subtotal_high:,.0f} ({li.price_note}){where}"
            )
    if not lines:
        return ""
    return "Where these prices come from:\n" + "\n".join(lines)


def finalize(state: GBAState) -> dict:
    from app.compliance.render import render_compliance_summary
    from app.llm.provider import get_llm_provider  # lazy: avoid import cycle at module load

    provider = get_llm_provider()
    narrative = provider.write_proposal_narrative(state)
    report = state.get("compliance_report")
    if report is not None:
        narrative = narrative.rstrip() + "\n\n" + render_compliance_summary(report, state["task_spec"].currency)
    sources = render_price_sources(state)
    if sources:
        narrative = narrative.rstrip() + "\n\n" + sources

    history = state.get("history", []) + [
        HistoryEvent(
            round=state.get("negotiation_round", 0),
            actor="documentation",
            message="Compiled final proposal document.",
        )
    ]
    return {"final_document": narrative, "status": PlanStatus.FINALIZED, "history": history}
