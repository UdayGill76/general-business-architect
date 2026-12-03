"""Deterministic budget validation. Plain Python, zero LLM involvement, zero I/O —
this is a hard design requirement of the project ("Financial Agent validates every
proposed cost against stated budget deterministically... Rejects budget-exceeding
combinations"). Kept isolated here so it's trivially unit-testable
(see tests/test_financial_validator.py) independent of the agent/graph wiring.
"""

from dataclasses import dataclass

from app.models.schemas import ProposalLineItem


@dataclass(frozen=True)
class ValidationResult:
    total_cost: float
    budget: float
    within_budget: bool
    overage: float  # 0 if within budget, else total_cost - budget
    category_subtotals: dict[str, float]  # category -> subtotal, for negotiation targeting
    costliest_category: str | None  # highest-subtotal category, None if no line items
    mandatory_total: float = 0.0
    flexible_total: float = 0.0
    # Lines priced from a range (no listed price found) are planned at the midpoint;
    # these bound what the plan could really cost. total_cost is what is checked
    # against the budget, and high_end_over_budget flags the risk without failing it.
    total_low: float = 0.0
    total_high: float = 0.0
    high_end_over_budget: bool = False


def validate_budget(line_items: list[ProposalLineItem], budget: float) -> ValidationResult:
    category_subtotals: dict[str, float] = {}
    negotiable_subtotals: dict[str, float] = {}
    mandatory_total = 0.0
    flexible_total = 0.0
    for item in line_items:
        key = item.group_key
        category_subtotals[key] = round(category_subtotals.get(key, 0.0) + item.subtotal, 2)
        if item.negotiable:
            flexible_total += item.subtotal
            if item.is_vendor:
                negotiable_subtotals[key] = round(negotiable_subtotals.get(key, 0.0) + item.subtotal, 2)
        else:
            mandatory_total += item.subtotal

    total_cost = round(sum(category_subtotals.values()), 2)
    total_low = round(sum(item.low for item in line_items), 2)
    total_high = round(sum(item.high for item in line_items), 2)
    within_budget = total_cost <= budget
    overage = round(max(0.0, total_cost - budget), 2)

    costliest_category = None
    if negotiable_subtotals:
        costliest_category = max(negotiable_subtotals, key=lambda k: negotiable_subtotals[k])

    return ValidationResult(
        total_cost=total_cost,
        budget=budget,
        within_budget=within_budget,
        overage=overage,
        category_subtotals=category_subtotals,
        costliest_category=costliest_category,
        mandatory_total=round(mandatory_total, 2),
        flexible_total=round(flexible_total, 2),
        total_low=total_low,
        total_high=total_high,
        high_end_over_budget=total_high > budget,
    )
