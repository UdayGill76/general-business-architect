from datetime import date, timedelta
from typing import Optional

from app.compliance.conditions import evaluate
from app.compliance.models import FeeRule, RegistryEntry
from app.compliance.registry import GENERIC_CODE, NATIONAL_CODE, jurisdiction_for_city, load_registry
from app.models.schemas import (
    ComplianceItem,
    ComplianceQuestion,
    ComplianceReport,
    ComplianceStatus,
    EventFunction,
    NotNeededPermit,
    TaskSpec,
    Vendor,
)

NOTICE = (
    "Rules vary by state and change over time. Confirm every requirement, fee and form with the "
    "issuing authority before acting. This is not legal advice. GBA never submits anything on your behalf."
)

ASSUMABLE_FACTS = {
    "serves_alcohol": ("Will alcohol be served at any function?", "no alcohol"),
    "music": ("Will there be a DJ, live band or other amplified music?", "no amplified music"),
    "public_road_procession": ("Will the baraat or any procession use public roads?", "no procession on public roads"),
    "temporary_structure": ("Will you put up a pandal, tent or other temporary structure?", "no pandal or tent"),
    "generator": ("Will a generator be used?", "no generator"),
    "drone": ("Will a drone be used for photos or video?", "no drone"),
    "ticketed": ("Will the event be ticketed or sponsored?", "not ticketed or sponsored"),
}

OPEN_FACTS = {
    "marriage_act": "Will the marriage be registered under the Hindu Marriage Act or the Special Marriage Act?",
    "venue_type": "What kind of venue is it (hotel, banquet hall, farmhouse, home, open ground)?",
}

OPEN_CHOICES = {
    "marriage_act": ["hindu", "special", "anand", "other"],
    "venue_type": ["hotel", "banquet_hall", "farmhouse", "residence", "open_ground", "community_centre", "other"],
}

FACT_PHRASES = {
    "serves_alcohol": "alcohol will be served",
    "music": "amplified music is planned",
    "public_road_procession": "a procession will use public roads",
    "temporary_structure": "a pandal or tent is planned",
    "generator": "a generator will be used",
    "drone": "a drone will be used",
    "ticketed": "the event is ticketed or sponsored",
    "event_type": "of the event type",
}

# Which yes/no questions are worth asking for each kind of event. A fact that is not asked
# is assumed "no", as before, but a request that states it ("cocktail hour", "baraat on the
# road") still sets it and its permit still shows. A conference has no baraat; a puja and a
# college fest do not serve alcohol; a wedding is not ticketed.
_EVERY_FACT = set(ASSUMABLE_FACTS)
ASKED_FOR_KIND = {
    "wedding": _EVERY_FACT - {"ticketed"},
    "conference": {"serves_alcohol", "music", "temporary_structure", "generator", "drone", "ticketed"},
    "birthday": {"serves_alcohol", "music", "temporary_structure", "generator", "drone"},
    "private_party": {"serves_alcohol", "music", "temporary_structure", "generator", "drone"},
    "college_fest": {"music", "temporary_structure", "generator", "drone", "ticketed"},
    "concert": {"serves_alcohol", "music", "temporary_structure", "generator", "drone", "ticketed"},
    "religious": {"music", "public_road_procession", "temporary_structure", "generator", "drone"},
    "other": _EVERY_FACT,
}
# Indoor events only get the pandal/tent question when the venue is outdoors or a home.
OUTDOOR_ONLY = {"conference": {"temporary_structure"}, "birthday": {"temporary_structure"},
                "private_party": {"temporary_structure"}}
# States where liquor is prohibited (matches the generic registry's prohibition advisory).
DRY_STATES = {"Bihar", "Gujarat", "Mizoram", "Nagaland"}
OUTDOOR_VENUES = {"open_ground", "farmhouse", "residence"}
OUTDOOR_WORDS = ("outdoor", "lawn", "garden", "open air", "open-air", "terrace", "rooftop", "farm", "ground")

PROCESSION_QUESTION = {
    "wedding": "Will the baraat or any procession use public roads?",
    "religious": "Will a shobha yatra or any other procession use public roads?",
}
DEFAULT_PROCESSION_QUESTION = "Will any procession or rally use public roads?"


def _is_outdoor(task_spec: TaskSpec, venue: Optional[Vendor]) -> bool:
    venue_type = _value(venue.venue_type if venue and venue.venue_type else task_spec.venue_type)
    if venue_type in OUTDOOR_VENUES:
        return True
    text = " ".join([task_spec.raw_request or "", *(task_spec.preferences or [])]).lower()
    return any(word in text for word in OUTDOOR_WORDS)


def _asked_facts(task_spec: TaskSpec, venue: Optional[Vendor]) -> set[str]:
    kind = _value(task_spec.event_kind) or "other"
    asked = set(ASKED_FOR_KIND.get(kind, _EVERY_FACT))
    if not _is_outdoor(task_spec, venue):
        asked -= OUTDOOR_ONLY.get(kind, set())
    # No permit exists to serve liquor in a dry state, so asking whether it will be served only
    # invites a plan that cannot be legal. A request that says so still gets the prohibition note.
    if (task_spec.state or "") in DRY_STATES:
        asked.discard("serves_alcohol")
    return asked


def _question_text(fact: str, task_spec: TaskSpec) -> str:
    if fact == "public_road_procession":
        return PROCESSION_QUESTION.get(_value(task_spec.event_kind), DEFAULT_PROCESSION_QUESTION)
    return ASSUMABLE_FACTS[fact][0]


# Occasion words that read badly after "the date of the ...".
_NOT_A_NOUN = {"corporate", "other", "event", "corporate event", "private", "religious", "cultural"}


def _date_question(task_spec: TaskSpec) -> str:
    occasion = (task_spec.occasion or "").strip()
    if _value(task_spec.event_kind) == "wedding":
        noun = "wedding"
    elif occasion and len(occasion.split()) <= 3 and occasion.lower() not in _NOT_A_NOUN:
        # Keep acronyms ("IEEE convention"), lower-case ordinary words ("Product launch").
        first, _, rest = occasion.partition(" ")
        noun = " ".join(w for w in [first if first.isupper() else first.lower(), rest] if w)
    else:
        noun = "event"
    return f"What is the date of the {noun}?"


MARRIAGE_ACT_PHRASES = {
    "hindu": "the marriage is under the Hindu Marriage Act",
    "special": "the marriage is under the Special Marriage Act",
}


def _value(value):
    return value.value if hasattr(value, "value") else value


def _effective_venue_type(function: EventFunction, task_spec: TaskSpec, venue: Optional[Vendor]):
    if venue and venue.venue_type:
        return venue.venue_type
    return function.venue_type or task_spec.venue_type


def _facts_for(function: EventFunction, task_spec: TaskSpec, venue: Optional[Vendor]) -> dict:
    return {
        "event_type": task_spec.event_type,
        "marriage_act": task_spec.marriage_act,
        "venue_type": _effective_venue_type(function, task_spec, venue),
        "serves_alcohol": function.serves_alcohol,
        "music": function.music or None,
        "public_road_procession": function.public_road_procession,
        "temporary_structure": function.temporary_structure,
        "generator": function.generator,
        "drone": function.drone,
        "ticketed": function.ticketed,
        "state": task_spec.state or "",
    }


def _apply_assumptions(entry: RegistryEntry, facts: dict) -> tuple[dict, set[str]]:
    assumed = set()
    filled = dict(facts)
    for fact in entry.trigger.facts():
        if fact in ASSUMABLE_FACTS and filled.get(fact) is None:
            filled[fact] = [] if fact == "music" else False
            assumed.add(fact)
    return filled, assumed


def resolve_fee(rule: FeeRule, venue_type, attendance: Optional[int], event_date: Optional[str] = None
                ) -> tuple[Optional[float], Optional[float], Optional[str]]:
    if rule.seasonal:
        if not event_date:
            amounts = [s.amount for s in rule.seasonal] + ([rule.default_amount] if rule.default_amount is not None else [])
            return min(amounts), max(amounts), "Event date not known yet; showing the full range."
        md = event_date[5:10]
        for season in rule.seasonal:
            if season.from_md <= md <= season.to_md:
                return season.amount, season.amount, None
        return rule.default_amount, rule.default_amount, None
    if rule.amount is not None:
        return rule.amount, rule.amount, None
    if rule.candidates:
        amounts = [c.amount for c in rule.candidates]
        return min(amounts), max(amounts), None
    if rule.by_venue_type:
        if venue_type is not None:
            for option in rule.by_venue_type:
                if venue_type in option.venue_types:
                    return option.amount, option.amount, None
            if rule.default_amount is None:
                return None, None, "No published rate for this venue type was found."
            return rule.default_amount, rule.default_amount, None
        amounts = [o.amount for o in rule.by_venue_type] + ([rule.default_amount] if rule.default_amount is not None else [])
        return min(amounts), max(amounts), "Venue type not known yet; showing the full range."
    if rule.attendance_bands:
        if rule.applies_to_venue_types and venue_type is not None and venue_type not in rule.applies_to_venue_types:
            return None, None, "This tariff does not apply to this venue type."
        if attendance is None:
            return None, None, "Guest count not known."
        for band in rule.attendance_bands:
            if band.max_attendance is None or attendance <= band.max_attendance:
                return min(band.amounts), max(band.amounts), None
        if rule.over_max_per_person is not None:
            last = rule.attendance_bands[-1]
            extra = (attendance - last.max_attendance) * rule.over_max_per_person
            return min(last.amounts) + extra, max(last.amounts) + extra, None
        return None, None, "Attendance is above the published bands; check the tariff directly."
    return None, None, None


def _reason(entry: RegistryEntry, facts: dict, status: ComplianceStatus, missing: list[str]) -> str:
    if status == ComplianceStatus.EXEMPT:
        return entry.exemption_note or "The venue's own licence covers this."
    if status == ComplianceStatus.UNDETERMINED:
        return "Depends on information not given yet: " + ", ".join(missing) + "."
    referenced = entry.trigger.facts()
    if not referenced:
        return "Applies to every event with external catering." if entry.id.endswith("caterer") else "Applies to every event."
    phrases = []
    for fact in sorted(referenced):
        if fact == "marriage_act":
            phrase = MARRIAGE_ACT_PHRASES.get(_value(facts.get(fact)))
        elif fact == "event_type":
            phrase = f"this is a {_value(facts.get(fact)).replace('_', ' ')}"
        else:
            phrase = FACT_PHRASES.get(fact)
        if phrase:
            phrases.append(phrase)
    return "Applies because " + " and ".join(phrases) + "." if phrases else "Applies to this event."


def _verification(entry: RegistryEntry) -> str:
    if entry.status == "verified":
        return f"Verified against official source(s) on {entry.verified_on}."
    if entry.status == "conflict":
        return f"Checked on {entry.verified_on}: official sources contradict each other. Contact the office named below."
    if entry.fee.estimate:
        return ("Unverified: no published fee was found, so the amount is a GBA planning estimate (basis in the fee note). "
                "Confirm the real fee with the authority.")
    if entry.fee.has_amount():
        return ("Unverified: the fee comes from a secondary source, not an official page. GBA reserves it provisionally; "
                "confirm it with the authority.")
    return "Unverified: not confirmed on an official source. Confirm with the authority before relying on it."


def _fee_basis(entry: RegistryEntry) -> str:
    if entry.fee.no_cost:
        return "none"
    if entry.fee.estimate:
        return "estimate"
    if entry.fee.source and not entry.fee.source.official:
        return "secondary"
    if entry.status == "unverified":
        return "secondary"
    return "official"


def _deadline(entry: RegistryEntry, function_date: Optional[str]) -> Optional[str]:
    days = entry.lead_time.recommended_days_before or entry.lead_time.days_before
    if not function_date or entry.lead_time.after_event or days is None:
        return None
    return (date.fromisoformat(function_date) - timedelta(days=days)).isoformat()


def _item(entry, jurisdiction_name, function, scope_label, facts, status, missing, venue_type, attendance, today, event_date):
    low, high, fee_note = resolve_fee(entry.fee, venue_type, attendance, event_date)
    reserve = 0.0
    if entry.fee.reserve == "mandatory" and high and status in (ComplianceStatus.REQUIRED, ComplianceStatus.UNDETERMINED):
        reserve = high
    notes = [n for n in (entry.fee.note, fee_note) if n]
    if entry.fee.source and low is not None:
        kind = "official" if entry.fee.source.official else "secondary, not official"
        notes.append(f"Fee source: {entry.fee.source.title} ({kind}): {entry.fee.source.url}")
    function_date = function.date if function else None
    return ComplianceItem(
        entry_id=entry.id,
        name=entry.name,
        purpose=entry.purpose,
        authority=entry.authority,
        jurisdiction=jurisdiction_name,
        function_id=function.id if function else None,
        function_name=scope_label,
        status=status,
        reason=_reason(entry, facts, status, missing),
        verification=_verification(entry),
        registry_status=entry.status,
        verified_on=entry.verified_on,
        review_after=entry.review_after,
        stale=bool(entry.review_after and today.isoformat() > entry.review_after),
        fee_low=low,
        fee_high=high,
        fee_reserved=reserve,
        fee_reserve_kind=entry.fee.reserve,
        fee_basis=_fee_basis(entry),
        no_cost=entry.fee.no_cost,
        fee_note=" ".join(notes) or None,
        deadline=_deadline(entry, function_date),
        lead_time_note=entry.lead_time.note,
        format=entry.format,
        official_url=entry.official_url,
        attachments=entry.attachments,
        required_fields=entry.required_fields,
        conflicts=entry.conflicts,
        caveats=entry.caveats,
        avoidable_by=entry.avoidable_by,
        sources=entry.sources,
    )


def evaluate_compliance(task_spec: TaskSpec, venue: Optional[Vendor] = None, today: Optional[date] = None) -> ComplianceReport:
    today = today or date.today()
    registry = load_registry()
    code, name = jurisdiction_for_city(task_spec.city, task_spec.state)

    jurisdictions = [registry[NATIONAL_CODE]] if NATIONAL_CODE in registry else []
    coverage_note = None
    if code and code in registry:
        own = registry[code]
        jurisdictions.append(own)
        coverage_note = own.note
        # A partly researched state keeps the generic entries it does not replace.
        if own.replaces_generic is not None and GENERIC_CODE in registry:
            generic = registry[GENERIC_CODE]
            jurisdictions.append(generic.model_copy(update={
                "entries": [e for e in generic.entries if e.id not in own.replaces_generic]}))
    elif code:
        coverage_note = f"{name} rules are not in GBA's registry yet. Only national items were checked."
    else:
        place = task_spec.city or "an unspecified city"
        where = f"{place}, {task_spec.state}" if task_spec.state and task_spec.state != place else place
        coverage_note = (
            f"GBA has no state or city registry for {where}. National items were checked, plus generic versions "
            "of the permissions most states require, which are not verified for this state. Ask the local "
            "police station and the municipal body which event permissions apply there."
        )
        if GENERIC_CODE in registry:
            jurisdictions.append(registry[GENERIC_CODE])

    items: list[ComplianceItem] = []
    ruled_out: dict[str, NotNeededPermit] = {}
    questions: dict[str, ComplianceQuestion] = {}
    asked = _asked_facts(task_spec, venue)
    many_functions = len(task_spec.functions) > 1

    for jurisdiction in jurisdictions:
        for entry in jurisdiction.entries:
            if task_spec.event_type not in entry.event_types:
                continue
            scopes = task_spec.functions if entry.scope == "function" else [task_spec.functions[0]]
            for function in scopes:
                raw_facts = _facts_for(function, task_spec, venue)
                facts, assumed = _apply_assumptions(entry, raw_facts)
                for fact in assumed & asked:
                    assumption = ASSUMABLE_FACTS[fact][1]
                    questions.setdefault(fact, ComplianceQuestion(
                        fact=fact, question=_question_text(fact, task_spec), assumed=assumption,
                        kind="multi" if fact == "music" else "boolean",
                        choices=["dj", "live_band", "recorded"] if fact == "music" else [],
                    ))

                result = evaluate(entry.trigger, facts)
                if result is False:
                    if entry.outcome == "advisory":
                        continue  # an advisory that does not apply is not a permit the user avoided
                    ruled_out.setdefault(entry.id, NotNeededPermit(
                        name=entry.name, authority=entry.authority, jurisdiction=jurisdiction.name,
                        avoided_by=entry.avoidable_by))
                    continue

                missing = []
                if result is None:
                    missing = sorted(f for f in entry.trigger.facts() if facts.get(f) is None)
                    for fact in missing:
                        if fact in OPEN_FACTS:
                            questions.setdefault(fact, ComplianceQuestion(
                                fact=fact, question=OPEN_FACTS[fact], kind="choice", choices=OPEN_CHOICES[fact]))
                    status = ComplianceStatus.UNDETERMINED
                elif venue and set(entry.exempt_if_venue_holds) & set(venue.licences):
                    status = ComplianceStatus.EXEMPT
                elif entry.outcome == "advisory":
                    status = ComplianceStatus.ADVISORY
                else:
                    status = ComplianceStatus.REQUIRED

                scope_label = function.name if entry.scope == "function" and many_functions else None
                attendance = function.guest_count or task_spec.guest_count
                items.append(
                    _item(entry, jurisdiction.name, function if entry.scope == "function" else None,
                          scope_label, facts, status, missing, facts.get("venue_type"), attendance, today,
                          function.date or task_spec.date)
                )
                if entry.scope == "event" and items[-1].deadline is None and task_spec.date:
                    items[-1] = items[-1].model_copy(update={"deadline": _deadline(entry, task_spec.date)})

    if not task_spec.date and not any(f.date for f in task_spec.functions):
        questions.setdefault("date", ComplianceQuestion(
            fact="date", question=_date_question(task_spec), kind="date"))

    return ComplianceReport(
        jurisdiction=code,
        jurisdiction_name=name,
        coverage_note=coverage_note,
        items=items,
        questions=list(questions.values()),
        reserved_total=round(sum(i.fee_reserved for i in items), 2),
        notice=NOTICE,
        evaluated_on=today.isoformat(),
        # An entry ruled out for one function but required for another is not "not needed".
        not_needed=[n for eid, n in ruled_out.items() if eid not in {i.entry_id for i in items}],
    )
