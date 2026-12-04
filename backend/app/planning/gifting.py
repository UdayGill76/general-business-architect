from collections import defaultdict

from app.models.schemas import (
    EventType,
    FundingParty,
    GiftItem,
    GiftPlan,
    GuestSide,
    GuestTier,
    Household,
    InviteMode,
    LineItemKind,
    ProposalLineItem,
    TaskSpec,
)

ESTIMATE_NOTE = "GEP estimate, not a quote. Replace with your shop's price."

DEFAULT_CATALOG = {
    "printed_card": GiftItem(key="printed_card", label="Printed invitation cards", unit_cost=150),
    "mithai_box": GiftItem(key="mithai_box", label="Mithai boxes", unit_cost=800),
    "premium_mithai": GiftItem(key="premium_mithai", label="Premium mithai / dry-fruit boxes", unit_cost=1800),
    "gift": GiftItem(key="gift", label="Gifts for close family and VIPs", unit_cost=2500),
    "return_gift": GiftItem(key="return_gift", label="Return gifts", unit_cost=400, per="attendee"),
}

SIDE_TO_FUNDER = {
    GuestSide.BRIDE: FundingParty.BRIDE_FAMILY,
    GuestSide.GROOM: FundingParty.GROOM_FAMILY,
    GuestSide.HOST: FundingParty.HOST,
    GuestSide.SHARED: FundingParty.SHARED,
}

FUNDER_LABEL = {
    FundingParty.BRIDE_FAMILY: "bride's family",
    FundingParty.GROOM_FAMILY: "groom's family",
    FundingParty.HOST: "host",
    FundingParty.SHARED: "shared",
}


def default_gift_plan(task_spec: TaskSpec) -> GiftPlan:
    if task_spec.event_type != EventType.WEDDING:
        return GiftPlan(catalog=dict(DEFAULT_CATALOG), tier_items={})
    return GiftPlan(
        catalog=dict(DEFAULT_CATALOG),
        tier_items={
            GuestTier.T1: ["printed_card", "premium_mithai", "gift"],
            GuestTier.T2: ["printed_card", "mithai_box", "gift"],
            GuestTier.T3: ["printed_card", "mithai_box"],
            GuestTier.T4: [],
        },
        return_gift_item="return_gift",
        return_gift_functions=[task_spec.functions[0].id],
    )


def gift_quantities(households: list[Household], plan: GiftPlan) -> dict[tuple[str, FundingParty], int]:
    quantities: dict[tuple[str, FundingParty], int] = defaultdict(int)
    for household in households:
        funder = SIDE_TO_FUNDER[household.side]
        if household.invite_mode == InviteMode.IN_PERSON:
            for key in plan.tier_items.get(household.tier, []):
                if key in plan.catalog:
                    quantities[(key, funder)] += 1
        if plan.return_gift_item and plan.return_gift_item in plan.catalog:
            if any(household.invited_to(f) for f in plan.return_gift_functions):
                quantities[(plan.return_gift_item, funder)] += household.members
    return dict(quantities)


def household_items(household: Household, plan: GiftPlan) -> list[str]:
    items = []
    if household.invite_mode == InviteMode.IN_PERSON:
        items += [plan.catalog[k].label for k in plan.tier_items.get(household.tier, []) if k in plan.catalog]
    if plan.return_gift_item and any(household.invited_to(f) for f in plan.return_gift_functions):
        items.append(f"{plan.catalog[plan.return_gift_item].label} x{household.members}")
    return items


def gifting_line_items(households: list[Household], plan: GiftPlan | None) -> list[ProposalLineItem]:
    if plan is None:
        return []
    lines = []
    for (key, funder), quantity in sorted(gift_quantities(households, plan).items(), key=lambda kv: (kv[0][0], kv[0][1].value)):
        item = plan.catalog[key]
        suffix = " (estimate)" if item.estimate else ""
        lines.append(
            ProposalLineItem(
                kind=LineItemKind.GIFTING,
                label=f"{item.label}, {FUNDER_LABEL[funder]}{suffix}",
                unit_cost=item.unit_cost,
                pricing_unit=item.per,
                quantity=quantity,
                subtotal=round(item.unit_cost * quantity, 2),
                negotiable=False,
                funded_by=funder,
                source_ref=f"gift.{key}",
            )
        )
    shagun_by_funder: dict[FundingParty, float] = defaultdict(float)
    for entry in plan.shagun:
        shagun_by_funder[entry.funded_by] += entry.amount
    for funder, amount in sorted(shagun_by_funder.items(), key=lambda kv: kv[0].value):
        if amount <= 0:
            continue
        lines.append(
            ProposalLineItem(
                kind=LineItemKind.GIFTING,
                label=f"Shagun, {FUNDER_LABEL[funder]}",
                unit_cost=round(amount, 2),
                pricing_unit="flat",
                quantity=1,
                subtotal=round(amount, 2),
                negotiable=False,
                funded_by=funder,
                source_ref="gift.shagun",
            )
        )
    return lines


def family_totals(line_items: list[ProposalLineItem], task_spec: TaskSpec) -> dict[str, float]:
    function_funders = {f.id: f.funded_by for f in task_spec.functions}
    default_funder = task_spec.functions[0].funded_by
    totals: dict[str, float] = defaultdict(float)
    for item in line_items:
        funder = item.funded_by or function_funders.get(item.function_id or "", default_funder)
        totals[funder.value] += item.subtotal
    return {k: round(v, 2) for k, v in totals.items()}
