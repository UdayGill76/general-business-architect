from dataclasses import dataclass, field
from datetime import date
from io import BytesIO
from typing import Optional

from app.compliance.models import FormSpec, RegistryEntry
from app.compliance.registry import load_registry
from app.models.schemas import ComplianceItem, ComplianceStatus
from app.pii.profile import FIELDS_BY_PATH

BLANK = "________________"


@dataclass
class FilledField:
    label: str
    value: Optional[str]
    path: Optional[str]
    optional: bool
    note: Optional[str]


@dataclass
class FilledForm:
    spec: FormSpec
    title: str
    role: str = ""
    fields: list[FilledField] = field(default_factory=list)

    @property
    def missing(self) -> list[str]:
        return sorted({f.path for f in self.fields if f.path and not f.value and not f.optional})


def entry_by_id(entry_id: str) -> Optional[RegistryEntry]:
    for jurisdiction in load_registry().values():
        for entry in jurisdiction.entries:
            if entry.id == entry_id:
                return entry
    return None


def applicable_forms(items: list[ComplianceItem]) -> list[tuple[ComplianceItem, FormSpec]]:
    seen = set()
    result = []
    for item in items:
        if item.status not in (ComplianceStatus.REQUIRED, ComplianceStatus.UNDETERMINED):
            continue
        entry = entry_by_id(item.entry_id)
        for spec in entry.forms if entry else []:
            if spec.id not in seen:
                seen.add(spec.id)
                result.append((item, spec))
    return result


def _age_on(dob: str, on: str) -> Optional[int]:
    try:
        born, day = date.fromisoformat(dob), date.fromisoformat(on)
    except ValueError:
        return None
    return day.year - born.year - ((day.month, day.day) < (born.month, born.day))


def _resolve(source: str, profile: dict[str, str], context: dict[str, str]) -> tuple[Optional[str], Optional[str]]:
    kind, _, rest = source.partition(":")
    if kind == "text":
        return rest, None
    if kind == "profile":
        return profile.get(rest) or None, rest
    if kind == "event":
        return context.get(rest) or None, None
    if kind == "derived":
        name, _, role = rest.partition(":")
        marriage_date = profile.get("marriage.date") or context.get("date")
        dob = profile.get(f"{role}.dob")
        if name == "age":
            age = _age_on(dob, marriage_date) if dob and marriage_date else None
            return (str(age) if age is not None else None), f"{role}.dob"
        if name == "age_dob":
            if not dob:
                return None, f"{role}.dob"
            age = _age_on(dob, marriage_date) if marriage_date else None
            return (f"{dob} (age {age})" if age is not None else dob), f"{role}.dob"
        if name == "upper":
            raw = profile.get(role)
            return (raw.upper() if raw else None), role
        if name == "name_parentage":
            full, father = profile.get(f"{role}.full_name"), profile.get(f"{role}.father_name")
            if not full or not father:
                return None, f"{role}.full_name" if not full else f"{role}.father_name"
            relation = "S/o" if role == "groom" else "D/o"
            return f"{full}, {relation} {father}", None
    raise ValueError(f"Unknown field source {source!r}")


def fill_form(spec: FormSpec, profile: dict[str, str], context: dict[str, str]) -> list[FilledForm]:
    roles = spec.roles or [None]
    filled = []
    for role in roles:
        title = spec.title if role is None else f"{spec.title}: {role.title}"
        form = FilledForm(spec=spec, title=title, role=role.self_role if role else "")
        for field_spec in spec.fields:
            source = field_spec.source
            if role is not None:
                source = source.replace("{self}", role.self_role).replace("{spouse}", role.spouse_role)
            value, path = _resolve(source, profile, context)
            form.fields.append(FilledField(field_spec.label, value, path, field_spec.optional, field_spec.note))
        filled.append(form)
    return filled


def missing_fields(forms: list[FilledForm]) -> list[dict]:
    paths = sorted({p for form in forms for p in form.missing})
    return [{"path": p, "label": FIELDS_BY_PATH[p].label if p in FIELDS_BY_PATH else p} for p in paths]


def render_companion_sheet(form: FilledForm, item: ComplianceItem, notice: str) -> str:
    lines = [
        f"# Companion sheet: {form.title}",
        "",
        f"> {notice}",
        "",
        f"**Permit:** {item.name}  ",
        f"**Issuing authority:** {item.authority}  ",
        f"**Official form (download and print):** {form.spec.url}  ",
        f"**Form read on:** {form.spec.read_on}. **Registry verification:** {item.verification}  ",
        "**How to use:** this is not the official form. Copy each value into the matching line of the printed official form.",
        "",
        "| Line on the official form | Your value |",
        "|---|---|",
    ]
    for f in form.fields:
        value = f.value or ("(leave blank if not applicable)" if f.optional else BLANK)
        note = f" *{f.note}*" if f.note else ""
        lines.append(f"| {f.label} | {value}{note} |")
    if form.spec.instructions:
        lines += ["", "**Notes:**"] + [f"- {i}" for i in form.spec.instructions]
    if form.missing:
        lines += ["", "**Still missing:** " + ", ".join(FIELDS_BY_PATH[p].label if p in FIELDS_BY_PATH else p for p in form.missing)]
    if item.attachments:
        lines += ["", "**Attach with this form:**"] + [f"- [ ] {a}" for a in item.attachments]
    return "\n".join(lines) + "\n"


def render_portal_sheet(item: ComplianceItem, context: dict[str, str], notice: str) -> str:
    lines = [
        f"# Portal data sheet: {item.name}" + (f" ({item.function_name})" if item.function_name else ""),
        "",
        f"> {notice}",
        "",
        f"**Issuing authority:** {item.authority}  ",
        f"**Apply online at:** {item.official_url or 'official portal not confirmed'}  ",
        f"**Verification:** {item.verification}",
        "",
        "## Steps",
        f"1. Open {item.official_url or 'the official portal'} yourself. GEP never submits anything.",
        "2. Register or sign in as the portal asks.",
        "3. Start the application for this permit and copy in the details below where the portal asks for them.",
        "4. Pay any fee on the portal and keep the receipt and the permit with your event documents.",
        "",
        "## Event details to have ready",
        "*The portal's own form fields were not verified by GEP. These are your plan's details for convenience.*",
        "",
    ]
    for label, key in [("Function", "function"), ("Date", "date"), ("Venue", "venue_name"), ("Venue address", "venue_address"),
                       ("Expected guests", "guests"), ("Host / applicant", "host_name"), ("Host phone", "host_phone")]:
        lines.append(f"- {label}: {context.get(key) or BLANK}")
    if item.fee_low is not None:
        fee = f"{item.fee_low:,.0f}" if item.fee_low == item.fee_high else f"{item.fee_low:,.0f} to {item.fee_high:,.0f}"
        lines += ["", f"**Fee per the registry:** INR {fee}. {item.fee_note or ''}".rstrip()]
    if item.lead_time_note:
        lines += ["", f"**Timing:** {item.lead_time_note}"]
    if item.deadline:
        lines += [f"**Act by:** {item.deadline}"]
    if item.caveats:
        lines += ["", "**Conditions and notes:**"] + [f"- {c}" for c in item.caveats]
    return "\n".join(lines) + "\n"


def fill_acroform(pdf_bytes: bytes, values: dict[str, str]) -> bytes:
    from pypdf import PdfReader, PdfWriter

    reader = PdfReader(BytesIO(pdf_bytes))
    if not reader.get_fields():
        raise ValueError("This PDF has no fillable form fields.")
    writer = PdfWriter()
    writer.append(reader)
    for page in writer.pages:
        writer.update_page_form_field_values(page, values, auto_regenerate=False)
    writer.set_need_appearances_writer(True)
    out = BytesIO()
    writer.write(out)
    return out.getvalue()


def read_acroform(pdf_bytes: bytes) -> dict[str, str]:
    from pypdf import PdfReader

    fields = PdfReader(BytesIO(pdf_bytes)).get_fields() or {}
    return {name: str(f.get("/V", "")) for name, f in fields.items()}
