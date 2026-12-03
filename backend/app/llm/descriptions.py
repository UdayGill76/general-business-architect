"""Deterministic, template-based vendor descriptions for interactive category
selection (see app/agents/logistics.py's offer_next_category). Built entirely from
fields already on every Vendor (rating, tags, capacity, price) — no LLM call, so
offering options never adds per-option latency or cost, consistent with Logistics
staying deterministic elsewhere in this codebase.
"""

from app.models.schemas import Vendor

_CURRENCY_SYMBOLS = {"INR": "₹"}


def _format_amount(amount: float, currency: str) -> str:
    n = int(round(amount))
    if currency != "INR":
        return f"{n:,d}"

    # Indian digit grouping (lakh/crore style: last 3 digits, then pairs) — matches
    # frontend/src/utils.js's formatCurrency, the convention used everywhere else
    # money is shown in this app.
    sign, digits = ("-", str(-n)) if n < 0 else ("", str(n))
    if len(digits) <= 3:
        return sign + digits
    last3, rest = digits[-3:], digits[:-3]
    groups = []
    while len(rest) > 2:
        groups.insert(0, rest[-2:])
        rest = rest[:-2]
    if rest:
        groups.insert(0, rest)
    return sign + ",".join([*groups, last3])


def describe_vendor(vendor: Vendor, currency: str = "INR") -> str:
    symbol = _CURRENCY_SYMBOLS.get(currency, f"{currency} ")
    unit = "/plate" if vendor.includes_catering else ("/guest" if vendor.pricing_unit == "per_guest" else " flat")
    if vendor.price_basis == "range" and vendor.unit_cost_low is not None and vendor.unit_cost_high is not None:
        low = _format_amount(vendor.unit_cost_low, currency)
        high = _format_amount(vendor.unit_cost_high, currency)
        price = f"{symbol}{low}–{high}{unit} (range, no listed price found)"
    else:
        price = f"{symbol}{_format_amount(vendor.unit_cost, currency)}{unit}"
        if vendor.price_note:
            price += f" ({vendor.price_note})"

    parts = [f"{vendor.rating:.1f}★"] if vendor.rating > 0 else []
    if vendor.tags:
        parts.append(", ".join(vendor.tags))
    if vendor.capacity:
        parts.append(f"seats up to {vendor.capacity}")
    if vendor.includes_catering:
        parts.append("food included")
    parts.append(price)
    if vendor.price_basis == "listed" and vendor.price_source:
        checked = f", checked {vendor.price_checked_on}" if vendor.price_checked_on else ""
        parts.append(f"listed on {vendor.price_source}{checked}")

    return " · ".join(parts)
