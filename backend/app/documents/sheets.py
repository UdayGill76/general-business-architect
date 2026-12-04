import csv
import html
import io
import math
from datetime import date, timedelta
from typing import Optional

from app.compliance.engine import NOTICE
from app.data.vendor_service import get_vendor_by_id
from app.models.schemas import (
    ComplianceReport,
    ComplianceStatus,
    EventType,
    GiftPlan,
    Household,
    InviteMode,
    Proposal,
    TaskSpec,
    VendorCategory,
    VenueType,
)
from app.planning.gifting import FUNDER_LABEL, household_items
from app.planning.guests import TIER_DESCRIPTIONS


def money(amount: float, currency: str = "INR") -> str:
    return f"{currency} {amount:,.0f}"


def _date(value: Optional[str]) -> Optional[date]:
    try:
        return date.fromisoformat(value) if value else None
    except ValueError:
        return None


def _offset(anchor: Optional[date], days: int) -> str:
    return (anchor - timedelta(days=days)).isoformat() if anchor else f"{days} days before the event"


def cost_breakdown(task_spec: TaskSpec, proposal: Proposal, totals: dict[str, float]) -> str:
    currency = task_spec.currency
    names = {f.id: f.name for f in task_spec.functions}
    multi = len(task_spec.functions) > 1
    if multi:
        lines = ["# Cost breakdown", "", "| Function | Kind | Item | Qty | Amount | Negotiable |", "|---|---|---|---|---|---|"]
    else:
        lines = ["# Cost breakdown", "", "| Kind | Item | Qty | Amount | Negotiable |", "|---|---|---|---|---|"]
    for li in proposal.line_items:
        kind = li.category.value if li.is_vendor else li.kind.value
        row = f"| {kind} | {li.display_name} | {li.quantity} | {money(li.subtotal, currency)} | {'yes' if li.negotiable else 'no'} |"
        if multi:
            row = f"| {names.get(li.function_id, 'Whole event')} " + row
        lines.append(row)
    if multi:
        # Vendor spend per function; shared vendors, fees, gifts and the buffer are the
        # "Whole event" row.
        by_function: dict[str, float] = {}
        for li in proposal.line_items:
            key = names.get(li.function_id, "Whole event") if li.is_vendor else "Whole event"
            by_function[key] = by_function.get(key, 0.0) + li.subtotal
        lines += ["", "## By function", "", "| Function | Amount |", "|---|---|"]
        for name in [*(f.name for f in task_spec.functions), "Whole event"]:
            if name in by_function:
                lines.append(f"| {name} | {money(by_function[name], currency)} |")
    lines += [
        "",
        f"**Total:** {money(proposal.total_cost, currency)} of {money(task_spec.budget, currency)} budget "
        f"({money(task_spec.budget - proposal.total_cost, currency)} left).",
        "",
        "Gift and mithai prices marked 'estimate' are GEP estimates, not quotes.",
    ]
    if totals:
        lines += ["", "## Who pays", "", "| Party | Amount |", "|---|---|"]
        for party, amount in sorted(totals.items()):
            lines.append(f"| {FUNDER_LABEL.get(party, party)} | {money(amount, currency)} |")
    return "\n".join(lines) + "\n"


def roadmap(task_spec: TaskSpec, report: Optional[ComplianceReport], guests: list[Household]) -> str:
    dated_functions = sorted((f for f in task_spec.functions if f.date), key=lambda f: f.date)
    first = _date(dated_functions[0].date) if dated_functions else _date(task_spec.date)
    last = _date(dated_functions[-1].date) if dated_functions else _date(task_spec.date)
    wedding = task_spec.event_type == EventType.WEDDING
    rows: list[tuple[str, str, str]] = []

    rows.append(("Now", "Agree the total budget and who funds which function; keep the contingency buffer untouched.", "Planning"))
    rows.append(("Now", "Finalise the dates and book the venue first: capacity, indoor/outdoor options and rooms decide everything else.", "Planning"))
    rows.append(("Now", "Lock high-demand vendors early: catering, photography/videography, decor, makeup, DJ/band.", "Vendors"))
    if wedding:
        rows.append(("Before invites are printed", "Family meeting between elders of both sides on rituals (Roka, Tilak, Haldi, Mehendi), ceremony traditions and gift expectations (shagun/vyavahar).", "Family"))
        rows.append((f"{_offset(first, 180)} to {_offset(first, 120)}", "Order bride and groom outfits (4 to 6 months ahead) to leave time for embroidery and fittings.", "Attire"))
    rows.append((f"{_offset(first, 60)} to {_offset(first, 45)}", "Verify local rules with each issuing authority and start permit applications (rules vary by state, religion and venue type).", "Legal"))

    if report:
        for item in report.items:
            if item.status not in (ComplianceStatus.REQUIRED, ComplianceStatus.UNDETERMINED):
                continue
            label = item.name + (f" ({item.function_name})" if item.function_name else "")
            if item.deadline:
                rows.append((item.deadline, f"{label}: act by this date. {item.lead_time_note or ''}".strip(), "Legal"))
            elif item.lead_time_note and "after the ceremony" in item.lead_time_note.lower():
                rows.append((f"After {last.isoformat() if last else 'the ceremony'}", f"{label}: {item.lead_time_note}", "Legal"))
            else:
                rows.append((f"Before {first.isoformat() if first else 'the event'}", f"{label}: no official lead time found; apply early.", "Legal"))

    if wedding:
        rows.append(("Once cards are approved", "First invitation to the family deity/temple and to grandparents or eldest relatives.", "Invites"))
        rows.append(("Then", "In-person visits with card and mithai to close relatives, elders and VIPs; e-invites to colleagues and distant friends.", "Invites"))
    if any(f.venue_type == VenueType.RESIDENCE for f in task_spec.functions) or task_spec.venue_type == VenueType.RESIDENCE:
        rows.append(("Before the function at home", "Give neighbours and the RWA the notice letter (late-night dhol, tents).", "Community"))
    if any(h.out_of_town for h in guests):
        rows.append(("Once RSVPs are in", "Confirm hotel room blocks, airport/station transfers and local shuttles for out-of-town guests.", "Hospitality"))
    for function in dated_functions:
        rows.append((function.date, f"{function.name}: hospitality desk open; point persons look after elders and VIPs.", "Day of"))
    rows.append((f"After {last.isoformat() if last else 'the event'}", "Send personalised thank-you notes to guests, elders and key vendors.", "After"))

    def sort_key(row):
        when = _date(row[0][:10])
        return (0, "") if row[0] == "Now" else ((1, when.isoformat()) if when else (2, row[0]))

    dated = [r for r in rows if r[0] == "Now"] + sorted([r for r in rows if r[0] != "Now"], key=sort_key)
    lines = ["# Execution roadmap", "", f"> {NOTICE}", ""]
    if not first:
        lines += ["No event date is set, so milestones are shown relative to the event.", ""]
    lines += ["| When | What | Area |", "|---|---|---|"] + [f"| {w} | {what} | {area} |" for w, what, area in dated]
    return "\n".join(lines) + "\n"


def guest_list_csv(guests: list[Household], plan: Optional[GiftPlan]) -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["household", "salutation", "side", "tier", "members", "functions", "invite_mode", "gifts_and_mithai",
                     "veg", "jain", "halal", "non_veg", "non_alcoholic", "vip", "elder", "point_person", "out_of_town", "arrival"])
    for h in guests:
        items = "; ".join(household_items(h, plan)) if plan else ""
        writer.writerow([h.name, h.salutation or "", h.side.value, h.tier.value, h.members, ";".join(h.functions) or "all",
                         h.invite_mode.value, items, h.dietary.veg, h.dietary.jain, h.dietary.halal, h.dietary.non_veg,
                         h.dietary.non_alcoholic, "yes" if h.vip else "", "yes" if h.elder else "", h.point_person or "",
                         "yes" if h.out_of_town else "", h.arrival or ""])
    return out.getvalue()


def guest_list_by_function(task_spec: TaskSpec, guests: list[Household], plan: Optional[GiftPlan]) -> str:
    lines = ["# Guest list by function and invite mode", ""]
    lines += ["| Tier | Meaning |", "|---|---|"] + [f"| {t.value} | {d} |" for t, d in TIER_DESCRIPTIONS.items()]
    for function in task_spec.functions:
        invited = [h for h in guests if h.invited_to(function.id)]
        people = sum(h.members for h in invited)
        lines += ["", f"## {function.name}" + (f" ({function.date})" if function.date else ""),
                  "", f"{len(invited)} households, {people} people.", ""]
        for mode in InviteMode:
            group = [h for h in invited if h.invite_mode == mode]
            if not group:
                continue
            lines += [f"### {'In person (card and mithai)' if mode == InviteMode.IN_PERSON else 'Digital invite'}", "",
                      "| Household | Tier | People | Gifts and mithai |", "|---|---|---|---|"]
            for h in sorted(group, key=lambda h: (h.tier.value, h.name)):
                items = ", ".join(household_items(h, plan)) if plan else ""
                lines.append(f"| {h.salutation or h.name} | {h.tier.value} | {h.members} | {items} |")
            lines.append("")
        totals = {k: sum(getattr(h.dietary, k) for h in invited) for k in ("veg", "jain", "halal", "non_veg", "non_alcoholic")}
        lines.append("Dietary counts: " + ", ".join(f"{k.replace('_', '-')} {v}" for k, v in totals.items()))
    if task_spec.guest_count and guests:
        total = sum(h.members for h in guests)
        if total != task_spec.guest_count:
            lines += ["", f"**Note:** the guest list has {total} people but the plan was priced for {task_spec.guest_count} guests. "
                      "Per-guest vendor costs (catering, decor) may need re-quoting."]
    return "\n".join(lines) + "\n"


def point_person_sheet(guests: list[Household]) -> str:
    lines = ["# Point persons for elders and VIPs", "",
             "Each elder or VIP household has a named family member who greets, seats and looks after them.", "",
             "| Household | Elder | VIP | People | Point person |", "|---|---|---|---|---|"]
    special = [h for h in guests if h.vip or h.elder]
    for h in special:
        lines.append(f"| {h.salutation or h.name} | {'yes' if h.elder else ''} | {'yes' if h.vip else ''} | {h.members} | "
                     f"{h.point_person or '**not assigned**'} |")
    unassigned = [h for h in special if not h.point_person]
    if unassigned:
        lines += ["", f"**{len(unassigned)} elder/VIP household(s) still need a point person.**"]
    if not special:
        lines += ["", "No households are marked as elder or VIP yet."]
    return "\n".join(lines) + "\n"


def hospitality_sheet(guests: list[Household]) -> str:
    outside = [h for h in guests if h.out_of_town]
    people = sum(h.members for h in outside)
    rooms = sum(math.ceil(h.members / 2) for h in outside)
    lines = ["# Hospitality desk", "",
             f"Out-of-town households: {len(outside)} ({people} people).",
             f"Estimated rooms for the hotel block: {rooms} (assumes 2 people per room; adjust per family).",
             f"Households needing airport/station pickup: {sum(1 for h in outside if h.arrival)}.", "",
             "| Household | People | Arrival | Point person | Checked in |", "|---|---|---|---|---|"]
    for h in outside:
        lines.append(f"| {h.salutation or h.name} | {h.members} | {h.arrival or 'not given'} | {h.point_person or ''} | [ ] |")
    return "\n".join(lines) + "\n"


SIGNS = [
    ("veg", "Vegetarian", "शाकाहारी", "#2e7d32"),
    ("jain", "Jain", "जैन", "#6d4c41"),
    ("halal", "Halal", "हलाल", "#00695c"),
    ("non_veg", "Non-vegetarian", "मांसाहारी", "#b71c1c"),
    ("non_alcoholic", "Non-alcoholic zone", "मद्य-रहित क्षेत्र", "#1565c0"),
]


def menu_signage_html(guests: list[Household]) -> str:
    counts = {k: sum(getattr(h.dietary, k) for h in guests) for k, *_ in SIGNS}
    show = [s for s in SIGNS if counts[s[0]] > 0] or SIGNS
    cards = "\n".join(
        f'<section class="sign" style="--c:{color}"><p class="en">{html.escape(en)}</p><p class="hi">{html.escape(hi)}</p>'
        f'<p class="counter">Counter</p></section>'
        for _, en, hi, color in show
    )
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Menu signage</title>
<style>
@page {{ size: A5 landscape; margin: 0; }}
body {{ margin: 0; font-family: "Noto Sans", "Nirmala UI", "Mangal", sans-serif; }}
.sign {{ width: 210mm; height: 148mm; box-sizing: border-box; display: flex; flex-direction: column; justify-content: center;
  align-items: center; border: 6mm solid var(--c); page-break-after: always; }}
.en {{ font-size: 44pt; font-weight: 700; color: var(--c); margin: 0; }}
.hi {{ font-size: 36pt; margin: 6mm 0 0; color: #222; }}
.counter {{ font-size: 14pt; letter-spacing: .3em; text-transform: uppercase; color: #555; margin-top: 10mm; }}
</style></head><body>
{cards}
</body></html>
"""


def rwa_notice(task_spec: TaskSpec, profile: dict[str, str]) -> Optional[str]:
    at_home = [f for f in task_spec.functions if f.venue_type == VenueType.RESIDENCE]
    if not at_home and task_spec.venue_type != VenueType.RESIDENCE:
        return None
    at_home = at_home or task_spec.functions
    host = profile.get("host.full_name") or "________________"
    address = profile.get("host.address") or "________________"
    rwa = profile.get("rwa.name") or "________________"
    lines = [
        f"To: The Secretary, {rwa}",
        "",
        f"Subject: Family {task_spec.occasion} at {address}",
        "",
        "Dear Neighbours,",
        "",
        f"We are hosting our family's {task_spec.occasion} at home and wanted to let you know in advance.",
        "",
    ]
    for f in at_home:
        extras = []
        if f.temporary_structure:
            extras.append("a tent/pandal")
        if f.music:
            extras.append("music (" + ", ".join(m.value.replace("_", " ") for m in f.music) + ")")
        if f.generator:
            extras.append("a generator")
        lines.append(f"- {f.name}: {f.date or '(date)'}, from ____ to ____" + (f"; there will be {', '.join(extras)}" if extras else ""))
    lines += [
        "",
        "We will follow the applicable noise rules, including the night-time limits, keep entrances and parking clear, "
        "and clean up promptly afterwards. If anything causes you inconvenience, please call us directly.",
        "",
        "Warm regards,",
        host,
        f"Phone: {profile.get('host.phone') or '________________'}",
    ]
    return "\n".join(lines) + "\n"


def vendor_checklist(proposal: Proposal, report: Optional[ComplianceReport], task_spec: TaskSpec) -> str:
    lines = ["# Vendor checklist", "", f"> {NOTICE}", ""]
    for li in proposal.line_items:
        if not li.is_vendor:
            continue
        vendor = get_vendor_by_id(li.vendor_id)
        lines += [f"## {li.vendor_name} ({li.category.value})", "", "- [ ] Written quote matches the plan: " + money(li.subtotal, task_spec.currency),
                  "- [ ] Contract signed, dates and timings confirmed", "- [ ] Advance paid and receipt kept"]
        if li.category == VendorCategory.CATERING:
            lines += ["- [ ] Caterer's FSSAI licence/registration number: ____________",
                      "- [ ] Number checked with FoSCoS 'FBO Search' (https://foscos.fssai.gov.in/)",
                      "- [ ] Separate, labelled counters agreed for veg / Jain / halal / non-veg as needed"]
        if li.category == VendorCategory.VENUE:
            held = ", ".join(vendor.licences) if vendor and vendor.licences else "none recorded"
            lines += [f"- [ ] Licences the venue says it holds: {held}. Get written proof of each.",
                      "- [ ] Valid fire NOC for the hall/auditorium (Delhi Fire Service advises checking this)"]
            if any(i.entry_id == "dl.liquor.p10" and i.status == ComplianceStatus.EXEMPT for i in (report.items if report else [])):
                lines.append("- [ ] Written proof of the venue's liquor licence (GEP did not reserve a P-10 fee because of it)")
        if li.category == VendorCategory.ENTERTAINMENT:
            lines += ["- [ ] Ask which music licences the DJ/band holds (PPL / IPRS) and keep copies",
                      "- [ ] Agree to stop amplified sound by the local night-time limit"]
        if li.category == VendorCategory.PHOTOGRAPHY and any(f.drone for f in task_spec.functions):
            lines += ["- [ ] Drone operator's DGCA remote pilot licence", "- [ ] Venue checked on the Digital Sky airspace map"]
        lines.append("")
    return "\n".join(lines) + "\n"


def thank_you_templates(task_spec: TaskSpec) -> str:
    occasion = task_spec.occasion
    return f"""# Thank-you note templates

## Guests
Dear [Name],

Thank you for being part of our {occasion}. Your presence and blessings made the day truly special for our whole family. We hope to see you again soon.

With love,
[Your names]

प्रिय [नाम], हमारे {occasion} में शामिल होकर आपने हमारी खुशी दोगुनी कर दी। आपके आशीर्वाद के लिए हृदय से धन्यवाद।

## Elders
Respected [Name] ji,

Your blessings mean the world to us. Thank you for gracing our {occasion} and guiding the family through every ritual. We seek your blessings always.

With respect,
[Your names]

आदरणीय [नाम] जी, आपके आशीर्वाद और मार्गदर्शन के लिए हम सदा आभारी रहेंगे। सादर प्रणाम।

## Vendors
Dear [Vendor name],

Thank you and your team for your work at our {occasion}. [Specific thing they did well]. We would be glad to recommend you.

Regards,
[Your names]
"""
