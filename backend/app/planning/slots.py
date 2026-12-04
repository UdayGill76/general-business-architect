"""Stops on the route when an event has several functions (a wedding's Haldi, Sangeet,
Wedding and Reception, a two-day conference, a three-day fest).

A slot is one thing to buy: a vendor category, for one function or for the whole event.
Each function needs its own venue, food, decor and sound; a photographer, the printing
and the cake are booked once for the whole event. A function held at home needs no
venue.

With a single function every slot is just its category, and its key is the category
name ("venue"), exactly as before multi-function planning existed. So single-function
plans, their saved state and their tests behave the same as before. With several
functions a per-function slot's key is "venue@sangeet".

Every amount here comes from the same listed price and cost_for() arithmetic the rest
of Logistics uses. Nothing is estimated by a model (SRS: deterministic budget logic).
"""

from dataclasses import dataclass
from typing import Optional

from app.models.schemas import EventFunction, ProposalLineItem, TaskSpec, Vendor, VendorCategory as C, VenueType
from app.planning.templates import categories_for

# Booked once for the whole event, however many functions it has.
SHARED = {C.PHOTOGRAPHY, C.PRINTING, C.CAKE}
# Photographers list a day rate ("per day", or a "starting price" for a day's shoot), so a
# photographer covering three days of functions costs three day rates.
PER_DAY = {C.PHOTOGRAPHY}


@dataclass(frozen=True)
class Slot:
    category: C
    function_id: Optional[str] = None

    @property
    def key(self) -> str:
        return f"{self.category.value}@{self.function_id}" if self.function_id else self.category.value

    @staticmethod
    def parse(key: str) -> "Slot":
        category, _, function_id = key.partition("@")
        return Slot(C(category), function_id or None)


def is_multi(task_spec: TaskSpec) -> bool:
    return len(task_spec.functions) > 1


def function_by_id(task_spec: TaskSpec, function_id: Optional[str]) -> Optional[EventFunction]:
    return next((f for f in task_spec.functions if f.id == function_id), None)


def slots_for(task_spec: TaskSpec) -> list[Slot]:
    """Every stop for this event, in the order they are offered: each function's own
    stops in turn (venue first, since a banquet price can include the food), then the
    shared stops once at the end."""
    categories = categories_for(task_spec.event_kind)
    if not is_multi(task_spec):
        return [Slot(c) for c in categories]
    slots = [
        Slot(c, f.id)
        for f in task_spec.functions
        for c in categories
        if c not in SHARED and not (c == C.VENUE and f.venue_type == VenueType.RESIDENCE)
    ]
    return slots + [Slot(c) for c in categories if c in SHARED]


def event_days(task_spec: TaskSpec) -> int:
    """Distinct days the functions fall on. A function without a date counts as its own
    day, so an undated three-function plan is priced as three days."""
    dated = {f.date for f in task_spec.functions if f.date}
    undated = sum(1 for f in task_spec.functions if not f.date)
    return max(1, len(dated) + undated)


def slot_spec(task_spec: TaskSpec, slot: Slot) -> TaskSpec:
    """The task spec as seen from one slot: a function's own guest count, venue type and
    date, so vendor search, capacity and per-plate prices are for that function. Shared
    slots are sized for the largest function."""
    if not is_multi(task_spec):
        return task_spec
    function = function_by_id(task_spec, slot.function_id)
    if function is None:
        guests = max((f.guest_count or task_spec.guest_count) for f in task_spec.functions)
        return task_spec.model_copy(update={"guest_count": guests})
    return task_spec.model_copy(update={
        "guest_count": function.guest_count or task_spec.guest_count,
        "venue_type": function.venue_type or task_spec.venue_type,
        "date": function.date or task_spec.date,
    })


def multiplier(task_spec: TaskSpec, slot: Slot) -> int:
    if is_multi(task_spec) and slot.function_id is None and slot.category in PER_DAY:
        return event_days(task_spec)
    return 1


def slot_cost(vendor: Vendor, task_spec: TaskSpec, slot: Slot) -> float:
    spec = slot_spec(task_spec, slot)
    return round(vendor.cost_for(spec.guest_count) * multiplier(task_spec, slot), 2)


def slot_of(line_item: ProposalLineItem, task_spec: TaskSpec) -> Slot:
    if not is_multi(task_spec) or line_item.category in SHARED:
        return Slot(line_item.category)
    return Slot(line_item.category, line_item.function_id)


def slot_label(task_spec: TaskSpec, key: Optional[str]) -> Optional[str]:
    """The function name a stop belongs to, for headings like "Sangeet · Venue"."""
    if not key:
        return None
    try:
        slot = Slot.parse(key)
    except ValueError:
        return None
    function = function_by_id(task_spec, slot.function_id)
    return function.name if function else None


def matches(key: str, names: set[str]) -> bool:
    """A request naming a category ("cheaper decor") covers that category at every
    function; naming an exact stop ("decor@sangeet") covers only that one."""
    return key in names or Slot.parse(key).category.value in names
