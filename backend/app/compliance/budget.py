import math

from app.models.schemas import ComplianceReport, LineItemKind, ProposalLineItem, TaskSpec

ROUND_TO = 5_000


def compliance_line_items(report: ComplianceReport) -> list[ProposalLineItem]:
    lines = []
    for item in report.items:
        if item.fee_reserved <= 0:
            continue
        label = item.name if not item.function_name else f"{item.name} ({item.function_name})"
        if item.status == "undetermined":
            label = f"{label}, provisional"
        if item.fee_basis == "estimate":
            label = f"{label}, estimate"
        elif item.registry_status == "unverified":
            label = f"{label}, unverified fee"
        lines.append(
            ProposalLineItem(
                kind=LineItemKind.COMPLIANCE,
                label=label,
                unit_cost=item.fee_reserved,
                pricing_unit="flat",
                quantity=1,
                subtotal=item.fee_reserved,
                negotiable=False,
                function_id=item.function_id,
                source_ref=item.entry_id,
            )
        )
    return lines


def buffer_amount(task_spec: TaskSpec) -> float:
    return round(task_spec.budget * task_spec.buffer_pct, 2)


def buffer_line_item(task_spec: TaskSpec) -> ProposalLineItem:
    amount = buffer_amount(task_spec)
    return ProposalLineItem(
        kind=LineItemKind.BUFFER,
        label=f"Contingency buffer ({round(task_spec.buffer_pct * 100)}%)",
        unit_cost=amount,
        pricing_unit="flat",
        quantity=1,
        subtotal=amount,
        negotiable=False,
    )


def minimum_feasible_budget(fixed_costs: float, essentials: float, buffer_pct: float) -> float:
    raw = (fixed_costs + essentials) / (1 - buffer_pct)
    return math.ceil(raw / ROUND_TO) * ROUND_TO
