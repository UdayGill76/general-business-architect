"""Logistics Agent: sources candidate vendors category by category and lets the
human pick, instead of auto-selecting one vendor per category. Every option offered
is pre-verified (see _reserve_for) to leave the rest of the plan solvable within
budget, so a normal walk through all five categories can't run over — the two edge
cases (nothing affordable at all, or an essential category stranded by an earlier
pick) are handled explicitly below rather than by chance. Drives the initial
creation flow, a targeted post-approval revision (see store.py's
_reopen_categories_from_state), and a mid-picker "show me different options"
reroll (store.py's _reroll_current_category) — all three are this same picker,
just entered with a different subset of line_items already locked.
"""

from app.data.vendor_service import get_candidates, rank_by_preference
from app.llm.descriptions import describe_vendor
from app.models.schemas import (
    CategoryOption,
    HistoryEvent,
    PlanStatus,
    Proposal,
    ProposalLineItem,
    TaskSpec,
    Vendor,
    VendorCategory,
)
from app.models.state import GBAState
from app.planning.preferences import filter_by_preferences
from app.planning.templates import TEMPLATES, categories_for, essential_for

# Wedding template; the categories for any given plan come from its event kind
# (app/planning/templates.py) via categories_for / essential_for below.
CATEGORIES = categories_for("wedding")
ESSENTIAL = essential_for("wedding")

# Bounds the interactive-selection loop — every pick, skip, and reopen counts against
# it, so a pathological back-and-forth still terminates (mirrors the bounded-loop
# philosophy MAX_NEGOTIATION_ROUNDS used for the old auto-negotiation loop).
MAX_INTERACTIONS = 2 * max(len(cats) for cats, _ in TEMPLATES.values())

# The mock catalog is deliberately authored with a budget/mid/premium spread per
# category (see mock_data.py's own docstring) — reused here so "suggest a starting
# budget" and "raise/lower it" are both grounded in the same real price data
# Logistics already sources from, not a guessed percentage. Fractions pick a
# candidate's position in the cheapest-first list per category (0.0 = cheapest).
BUDGET_TIERS = ["budget", "mid", "premium"]
_TIER_FRACTION = {"budget": 0.15, "mid": 0.5, "premium": 0.85}
_ESTIMATE_ROUNDING = 5_000  # round the total to a clean, non-fake-precise number


def estimate_starting_budget(guest_count: int, city: str | None, tier: str = "mid", event_kind: str | None = None,
                             provided: dict | None = None) -> float:
    """A deterministic starting-budget estimate for someone who hasn't picked a
    number yet — sums a tier-appropriate candidate's cost across every category,
    same catalog and same cost_for() math Logistics uses everywhere else. Never an
    LLM guess, same "Financial/Logistics don't invent numbers" principle applied one
    step earlier, before a budget even exists to validate against."""
    fraction = _TIER_FRACTION[tier]
    probe_spec = TaskSpec(raw_request="", guest_count=guest_count, budget=0, city=city, event_kind=event_kind or "wedding")

    total = 0.0
    covered_by_venue = False
    for category in categories_for(probe_spec.event_kind):
        if category.value in (provided or {}):
            continue  # the client already has it (app/planning/provided.py)
        if category == VendorCategory.CATERING and covered_by_venue:
            continue
        candidates = get_candidates(category, probe_spec)
        if not candidates:
            continue
        idx = min(len(candidates) - 1, round((len(candidates) - 1) * fraction))
        total += candidates[idx].cost_for(guest_count)
        covered_by_venue = covered_by_venue or candidates[idx].includes_catering

    return round(total / _ESTIMATE_ROUNDING) * _ESTIMATE_ROUNDING


def shift_tier(tier: str, direction: str) -> str:
    """Moves one step up ("raise") or down ("lower") the tier ladder, clamped at
    either end rather than wrapping — asking to raise an already-premium estimate
    just holds at premium instead of cycling back to budget."""
    idx = BUDGET_TIERS.index(tier)
    idx = min(idx + 1, len(BUDGET_TIERS) - 1) if direction == "raise" else max(idx - 1, 0)
    return BUDGET_TIERS[idx]


def with_running_total(proposal: Proposal) -> Proposal:
    """Keeps proposal.total_cost in sync with line_items as categories lock/unlock
    during interactive selection — Financial's validate_budget is still the one
    authoritative within_budget/overage check (run once, at the end), but the
    frontend shows a running "spent so far" as the user picks, and that needs a
    real number, not the field's 0.0 default sitting stale until Financial runs."""
    total = round(sum(li.subtotal for li in proposal.line_items), 2)
    low = round(sum(li.low for li in proposal.line_items), 2)
    high = round(sum(li.high for li in proposal.line_items), 2)
    return proposal.model_copy(update={"total_cost": total, "total_low": low, "total_high": high})


def line_item_for(vendor: Vendor, task_spec: TaskSpec) -> ProposalLineItem:
    quantity = task_spec.guest_count if vendor.pricing_unit == "per_guest" else 1
    low, high = vendor.cost_range_for(task_spec.guest_count)
    return ProposalLineItem(
        category=vendor.category,
        vendor_id=vendor.id,
        vendor_name=vendor.name,
        unit_cost=vendor.unit_cost,
        pricing_unit=vendor.pricing_unit,
        quantity=quantity,
        subtotal=vendor.cost_for(task_spec.guest_count),
        price_basis=vendor.price_basis,
        subtotal_low=low,
        subtotal_high=high,
        price_note=vendor.price_note,
        price_source_url=vendor.price_source_url,
        includes_catering=vendor.includes_catering,
    )


def _remaining_categories(state: GBAState) -> list[VendorCategory]:
    locked = {li.category for li in state.get("proposal").line_items if li.is_vendor} if state.get("proposal") else set()
    skipped = {VendorCategory(c) for c in state.get("skipped_categories", [])}
    if state.get("proposal") and any(li.includes_catering for li in state["proposal"].line_items):
        locked.add(VendorCategory.CATERING)
    provided = set(state["task_spec"].provided)
    return [c for c in categories_for(state["task_spec"].event_kind)
            if c not in locked and c not in skipped and c.value not in provided]


def _reserve_for(categories: list[VendorCategory], task_spec: TaskSpec) -> float:
    """A lower bound on what it costs to cover every one of these categories at
    all — the cheapest available candidate in each (get_candidates is already
    cheapest-first). This is what guarantees, by construction, that any option
    offered right now still leaves the rest of the plan solvable: see the
    "Termination guarantee" in the design discussion this implements."""
    total = 0.0
    for category in categories:
        candidates = get_candidates(category, task_spec)
        if candidates:
            total += candidates[0].cost_for(task_spec.guest_count)
    return total


def _select_options(affordable: list[Vendor], task_spec: TaskSpec, limit: int = 3, price_bias: str | None = None) -> list[Vendor]:
    """Up to `limit` genuinely different choices from an already affordability-
    filtered, cheapest-first list. Default: a real spread — the best preference/
    rating match, the cheapest, and the priciest-still-affordable — not just the N
    cheapest. When price_bias is set (from a "show me cheaper/pricier options"
    request — see ComposerReply.price_direction), skip the spread and lean the
    whole batch toward that end of the affordable range instead, since that's what
    was actually asked for."""
    if not affordable:
        return []
    if price_bias == "cheaper":
        return affordable[:limit]
    if price_bias == "pricier":
        return affordable[-limit:]
    best = rank_by_preference(affordable, task_spec.preferences)[0]
    # Listed vendors carry no rating, so "best match" often collapses onto the cheapest;
    # the middle of the affordable list keeps a genuine three-way price spread.
    candidates = [best, affordable[0], affordable[-1]]
    if best.id == affordable[0].id:
        candidates.insert(2, affordable[len(affordable) // 2])
    options: list[Vendor] = []
    seen_ids: set[str] = set()
    for v in candidates:
        if v.id not in seen_ids:
            options.append(v)
            seen_ids.add(v.id)
        if len(options) == limit:
            break
    return options


def _structural_failure(category: VendorCategory, candidates: list[Vendor], task_spec: TaskSpec, exhausted: bool) -> str:
    if not candidates:
        return (
            f"I couldn't find any {category.value} options for this city at all. Try a different city."
        )
    if exhausted:
        # Distinct from a genuine budget infeasibility — every real candidate has
        # already been shown (via the normal walk, or a "show me different options"
        # request), not "nothing ever fit." Saying "couldn't find a combination"
        # here would be actively misleading.
        return (
            f"You've now seen every {category.value} option available within your budget — there's nothing "
            "new left to show. Try a larger budget, fewer guests, or a different city."
        )
    cheapest = candidates[0]
    return (
        f"I wasn't able to find a combination that fits your budget. Even the cheapest {category.value} "
        f"option ({cheapest.name}, {task_spec.currency} {cheapest.cost_for(task_spec.guest_count):,.0f}) "
        "leaves nothing realistic for the rest of the plan. Try again with a larger budget, fewer guests, "
        "or a different city."
    )


def offer_next_category(state: GBAState) -> dict:
    task_spec = state["task_spec"]
    history = state.get("history", [])
    interaction_count = state.get("interaction_count", 0)
    tried = state.get("tried_vendor_ids", {})
    proposal = state.get("proposal") or Proposal(budget=task_spec.budget)
    line_items = list(proposal.line_items)
    # A one-shot "cheaper"/"pricier" steer for whatever category gets offered next
    # (see ComposerReply.price_direction) — read once here and cleared in every
    # return below so it never leaks into a later, unrelated category.
    price_bias = state.get("price_bias")

    if interaction_count >= MAX_INTERACTIONS:
        reason = (
            "I've gone back and forth on this quite a few times and still can't land on a combination "
            "that fits your budget. Try again with a larger budget, fewer guests, or a different city."
        )
        history = history + [HistoryEvent(round=0, actor="logistics", message=reason)]
        return {"status": PlanStatus.NEGOTIATION_FAILED, "failure_reason": reason, "history": history, "price_bias": None}

    remaining = _remaining_categories(state)
    if not remaining:
        # Everything is locked in (or skipped) — hand off to Financial for the one
        # authoritative check. Called directly rather than as a separate graph node:
        # by construction (every option offered was pre-verified against a live
        # reserve calculation) this should always approve; if it somehow doesn't,
        # Financial's own status/message still explains why rather than this code
        # pretending to handle a case that shouldn't be reachable.
        from app.agents.financial import financial_node

        return financial_node({**state, "proposal": proposal, "history": history, "price_bias": None})

    category = remaining[0]
    other_remaining = remaining[1:]
    spent = sum(li.subtotal for li in line_items)
    budget_left = task_spec.budget - spent
    # Only essential categories need money held back: an optional one that no longer
    # fits is skipped automatically further down, so the plan still always completes.
    essentials = essential_for(task_spec.event_kind)
    other_remaining = [c for c in other_remaining if c in essentials]
    reserve = _reserve_for(other_remaining, task_spec)

    candidates = get_candidates(category, task_spec)
    tried_ids = tried.get(category.value, [])
    never_tried = [v for v in candidates if v.id not in tried_ids]
    reserve_without_catering = (
        _reserve_for([c for c in other_remaining if c != VendorCategory.CATERING], task_spec)
        if VendorCategory.CATERING in other_remaining
        else reserve
    )
    affordable = [
        v
        for v in never_tried
        if v.cost_for(task_spec.guest_count) + (reserve_without_catering if v.includes_catering else reserve)
        <= budget_left
    ]
    # True when every real candidate has already been shown/tried — a "you've seen
    # it all" situation, not a budget problem. Distinct because it can now be
    # reached mid-picker too (a "show me different options" request excludes what
    # was just shown — see store.py's _reroll_current_category), where a small
    # catalog (e.g. a city with only 3 venues) can exhaust itself in one round,
    # and the honest reason is nothing to do with affordability.
    exhausted = bool(candidates) and not never_tried

    if affordable:
        # Stated preferences narrow the options to the vendors that match them; when none
        # in budget match, every option stays and the trace says so instead of pretending.
        shown, applied, matched = filter_by_preferences(affordable, task_spec.preferences, category)
        options = _select_options(shown, task_spec, price_bias=price_bias)
        category_options = [
            CategoryOption(vendor=v, description=describe_vendor(v, task_spec.currency)) for v in options
        ]
        note = ""
        if applied and matched:
            note = f" matching {', '.join(applied)}"
        elif applied:
            note = f"; none in budget matched {', '.join(applied)}, so these are the closest available"
        history = history + [
            HistoryEvent(round=0, actor="logistics", message=f"Offering {len(options)} option(s) for {category.value}{note}.")
        ]
        return {
            "status": PlanStatus.CHOOSING_VENDOR,
            "choosing_category": category.value,
            "category_options": category_options,
            "proposal": proposal,
            "history": history,
            "price_bias": None,
        }

    # Nothing affordable for this category.
    if not any(li.is_vendor for li in line_items):
        # Nothing committed yet — a structural infeasibility, not a "pick again."
        reason = _structural_failure(category, candidates, task_spec, exhausted)
        history = history + [HistoryEvent(round=0, actor="logistics", message=reason)]
        return {"status": PlanStatus.NEGOTIATION_FAILED, "failure_reason": reason, "history": history, "price_bias": None}

    if category not in essential_for(task_spec.event_kind):
        # Auto-skip an optional category that simply has nothing left to offer.
        skipped = state.get("skipped_categories", []) + [category.value]
        skip_reason = (
            f"You've seen every {category.value} option within budget — skipping, nothing new left to show."
            if exhausted
            else f"No option for {category.value} within budget — skipping."
        )
        history = history + [HistoryEvent(round=0, actor="logistics", message=skip_reason)]
        return {
            "skipped_categories": skipped,
            "interaction_count": interaction_count + 1,
            "history": history,
            "status": PlanStatus.NEGOTIATING,
            "choosing_category": None,
            "category_options": None,
            "price_bias": None,
        }

    # Essential category (catering) with nothing left — the real cause is an
    # earlier, already-locked pick that ate too much. Name it and reopen it,
    # rather than asking the user to retry the category that was never the
    # problem (this is the "reopen" edge case from the design discussion).
    culprit = max((li for li in line_items if li.is_vendor and li.negotiable), key=lambda li: li.subtotal)
    new_line_items = [li for li in line_items if not (li.is_vendor and li.category == culprit.category)]
    new_tried = {**tried, culprit.category.value: [*tried.get(culprit.category.value, []), culprit.vendor_id]}
    new_proposal = with_running_total(proposal.model_copy(update={"line_items": new_line_items}))
    history = history + [
        HistoryEvent(
            round=0,
            actor="logistics",
            message=(
                f"No option for {category.value} within budget — reopening {culprit.category.value} "
                f"({culprit.vendor_name}) to free up room."
            ),
        )
    ]
    return {
        "proposal": new_proposal,
        "tried_vendor_ids": new_tried,
        "interaction_count": interaction_count + 1,
        "history": history,
        "status": PlanStatus.NEGOTIATING,
        "choosing_category": None,
        "category_options": None,
        "price_bias": None,
    }
