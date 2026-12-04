"""Answers a question typed in the chat, from the right source for its kind:

- plan, savings, compare, guests: the plan and the listed prices, in plain arithmetic
- quantities: the calculators (app/qa/calculators.py)
- permits: the plan's compliance report and GEP's permit registry
- vendor: the vendor's own page (app/qa/vendor_pages.py), read by the LLM when available
- timing: typical booking lead times and the plan's permit deadlines
- weather, etiquette: the LLM's general knowledge, labelled as general guidance
- help: a short guide to the app

No answer puts a number into the plan. An answer can offer a follow-up (show cheaper
options, change a category), and that goes through the normal flow."""

import json
import re
from datetime import date, timedelta
from statistics import median

from app.models.schemas import VendorCategory
from app.money import inr
from app.qa import calculators
from app.qa.models import Answer, AnswerAction, AnswerRow
from app.qa.router import calculator_for, classify_with_llm, route
from app.qa.vendor_pages import page_text, snippets

AGENT_FOR_GROUP = {
    "plan": "financial", "savings": "financial", "compare": "financial", "quantities": "logistics",
    "vendor": "logistics", "permits": "compliance", "timing": "documentation", "guests": "documentation",
    "help": "orchestrator", "weather": "orchestrator", "etiquette": "orchestrator",
}
CATEGORY_LABELS = {
    "venue": "venue", "catering": "caterer", "photography": "photographer", "decor": "decorator",
    "entertainment": "entertainment", "av_sound": "sound and AV", "cake": "cake", "pandit": "pandit",
    "security": "security", "printing": "printing",
}
CATEGORY_WORDS = {
    "venue": ("venue", "hall", "banquet", "lawn", "hotel", "resort", "farmhouse", "place"),
    "catering": ("caterer", "catering", "food", "menu"),
    "photography": ("photographer", "photography", "photos", "video", "album"),
    "decor": ("decorator", "decor", "decoration", "flowers"),
    "entertainment": ("dj", "band", "music", "entertainment", "singer"),
    "av_sound": ("sound", "speakers", "projector", "mic", "av"),
    "cake": ("cake",), "pandit": ("pandit", "priest", "samagri"), "security": ("security", "bouncers"),
    "printing": ("printing", "invitations", "kits", "badges"),
}


def _v(x):
    return x.value if hasattr(x, "value") else x


def _guests_in(message: str) -> int | None:
    m = re.search(r"(\d[\d,]*)\s*(?:people|guests|pax|persons|attendees|delegates|students|ppl)\b", message, re.I)
    if not m:
        m = re.search(r"\bfor (?:about |around )?(\d[\d,]*)\b", message, re.I)
    return int(m.group(1).replace(",", "")) if m else None


def _hours_in(message: str) -> float | None:
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:hours|hrs|hour|hr)\b", message, re.I)
    return float(m.group(1)) if m else None


def _vendor_lines(state) -> list:
    proposal = state.get("proposal")
    return [li for li in (proposal.line_items if proposal else []) if _v(li.kind) == "vendor"]


def _category_in(message: str) -> str | None:
    lower = message.lower()
    for category, words in CATEGORY_WORDS.items():
        if any(re.search(rf"\b{re.escape(w)}\b", lower) for w in words):
            return category
    return None


def _llm():
    from app.llm.provider import get_llm_provider

    return get_llm_provider()


def _guidance(question: str, state, topic: str) -> str | None:
    spec = state.get("task_spec")
    context = ""
    if spec is not None:
        context = f"The event: {spec.occasion}, {spec.guest_count} guests, in {spec.city or 'India'}"
        context += f", on {spec.date}." if spec.date else "."
    system = (
        "You are a helpful event planner in India. Answer the question in at most 110 words, plainly, with "
        "practical guidance. Say when something varies by family, region or community. Do not state prices, "
        "fees or legal requirements as facts, and do not name vendors. " + topic
    )
    try:
        return _llm().complete(system, f"{context}\nQuestion: {question}", json_mode=False)
    except Exception:
        return None


# ---------------------------------------------------------------- the eleven groups


def answer_quantities(q: str, state, calc_id: str | None, overrides: dict | None = None) -> Answer:
    calc_id = calc_id or calculator_for(q) or "food"
    spec = state.get("task_spec")
    values = dict(overrides or {})
    guests = _guests_in(q) or (spec.guest_count if spec else None)
    if guests and "guests" not in values:
        values["guests"] = guests
    if calc_id == "alcohol" and _hours_in(q) and "hours" not in values:
        values["hours"] = _hours_in(q)
    if calc_id == "rooms" and "out_of_town" not in values:
        households = state.get("guests") or []
        away = sum(h.members for h in households if h.out_of_town)
        if away:
            values["out_of_town"] = away
    if calc_id == "generator" and "sound_kw" not in values and spec is not None:
        music = any(f.music for f in spec.functions)
        values["sound_kw"] = 5 if music or "dj" in (spec.raw_request or "").lower() else 2
    rows, text, assumptions = calculators.run(calc_id, values)
    actions = []
    if calc_id == "alcohol":
        actions.append(AnswerAction(kind="open_tab", label="See the liquor permit rules", tab="permits"))
    return Answer(question=q, group="quantities", agent="logistics", text=text + " Change the assumptions below "
                  "to fit your event.", source_kind="estimate", rows=rows, assumptions=assumptions,
                  calculator=calc_id, actions=actions)


def _why(q: str, state, category: str) -> Answer:
    """Why a category is, or isn't, in the plan, from the plan itself."""
    from app.planning.templates import categories_for

    spec = state.get("task_spec")
    lines = _vendor_lines(state)
    noun = CATEGORY_LABELS.get(category, category)
    line = next((li for li in lines if _v(li.category) == category), None)
    with_food = next((li for li in lines if li.includes_catering), None)
    status = _v(state.get("status"))

    def done(text, actions=None):
        return Answer(question=q, group="plan", agent="logistics", source_kind="plan", text=text, actions=actions or [])

    provided = (spec.provided if spec else {}).get(category)
    if line is None and provided:
        from app.planning.provided import NOT_NEEDED

        return done(f"You said you don't need a {noun}, so Logistics skipped it." if provided == NOT_NEEDED else
                    f"You already have the {noun} ({provided}), so Logistics skipped it and it adds nothing to the budget.")
    if category == "catering" and line is None and with_food is not None:
        per_plate = f"{inr(with_food.unit_cost)} per plate" if with_food.pricing_unit == "per_guest" else inr(with_food.unit_cost)
        return done(
            f"Catering wasn't added because {with_food.vendor_name}'s price ({per_plate}, {inr(with_food.subtotal)} for "
            f"{spec.guest_count if spec else 'your'} guests) already includes food, so a separate caterer would pay for the "
            f"food twice. If you'd rather use an outside caterer, say so and I'll check whether {with_food.vendor_name} "
            "allows it.",
            [AnswerAction(kind="message", label="Use an outside caterer instead", message="I'd like outside catering")]
            if status in ("choosing_vendor", "awaiting_approval") else [])
    if line is None and category in (state.get("skipped_categories") or []):
        actions = ([AnswerAction(kind="change_category", label=f"Bring back the {noun}", category=category)]
                   if status == "awaiting_approval" else [])
        return done(f"The {noun} was skipped: either 'None of these' was chosen, or no listed option fit what was "
                    "left of the budget at that point.", actions)
    if line is None and spec is not None and category not in [_v(c) for c in categories_for(spec.event_kind)]:
        return done(f"A {_v(spec.event_kind).replace('_', ' ')} plan doesn't include a {noun} by default. "
                    f"Say “add a {noun}” to the event description if you want one.")
    if line is None:
        return done(f"The {noun} hasn't come up yet; Logistics offers it after the choices before it.")
    if line.price_basis == "range":
        return done(f"{line.vendor_name} is planned at {inr(line.subtotal)}, the middle of a price range, because no "
                    f"published price was found for it ({line.price_note or 'range for this city'}).")
    return done(f"{line.vendor_name} is in the plan because it was picked from the options Logistics offered; its "
                f"listed price makes it {inr(line.subtotal)} for this event.")


def answer_plan(q: str, state) -> Answer:
    spec, proposal = state.get("task_spec"), state.get("proposal")
    if not proposal or not proposal.line_items:
        return Answer(question=q, group="plan", agent="financial", source_kind="plan",
                      text="There are no costs in the plan yet. Once vendors are chosen, I can break the total down.")
    total, budget = proposal.total_cost, proposal.budget or (spec.budget if spec else 0)
    rows = [AnswerRow(label=(li.vendor_name or li.label or _v(li.kind)).strip(),
                      value=inr(li.subtotal), note=CATEGORY_LABELS.get(_v(li.category), _v(li.kind)) if li.category else _v(li.kind))
            for li in proposal.line_items]
    lower = q.lower()
    new_guests = None
    m = re.search(r"(\d[\d,]*)\s*(?:guests|people)", lower)
    if m and re.search(r"\b(if|what if|goes? up|go up|increase|reduce|down to|up to)\b", lower):
        new_guests = int(m.group(1).replace(",", ""))
    category = _category_in(q)
    if category and re.search(r"\bwhy\b", lower):
        return _why(q, state, category)
    if new_guests and spec:
        factor = new_guests / max(1, spec.guest_count)
        new_total = sum(li.subtotal * factor if li.pricing_unit == "per_guest" else li.subtotal
                        for li in proposal.line_items)
        text = (f"With {new_guests} guests instead of {spec.guest_count}, the per-guest lines (food and plates) scale, "
                f"so the total would be about {inr(new_total)} against your {inr(budget)} budget"
                + (f", {inr(new_total - budget)} over." if new_total > budget else f", leaving {inr(budget - new_total)}.")
                + " The venue's capacity and the fees would need checking again.")
        actions = [AnswerAction(kind="message", label=f"Re-plan for {new_guests} guests",
                                message=f"Change the guest count to {new_guests}")]
        return Answer(question=q, group="plan", agent="financial", source_kind="plan", text=text, rows=rows,
                      actions=actions)
    if category and re.search(r"\b(drop|remove|skip|without|cut)\b", lower):
        line = next((li for li in _vendor_lines(state) if _v(li.category) == category), None)
        if line:
            after = total - line.subtotal
            text = (f"Dropping {line.vendor_name} ({CATEGORY_LABELS.get(category, category)}) takes {inr(line.subtotal)} off: "
                    f"the total would be {inr(after)}, leaving {inr(budget - after)} of your {inr(budget)} budget.")
            return Answer(question=q, group="plan", agent="financial", source_kind="plan", text=text, rows=rows)
    if re.search(r"\b(biggest|largest|most expensive)\b", lower):
        top = max(proposal.line_items, key=lambda li: li.subtotal)
        share = top.subtotal / total * 100 if total else 0
        text = f"The biggest cost is {top.vendor_name or top.label} at {inr(top.subtotal)}, about {share:.0f}% of the total."
        return Answer(question=q, group="plan", agent="financial", source_kind="plan", text=text, rows=rows)
    left = budget - total
    text = (f"The plan comes to {inr(total)} against your {inr(budget)} budget, "
            + (f"leaving {inr(left)}." if left >= 0 else f"{inr(-left)} over.")
            + (f" Some prices are ranges, so it could be {inr(proposal.total_low)} to {inr(proposal.total_high)}."
               if proposal.total_low and proposal.total_high and proposal.total_low != proposal.total_high else ""))
    return Answer(question=q, group="plan", agent="financial", source_kind="plan", text=text, rows=rows)


def _named_vendors(q: str, state) -> list:
    """Vendors the question is about: named ones first, then the category it mentions
    (the chosen vendor, or the options on screen), then everything on screen."""
    from app.data.vendor_service import get_vendor_by_id

    on_screen = [o.vendor for o in (state.get("category_options") or [])]
    chosen = [get_vendor_by_id(li.vendor_id) for li in _vendor_lines(state) if li.vendor_id]
    pool = [v for v in on_screen + chosen if v is not None]
    lower = q.lower()

    def key(name: str) -> str:
        return re.sub(r"\b(the|hotel|banquets?|halls?|resorts?|lawns?)\b|[^a-z0-9 ]", " ", name.lower()).split()

    named = [v for v in pool if any(len(w) > 3 and re.search(rf"\b{re.escape(w)}\b", lower) for w in key(v.name))]
    if named:
        return list({v.id: v for v in named}.values())
    category = _category_in(q)
    if category:
        picked = [v for v in pool if _v(v.category) == category]
        if picked:
            chosen_one = [v for v in chosen if v and _v(v.category) == category]
            return chosen_one or picked
    return on_screen or [v for v in chosen if v is not None and _v(v.category) == "venue"]


def answer_vendor(q: str, state) -> Answer:
    vendors = _named_vendors(q, state)[:3]
    if not vendors:
        return Answer(question=q, group="vendor", agent="logistics", source_kind="plan",
                      text="Which vendor do you mean? Name it, or ask once its options are on screen.")
    pages = []
    for v in vendors:
        text, checked = page_text(v.price_source_url or "")
        pages.append((v, text, checked))
    readable = [(v, t, c) for v, t, c in pages if t]
    if not readable:
        names = ", ".join(v.name for v in vendors)
        return Answer(question=q, group="vendor", agent="logistics", source_kind="vendor_page",
                      source_url=vendors[0].price_source_url,
                      text=f"I couldn't open the listing page for {names} just now, so I can't confirm that. "
                           "Ask the vendor directly, or try again in a minute.")
    system = (
        "Answer the client's question about each vendor using ONLY the page text given for it. Quote numbers exactly "
        "as the page states them. If the page does not say, answer 'The page does not say' for that vendor. "
        'Reply as JSON: {"answers": [{"vendor": name, "answer": one or two sentences}]}'
    )
    payload = {"question": q, "vendors": [{"vendor": v.name, "page_text": t[:6000]} for v, t, _ in readable]}
    raw = None
    try:
        raw = _llm().complete(system, json.dumps(payload, ensure_ascii=False), json_mode=True)
    except Exception:
        raw = None
    rows, used_llm = [], False
    if raw:
        try:
            data = json.loads(re.sub(r"^```(?:json)?|```$", "", raw.strip()).strip())
            for item in data.get("answers", []):
                rows.append(AnswerRow(label=str(item.get("vendor", "")), value=str(item.get("answer", ""))))
            used_llm = bool(rows)
        except (ValueError, TypeError, AttributeError):
            rows = []
    if not rows:
        for v, t, _ in readable:
            lines = snippets(t, q)
            rows.append(AnswerRow(label=v.name, value=" … ".join(lines) if lines else "The page does not mention this."))
    v0, _, checked = readable[0]
    if len(rows) == 1:
        text = rows[0].value
        rows = []
    else:
        text = "Here is what each vendor's own page says."
    if not used_llm:
        text = ("I couldn't read the page with the AI model just now, so these are the lines on the vendor's page "
                "that match your question. " + text) if rows else text
    return Answer(question=q, group="vendor", agent="logistics", source_kind="vendor_page", source_url=v0.price_source_url,
                  checked_on=checked, text=text, rows=rows, used_llm=used_llm)


PERMIT_TOPICS = {
    "liquor": ("alcohol", "liquor", "drinks", "bar", "beer", "whisky", "wine", "cocktail"),
    "sound": ("dj", "music", "loudspeaker", "sound", "band", "speaker", "10 pm", "10pm", "noise"),
    "procession": ("baraat", "procession", "road", "yatra", "rally"),
    "fire": ("pandal", "tent", "fire", "shamiana", "temporary structure"),
    "drone": ("drone",),
    "amusement": ("ticket", "ticketed", "sponsor", "entry fee"),
    "marriage": ("marriage", "registration", "register"),
    "fssai": ("fssai", "food licence", "food license", "caterer licence"),
    "music": ("copyright", "ppl", "iprs", "songs"),
}


def answer_permits(q: str, state) -> Answer:
    lower = q.lower()
    topics = [t for t, words in PERMIT_TOPICS.items() if any(w in lower for w in words)]
    report = state.get("compliance_report")
    items = list(report.items) if report else []

    def matches(text: str) -> bool:
        text = text.lower()
        return any(t in text or any(w in text for w in PERMIT_TOPICS[t]) for t in topics) if topics else True

    hits = [i for i in items if matches(f"{i.entry_id} {i.name} {i.purpose}")]
    rows = [AnswerRow(label=i.name, value=_v(i.status).replace("_", " "),
                      note=(f"fee {inr(i.fee_reserved)}" if i.fee_reserved else "no fee reserved") + f" · {i.authority}")
            for i in hits[:6]]
    extra = []
    if topics:
        from app.compliance.registry import GENERIC_CODE, NATIONAL_CODE, jurisdiction_for_city, load_registry

        spec = state.get("task_spec")
        code, _ = jurisdiction_for_city(spec.city if spec else None, spec.state if spec else None)
        registry = load_registry()
        codes = [NATIONAL_CODE, code if code in registry else GENERIC_CODE]
        in_plan = {i.entry_id for i in items}
        for c in codes:
            for entry in getattr(registry.get(c), "entries", []):
                fits_event = spec is None or spec.event_type in entry.event_types
                if entry.id not in in_plan and fits_event and matches(f"{entry.id} {entry.name} {entry.purpose}"):
                    extra.append(entry)
        for entry in extra[:4]:
            rows.append(AnswerRow(label=entry.name, value="applies if your answers change",
                                  note=f"{entry.authority} · {entry.status}"))
    url = next((i.official_url for i in hits if i.official_url), None) or next(
        (e.official_url for e in extra if e.official_url), None)
    if hits:
        text = (f"{len(hits)} permit{'s' if len(hits) != 1 else ''} in your plan match this. The table shows each one's "
                "status and the fee reserved for it; the Permits tab has the forms and official links.")
    elif extra:
        text = ("Nothing in your plan needs this yet, because of how the event-details questions were answered. "
                "If that changes, these rules would apply:")
    else:
        text = "I couldn't find a permit rule for that in GEP's registry. Ask the local police station or municipal office."
    text += " Rules change; confirm with the issuing authority. This is not legal advice."
    actions = [AnswerAction(kind="open_tab", label="Open the Permits tab", tab="permits")] if items else []
    return Answer(question=q, group="permits", agent="compliance", source_kind="permits", source_url=url, text=text,
                  rows=rows, actions=actions)


def answer_savings(q: str, state) -> Answer:
    from app.data.vendor_service import get_candidates

    spec = state.get("task_spec")
    lines = _vendor_lines(state)
    if not spec or not lines:
        return Answer(question=q, group="savings", agent="financial", source_kind="price_data",
                      text="Once vendors are chosen I can show where cheaper listed options would save money.")
    ideas = []
    for li in lines:
        try:
            candidates = get_candidates(VendorCategory(_v(li.category)), spec)
        except Exception:
            continue
        cheaper = [(li.subtotal - c.cost_for(spec.guest_count), c) for c in candidates
                   if c.id != li.vendor_id and c.price_basis == "listed" and c.cost_for(spec.guest_count) < li.subtotal]
        if cheaper:
            saving, alt = max(cheaper, key=lambda s: s[0])
            ideas.append((saving, li, alt))
    ideas.sort(key=lambda s: -s[0])
    rows = [AnswerRow(label=f"{CATEGORY_LABELS.get(_v(li.category), _v(li.category)).capitalize()}: {li.vendor_name} → {alt.name}",
                      value=f"save {inr(saving)}", note=f"{inr(alt.unit_cost)} {'per plate' if alt.pricing_unit == 'per_guest' else 'flat'}, listed")
            for saving, li, alt in ideas[:4]]
    status = _v(state.get("status"))
    actions = ([AnswerAction(kind="change_category", label=f"Change the {CATEGORY_LABELS.get(_v(li.category), _v(li.category))}",
                             category=_v(li.category)) for _, li, _ in ideas[:2]]
               if status == "awaiting_approval" else [])
    if status == "choosing_vendor" and state.get("choosing_category"):
        bare = state["choosing_category"].partition("@")[0]  # "decor@sangeet" -> decor
        current = CATEGORY_LABELS.get(bare, bare)
        actions.append(AnswerAction(kind="message", label=f"Show cheaper {current} options",
                                    message=f"Show cheaper {current} options"))
    if ideas:
        text = (f"The biggest saving in the listed prices is {inr(ideas[0][0])} by switching "
                f"{CATEGORY_LABELS.get(_v(ideas[0][1].category))} to {ideas[0][2].name}. Listed prices don't show weekday "
                "or off-season discounts, so ask vendors about those directly.")
    else:
        text = "Your chosen vendors are already the cheapest listed ones that fit. Ask them about weekday or off-season rates."
    return Answer(question=q, group="savings", agent="financial", source_kind="price_data", text=text, rows=rows,
                  actions=actions)


def answer_compare(q: str, state) -> Answer:
    from app.data.places import resolve_place
    from app.data.vendor_service import listed_catalog, range_for

    spec = state.get("task_spec")
    vendors = _named_vendors(q, state)[:4]
    if not vendors or not spec:
        return Answer(question=q, group="compare", agent="financial", source_kind="price_data",
                      text="Name a vendor, or ask while its options are on screen, and I'll compare its price.")
    rows, first = [], None
    for v in vendors:
        peers = [p.unit_cost for p in listed_catalog()
                 if p.city == v.city and _v(p.category) == _v(v.category) and p.pricing_unit == v.pricing_unit]
        unit = "per plate" if v.pricing_unit == "per_guest" else "flat"
        if len(peers) >= 5:
            below = sum(1 for p in peers if p < v.unit_cost) / len(peers) * 100
            above = sum(1 for p in peers if p > v.unit_cost) / len(peers) * 100
            where = (f"cheaper than {above:.0f}%" if below < 50 else f"pricier than {below:.0f}%")
            if below == 0:
                where = "the cheapest"
            elif above == 0:
                where = "the priciest"
            note = f"{where} of {len(peers)} listed in {v.city} (median {inr(median(peers))})"
        else:
            place = resolve_place(v.city)
            rng = range_for(place.tier if place else 3, VendorCategory(_v(v.category)))
            note = (f"typical range for this city size: {inr(rng['low'])}–{inr(rng['high'])}"
                    if rng and rng.get("low") is not None else "not enough listed prices to compare")
        rows.append(AnswerRow(label=v.name, value=f"{inr(v.unit_cost)} {unit}",
                              note=f"{note} · {inr(v.cost_for(spec.guest_count))} for {spec.guest_count} guests"))
        first = first or note
    text = (f"{vendors[0].name} is {first}." if len(vendors) == 1 else
            "How each option's listed price sits against other listed prices in the same city:")
    return Answer(question=q, group="compare", agent="financial", source_kind="price_data", text=text, rows=rows)


LEAD_TIMES = [  # typical booking lead times quoted by Indian planners; guidance, not rules
    ("venue", "Venue", 180, 120), ("catering", "Caterer", 120, 90), ("photography", "Photographer", 150, 90),
    ("decor", "Decorator", 90, 60), ("entertainment", "DJ or band", 60, 30), ("printing", "Invitations printed", 60, 45),
    (None, "Invitations sent", 45, 30), (None, "Final guest count to caterer", 10, 7),
]


def answer_timing(q: str, state) -> Answer:
    if re.search(r"auspicious|muhurat|muhurtham|shubh|panchang", q, re.I):
        text = _guidance(q, state, "Auspicious dates depend on the family's calendar and priest; tell the reader to "
                         "confirm dates with their pandit or a panchang. Never list specific dates as certain.")
        return Answer(question=q, group="timing", agent="documentation", source_kind="guidance", used_llm=bool(text),
                      text=text or "I can't look up auspicious dates right now. Your family pandit or a panchang is the "
                                   "reliable source for muhurat dates.")
    spec = state.get("task_spec")
    event_day = date.fromisoformat(spec.date) if spec and spec.date else None
    rows = []
    for _, label, early, latest in LEAD_TIMES:
        if event_day:
            rows.append(AnswerRow(label=label, value=f"by {(event_day - timedelta(days=latest)).strftime('%d %b %Y')}",
                                  note=f"ideally from {(event_day - timedelta(days=early)).strftime('%d %b')}"))
        else:
            rows.append(AnswerRow(label=label, value=f"{latest // 30 if latest >= 60 else latest}"
                                  f"{' months' if latest >= 60 else ' days'} before", note=f"ideally {early // 30} months before" if early >= 60 else None))
    report = state.get("compliance_report")
    for item in (report.items if report else []):
        if item.deadline:
            rows.append(AnswerRow(label=item.name, value=f"apply by {item.deadline}", note="from your permit rules"))
    text = ("Typical booking lead times for events in India" + (f", counted back from {event_day.strftime('%d %b %Y')}"
            if event_day else "; add the event date and I'll turn these into dates") + ". Popular venues in wedding "
            "season book out earliest.")
    return Answer(question=q, group="timing", agent="documentation", source_kind="guidance", text=text, rows=rows)


def answer_guests(q: str, state) -> Answer:
    households = state.get("guests") or []
    if not households:
        return Answer(question=q, group="guests", agent="documentation", source_kind="guest_list",
                      text="No guest list has been added yet. Upload one in the Guests & gifts tab and I can answer "
                           "questions about it.",
                      actions=[AnswerAction(kind="open_tab", label="Open Guests & gifts", tab="guests")])
    people = sum(h.members for h in households)
    away = sum(h.members for h in households if h.out_of_town)
    sides = {}
    for h in households:
        sides[_v(h.side)] = sides.get(_v(h.side), 0) + h.members
    diet = {k: sum(getattr(h.dietary, k) for h in households) for k in ("veg", "jain", "halal", "non_veg", "non_alcoholic")}
    rows = [AnswerRow(label="Households", value=str(len(households))), AnswerRow(label="People", value=str(people)),
            AnswerRow(label="Out of town", value=str(away)),
            *[AnswerRow(label=f"{side.replace('_', ' ').capitalize()} side", value=str(n)) for side, n in sides.items()],
            *[AnswerRow(label=k.replace("_", " ").capitalize(), value=str(n)) for k, n in diet.items() if n]]
    text = f"Your guest list has {people} people in {len(households)} households, {away} of them from out of town."
    actions = [AnswerAction(kind="message", label="How many rooms do they need?",
                            message="How many rooms do the out-of-town guests need?")] if away else []
    return Answer(question=q, group="guests", agent="documentation", source_kind="guest_list", text=text, rows=rows,
                  actions=actions)


def answer_guidance(q: str, state, group: str) -> Answer:
    topic = {
        "weather": "For weather, describe the usual climate for that place and month, and suggest a backup plan "
                   "(covered area, fans or heaters). Say it is the usual pattern, not a forecast.",
        "etiquette": "For customs and who pays, give the common practice and note that families differ.",
    }.get(group, "")
    text = _guidance(q, state, topic)
    return Answer(question=q, group=group, agent="orchestrator", source_kind="guidance", used_llm=bool(text),
                  text=text or "I can't answer general questions right now because the AI model isn't reachable. "
                               "Questions about your plan, quantities, prices and permits still work.")


HELP = [
    (r"change|swap|replace", "To change a vendor, press Change next to it on the plan, or type what you want "
     "(\"cheaper venue\", \"a different DJ\")."),
    (r"approve", "Press Approve plan on the plan's total stub, or in the strip above the message box."),
    (r"document|download|pdf|export|print", "After approval, open the Documents tab on the plan. Each document opens "
     "in the side panel with a download button; \"Download everything\" gives a zip."),
    (r"guest|upload|csv", "Add a guest list on the event-details card, or later in the Guests & gifts tab. The CSV "
     "template link is next to the upload button."),
    (r"invitation|card", "After approval, the Invitation tab lets you pick one of nine designs, fill in the names and "
     "approve the card before anything is exported."),
    (r"permit|form|licen", "The Permits tab lists each permit with its fee and official link; Fill legal forms "
     "prepares the official forms with your answers."),
    (r"delete|rename|new event|start", "Use New event in the sidebar. Hover a past event in the sidebar to rename or "
     "delete it."),
    (r"buffer|contingency", "The buffer is money Financial sets aside (10% by default) for surprises; it is part of "
     "the total but not paid to any vendor."),
    (r"running total|ticket|line|train", "The running total shows what the plan costs so far against your budget. "
     "The lines at the top show which agent is working; the amber ring marks the one working or waiting on you."),
]


def answer_help(q: str, state) -> Answer:
    for pattern, text in HELP:
        if re.search(pattern, q, re.I):
            return Answer(question=q, group="help", agent="orchestrator", source_kind="help", text=text)
    return Answer(question=q, group="help", agent="orchestrator", source_kind="help",
                  text="Describe an event to start a plan; choose vendors as they are offered; approve the plan to "
                       "get documents, invitations and permit forms. You can ask questions at any step.")


DISPATCH = {
    "plan": answer_plan, "vendor": answer_vendor, "permits": answer_permits, "savings": answer_savings,
    "compare": answer_compare, "timing": answer_timing, "guests": answer_guests, "help": answer_help,
}


def answer_question(question: str, state) -> Answer:
    """Routes by pattern; only an unplaceable question costs an LLM classification call."""
    lower = question.lower()
    vendor_named = any(len(w) > 3 and re.search(rf"\b{re.escape(w)}\b", lower)
                       for v in _named_vendors(question, state) for w in v.name.lower().split()
                       if w not in ("hotel", "banquet", "banquets", "hall", "halls", "resort", "lawns"))
    group = route(question, vendor_named)
    calc = None
    classified_by_llm = False
    if group is None:
        try:
            group, calc = classify_with_llm(question, _llm())
            classified_by_llm = group is not None
        except Exception:
            group = None
    group = group or "etiquette"
    if group == "quantities":
        answer = answer_quantities(question, state, calc)
    elif group in ("weather", "etiquette"):
        answer = answer_guidance(question, state, group)
    else:
        answer = DISPATCH[group](question, state)
    if classified_by_llm:
        answer.used_llm = True
    answer.agent = answer.agent or AGENT_FOR_GROUP[group]
    return answer


def recalculate(calculator_id: str, values: dict, question: str = "") -> Answer:
    rows, text, assumptions = calculators.run(calculator_id, values)
    return Answer(question=question, group="quantities", agent="logistics", source_kind="estimate", text=text,
                  rows=rows, assumptions=assumptions, calculator=calculator_id)
