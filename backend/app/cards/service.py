import hashlib
import re
from datetime import datetime, timezone
from pathlib import Path

from app.cards.render import (
    INSERT_SIZE,
    MAIN_SIZE,
    CardRenderer,
    Guest,
    blank_guest,
    card_kind,
    insert_body,
    main_card_body,
    template,
)
from app.cards.templates import TEMPLATES, TEMPLATES_BY_ID, templates_for
from app.config import settings
from app.models.schemas import (
    CardDetails,
    CardFunctionDetail,
    CardState,
    EventFunction,
    EventType,
    Household,
    InviteMode,
    TaskSpec,
    VendorCategory,
)
from app.pii.vault import resolve_path

SAMPLE_SPEC = TaskSpec(
    raw_request="",
    occasion="wedding",
    event_type=EventType.WEDDING,
    event_kind="wedding",
    budget=1,
    functions=[EventFunction(id="sangeet", name="Sangeet", date="2027-02-13"), EventFunction(id="main", name="Wedding", date="2027-02-14")],
)
SAMPLE_DETAILS = CardDetails(
    bride_name="Simran", groom_name="Arjun", bride_name_hi="सिमरन", groom_name_hi="अर्जुन",
    bride_parents="Shri Harjeet Singh & Smt. Manpreet Kaur", groom_parents="Shri Rakesh & Smt. Anita Mehta",
    bride_parents_hi="श्री हरजीत सिंह एवं श्रीमती मनप्रीत कौर", groom_parents_hi="श्री राकेश एवं श्रीमती अनीता मेहता",
    venue_name="The Venue", venue_address="City", functions={"main": CardFunctionDetail(time="7:00 PM")},
)


# What each design's gallery thumbnail shows: a sample event of the first kind it suits.
_SAMPLE_EVENTS = {
    "conference": ("conference", CardDetails(title="Agentic AI Summit 2027", host_line="IEEE Student Branch, Institute of Technology",
                                             tagline="Building software with autonomous agents", featuring="Dr. A. Sharma",
                                             highlights="Keynotes, Paper sessions, Networking dinner", language="en",
                                             venue_name="Main Auditorium", venue_address="City",
                                             functions={"main": CardFunctionDetail(time="10:00 AM")})),
    "college_fest": ("college fest", CardDetails(title="Spectrum 2027", host_line="The Student Council",
                                                 tagline="Three days of music, tech and art", featuring="The Local Train",
                                                 highlights="Battle of bands, Hackathon, Food street", language="en",
                                                 venue_name="Campus Grounds", functions={"main": CardFunctionDetail(time="5:00 PM")})),
    "concert": ("concert", CardDetails(title="Monsoon Nights", host_line="Riverside Live", featuring="Indie Collective",
                                       tagline="An evening of original music", language="en", venue_name="Open Air Theatre",
                                       functions={"main": CardFunctionDetail(time="7:30 PM")})),
    "birthday": ("birthday", CardDetails(title="First Birthday", featuring="Aarav", host_line="Neha & Rohit",
                                         language="en", venue_name="The Garden Room",
                                         functions={"main": CardFunctionDetail(time="4:00 PM")})),
    "religious": ("puja", CardDetails(title="Shri Satyanarayan Katha", host_line="The Mehta family",
                                      featuring="Pandit R. Shastri", language="bilingual", venue_name="Our Home",
                                      functions={"main": CardFunctionDetail(time="11:00 AM")})),
    "private_party": ("party", CardDetails(title="Diwali Get-together", host_line="Priya & Karan",
                                           tagline="Lights, food and good company", language="en", venue_name="Our Home",
                                           functions={"main": CardFunctionDetail(time="8:00 PM")})),
    "other": ("event", CardDetails(title="Annual Meet 2027", host_line="The Organising Committee", language="en",
                                   venue_name="The Venue", functions={"main": CardFunctionDetail(time="6:00 PM")})),
}


class CardError(ValueError):
    pass


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")[:40] or "guest"


def _templates_version() -> str:
    files = [Path(__file__).with_name(n) for n in ("templates.py", "ornaments.py", "render.py")]
    return hashlib.sha1("".join(str(f.stat().st_mtime_ns) for f in files).encode()).hexdigest()[:10]


def thumbnail(template_id: str) -> bytes:
    if template_id not in TEMPLATES_BY_ID:
        raise CardError(f"Unknown template {template_id!r}.")
    cache = resolve_path(settings.output_dir) / "_card_thumbnails" / _templates_version()
    path = cache / f"{template_id}.png"
    if path.exists():
        return path.read_bytes()
    cache.mkdir(parents=True, exist_ok=True)
    kind = TEMPLATES_BY_ID[template_id].kinds[0]
    if kind == "wedding":
        details, spec = SAMPLE_DETAILS.model_copy(update={"template_id": template_id}), SAMPLE_SPEC
    else:
        occasion, sample = _SAMPLE_EVENTS[kind]
        details = sample.model_copy(update={"template_id": template_id})
        spec = TaskSpec(raw_request="", occasion=occasion, event_kind=kind, budget=1,
                        functions=[EventFunction(id="main", name=occasion.title(), date="2027-03-14")])
    with CardRenderer() as renderer:
        data = renderer.png(template(template_id), main_card_body(details, spec, _guest(None, spec.event_kind), ""), MAIN_SIZE, details,
                            (480, 600), 1.0)
    path.write_bytes(data)
    return data


def validate(details: CardDetails, task_spec: TaskSpec) -> CardDetails:
    if details.template_id not in TEMPLATES_BY_ID:
        raise CardError(f"Unknown template {details.template_id!r}. Choose one of: {', '.join(t.id for t in TEMPLATES)}.")
    kind = card_kind(task_spec)
    offered = templates_for(kind)
    if TEMPLATES_BY_ID[details.template_id] not in offered:
        raise CardError(f"The {TEMPLATES_BY_ID[details.template_id].name} design is not offered for this event. "
                        f"Choose one of: {', '.join(t.name for t in offered)}.")
    if kind == "wedding":
        if not (details.bride_name or "").strip() or not (details.groom_name or "").strip():
            raise CardError("A wedding card needs the bride's and the groom's names.")
    elif not (details.title or "").strip() and not (kind == "birthday" and (details.featuring or "").strip()):
        raise CardError("Give the event a title for the card, for example the name of the conference.")
    known = {f.id for f in task_spec.functions}
    unknown = sorted(set(details.functions) - known)
    if unknown:
        raise CardError(f"Unknown function id(s) {', '.join(unknown)}.")
    from datetime import date as _date

    from app.llm.heuristics import event_date_problem

    for fid, detail in details.functions.items():
        if detail.date:
            problem = event_date_problem(_date.fromisoformat(detail.date))
            if problem:
                raise CardError(f"{fid}: {problem}")
    return details


def _default_venue(state) -> str:
    for li in state["proposal"].line_items if state.get("proposal") else []:
        if li.is_vendor and li.category == VendorCategory.VENUE:
            return li.vendor_name
    # A venue the host already has (a campus, their home) is not a booked line item.
    return state["task_spec"].provided.get("venue", "")


def _guest(household: Household | None, kind: str | None = None) -> Guest:
    if household is None:
        return Guest(*blank_guest(kind))
    en = household.salutation or f"{household.name} & Family"
    return Guest(en, household.salutation_hi or en)


def preview(state, details: CardDetails, kind: str = "main", function_id: str | None = None) -> bytes:
    task_spec = state["task_spec"]
    validate(details, task_spec)
    t = template(details.template_id)
    venue = _default_venue(state)
    with CardRenderer() as renderer:
        if kind == "insert":
            function = next((f for f in task_spec.functions if f.id == function_id), task_spec.functions[0])
            return renderer.png(t, insert_body(details, function, venue, Guest()), INSERT_SIZE, details, (1080, 765), 2.25)
        return renderer.png(t, main_card_body(details, task_spec, _guest(None, card_kind(task_spec)), venue), MAIN_SIZE, details)


def approve(state, card_dir: Path) -> CardState:
    card: CardState | None = state.get("card")
    if card is None:
        raise CardError("Save the card details and pick a template first.")
    details, task_spec = card.details, state["task_spec"]
    validate(details, task_spec)
    t = template(details.template_id)
    venue = _default_venue(state)
    guests: list[Household] = state.get("guests") or []

    for sub in ("print", "whatsapp", "guests"):
        (card_dir / sub).mkdir(parents=True, exist_ok=True)
    for old in card_dir.rglob("*"):
        if old.is_file():
            old.unlink()

    with CardRenderer() as renderer:
        main_generic = main_card_body(details, task_spec, _guest(None, card_kind(task_spec)), venue)
        (card_dir / "print" / "invitation_print.pdf").write_bytes(renderer.pdf(t, [main_generic], MAIN_SIZE, details))
        inserts = [insert_body(details, f, venue, Guest()) for f in task_spec.functions]
        if len(task_spec.functions) > 1:
            (card_dir / "print" / "function_inserts_print.pdf").write_bytes(renderer.pdf(t, inserts, INSERT_SIZE, details))
        (card_dir / "whatsapp" / "invitation.png").write_bytes(renderer.png(t, main_generic, MAIN_SIZE, details))
        if len(task_spec.functions) > 1:
            for f, body in zip(task_spec.functions, inserts):
                (card_dir / "whatsapp" / f"insert_{_slug(f.id)}.png").write_bytes(
                    renderer.png(t, body, INSERT_SIZE, details, (1080, 765), 2.25))
        used = set()
        for household in guests:
            name = _slug(household.name)
            while name in used:
                name += "_x"
            used.add(name)
            guest = _guest(household, card_kind(task_spec))
            main = main_card_body(details, task_spec, guest, venue)
            functions = [f for f in task_spec.functions if household.invited_to(f.id)]
            if household.invite_mode == InviteMode.IN_PERSON:
                (card_dir / "guests" / f"{name}_invitation.pdf").write_bytes(renderer.pdf(t, [main], MAIN_SIZE, details))
                if len(task_spec.functions) > 1 and functions:
                    own_inserts = [insert_body(details, f, venue, guest) for f in functions]
                    (card_dir / "guests" / f"{name}_inserts.pdf").write_bytes(renderer.pdf(t, own_inserts, INSERT_SIZE, details))
            else:
                (card_dir / "guests" / f"{name}_whatsapp.png").write_bytes(renderer.png(t, main, MAIN_SIZE, details))
                if len(task_spec.functions) > 1:
                    for f in functions:
                        (card_dir / "guests" / f"{name}_insert_{_slug(f.id)}.png").write_bytes(
                            renderer.png(t, insert_body(details, f, venue, guest), INSERT_SIZE, details, (1080, 765), 2.25))

    files = sorted(str(p.relative_to(card_dir.parent)).replace("\\", "/") for p in card_dir.rglob("*") if p.is_file())
    return card.model_copy(update={"approved": True, "approved_at": datetime.now(timezone.utc).isoformat(), "files": files})

