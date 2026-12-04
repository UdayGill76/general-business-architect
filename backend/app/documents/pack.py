import re
import shutil
import zipfile
from datetime import date, timedelta
from io import BytesIO
from pathlib import Path

from app.compliance.engine import NOTICE
from app.compliance.render import render_compliance_markdown
from app.documents import sheets
from app.documents.forms import (
    applicable_forms,
    fill_form,
    missing_fields,
    render_companion_sheet,
    render_portal_sheet,
)
from app.models.schemas import ComplianceStatus, VendorCategory
from app.models.state import GBAState
from app.pii.profile import FIELDS_BY_PATH, mask
from app.config import settings
from app.pii.vault import get_vault, resolve_path
from app.documents.pdfs import form_file_stem, form_title
from app.planning.gifting import family_totals


def output_dir(request_id: str) -> Path:
    return resolve_path(settings.output_dir) / request_id


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")[:60]


def _venue_name(state: GBAState) -> str:
    for li in state["proposal"].line_items:
        if li.is_vendor and li.category == VendorCategory.VENUE:
            return li.vendor_name
    return ""


def _context(state: GBAState, profile: dict[str, str], function=None) -> dict[str, str]:
    task_spec = state["task_spec"]
    function = function or task_spec.functions[0]
    return {
        "function": function.name,
        "date": function.date or task_spec.date or "",
        "venue_name": _venue_name(state),
        "venue_address": profile.get("venue.address", ""),
        "guests": str(function.guest_count or task_spec.guest_count),
        "host_name": profile.get("host.full_name", ""),
        "host_phone": profile.get("host.phone", ""),
    }


_STATUS_WORD = {
    ComplianceStatus.REQUIRED: "Required",
    ComplianceStatus.UNDETERMINED: "Depends on your answers",
    ComplianceStatus.ADVISORY: "Advisory",
    ComplianceStatus.EXEMPT: "Covered by the venue",
}


def _permit_index(form_rows: list[str], report) -> str:
    """The permit pack's first page. It always says what was checked, even when there
    is nothing to file: an empty table read as a broken document."""
    filed = form_rows[6:]  # rows after the heading, notice and table header
    lines = ["# Permit pack", "", f"> {NOTICE}", ""]
    where = report.jurisdiction_name or "your state"
    lines += [f"Checked against GEP's permit rules for {where} and national rules on {report.evaluated_on}.", ""]
    lines += ["## Forms and portal sheets to file", ""]
    if filed:
        lines += form_rows[4:] + [""]
    else:
        lines += ["Nothing to file yourself for this event as described. The checks below are made with your "
                  "vendors or kept for reference.", ""]
    others = [i for i in report.items if i.format in ("checklist", "unknown") or i.status != ComplianceStatus.REQUIRED]
    if others:
        lines += ["## Checks and advisories", "", "| Item | Status | What to do | Authority |", "|---|---|---|---|"]
        for i in others:
            lines.append(f"| {i.name} | {_STATUS_WORD.get(i.status, i.status.value)} | {i.purpose} | {i.authority} |")
        lines.append("")
    if report.not_needed:
        lines += ["## Not needed for this event", "",
                  "GEP checked these and your answers rule them out. If the plan changes, check again.", "",
                  "| Permit | Authority | Stays unnecessary while |", "|---|---|---|"]
        for n in report.not_needed:
            keep = (n.avoided_by[:1].upper() + n.avoided_by[1:]) if n.avoided_by else "The event stays as described"
            lines.append(f"| {n.name} | {n.authority} | {keep} |")
        lines.append("")
    if report.coverage_note:
        lines += [f"Coverage: {report.coverage_note}", ""]
    return "\n".join(lines)


def _attachments_checklist(report, proposal, task_spec) -> str:
    """Papers to collect before the event: the attachments each permit asks for, then
    the records every event should keep (booking confirmation, quotes, the caterer's
    food licence, the host institution's permission), so the list is never empty."""
    lines = ["# Attachments checklist", "", f"> {NOTICE}", ""]
    for item in report.items:
        if item.attachments and item.status in (ComplianceStatus.REQUIRED, ComplianceStatus.UNDETERMINED):
            lines += [f"## For: {item.name}", ""] + [f"- [ ] {a}" for a in item.attachments] + [""]

    keep = []
    host_venue = task_spec.provided.get("venue")
    # One per venue: a multi-day event can book a different hall for each function.
    venues = list(dict.fromkeys(li.vendor_name for li in proposal.line_items if li.is_vendor and li.category == VendorCategory.VENUE))
    if host_venue:
        keep.append(f"Written permission from {host_venue} to hold the event there, with the date, hall and timings")
    for venue in ([] if host_venue else venues):
        keep.append(f"Booking confirmation from {venue}: date, timings, hall, guest count and what is included")
    labels = {"av_sound": "sound and AV", "printing": "printing and delegate kits"}
    for li in proposal.line_items:
        if not li.is_vendor or li.category == VendorCategory.VENUE:
            continue
        what = labels.get(li.category.value, li.category.value)
        named = not (li.vendor_id or "").startswith("range:")
        who = li.vendor_name if named else f"the {what} supplier you book"
        keep.append(f"Written quote or invoice from {who} ({what}), matching the price in the plan" if named else
                    f"Written quote from {who}; GEP planned a price range here, so compare it with the plan")
        if li.category == VendorCategory.CATERING:
            owner = f"{who}'" if who.endswith("s") else f"{who}'s"
            keep.append(f"Copy of {owner} FSSAI licence or registration, valid on the event date")
    keep.append("Photo ID and contact number of the organiser named on any application")
    if any(i.status == ComplianceStatus.REQUIRED and i.fee_reserved > 0 for i in report.items):
        keep.append("Receipts for every permit or licence fee paid")
    keep = list(dict.fromkeys(keep))  # the same caterer booked for three functions is one licence
    lines += ["## Keep for every event", ""] + [f"- [ ] {k}" for k in keep] + [""]
    return "\n".join(lines)


def requirements(state: GBAState) -> dict:
    vault = get_vault()
    vault.purge_expired()
    profile = vault.get_all(state["request_id"])
    report = state.get("compliance_report")
    items = report.items if report else []
    forms = []
    for item, spec in applicable_forms(items):
        filled = fill_form(spec, profile, _context(state, profile))
        files = []
        for form in filled:
            stem = form_file_stem(spec.id, form.role)
            pdf = f"pdf/05_permits__{stem}.pdf"
            source = f"05_permits/{stem}.md"
            target = output_dir(state["request_id"])
            official = f"05_permits/official_{stem}.pdf"
            if (target / official).exists():
                files.append({"title": form_title(stem).replace("Companion sheet:", "Official form, filled:"), "open": official})
            if (target / pdf).exists():
                files.append({"title": form_title(stem), "open": pdf})
            elif (target / source).exists():
                files.append({"title": form_title(stem), "open": source})
        forms.append({
            "files": files,
            "form_id": spec.id,
            "title": spec.title,
            "permit": item.name,
            "official_url": spec.url,
            "format": spec.format,
            "status": item.status.value,
            "missing": missing_fields(filled),
        })
    portals = [
        {"entry_id": i.entry_id, "name": i.name, "function": i.function_name, "official_url": i.official_url}
        for i in items if i.format == "C" and i.status == ComplianceStatus.REQUIRED
    ]
    wanted = sorted({m["path"] for f in forms for m in f["missing"]})
    if any(i.format == "C" and i.status == ComplianceStatus.REQUIRED for i in items):
        wanted += [p for p in ("host.full_name", "host.phone", "venue.address") if not profile.get(p) and p not in wanted]
    task_spec = state["task_spec"]
    if any(f.venue_type and f.venue_type.value == "residence" for f in task_spec.functions):
        wanted += [p for p in ("host.full_name", "host.address", "rwa.name") if not profile.get(p) and p not in wanted]
    return {
        "forms": forms,
        "portals": portals,
        "questions": [{"path": p, "label": FIELDS_BY_PATH[p].label, "kind": FIELDS_BY_PATH[p].kind,
                       "choices": list(FIELDS_BY_PATH[p].choices or [])} for p in wanted],
        "profile": {p: mask(p, v) for p, v in profile.items()},
        "delete_after": vault.retention(state["request_id"]),
        "notice": NOTICE,
    }


def save_profile(state: GBAState, values: dict[str, str]) -> dict:
    from app.pii.profile import validate_values

    clean = validate_values(values)
    vault = get_vault()
    vault.put(state["request_id"], clean)
    dates = [d for d in (f.date for f in state["task_spec"].functions) if d] + ([state["task_spec"].date] if state["task_spec"].date else [])
    last = max((date.fromisoformat(d) for d in dates), default=date.today())
    vault.set_retention(state["request_id"], max(last, date.today()) + timedelta(days=settings.pii_retention_days))
    return requirements(state)


def generate(state: GBAState) -> list[str]:
    request_id = state["request_id"]
    vault = get_vault()
    vault.purge_expired()
    profile = vault.get_all(request_id)
    task_spec, proposal = state["task_spec"], state["proposal"]
    report = state.get("compliance_report")
    guests = state.get("guests") or []
    plan = state.get("gift_plan")

    target = output_dir(request_id)
    if target.exists():
        for child in target.iterdir():
            if child.is_dir() and child.name == "card":
                continue
            shutil.rmtree(child) if child.is_dir() else child.unlink()
    target.mkdir(parents=True, exist_ok=True)

    def write(name: str, text: str) -> None:
        (target / name).write_text(text, encoding="utf-8")

    write("01_proposal.md", state.get("final_document") or "")
    write("02_cost_breakdown.md", sheets.cost_breakdown(task_spec, proposal, family_totals(proposal.line_items, task_spec)))
    write("03_roadmap.md", sheets.roadmap(task_spec, report, guests))
    if report:
        write("04_compliance.md", render_compliance_markdown(report, task_spec.currency))
        permits = target / "05_permits"
        permits.mkdir(exist_ok=True)
        index = ["# Permit pack", "", f"> {NOTICE}", "", "| File | Permit | Official link | Verified |", "|---|---|---|---|"]
        for item, spec in applicable_forms(report.items):
            for filled in fill_form(spec, profile, _context(state, profile)):
                name = f"{form_file_stem(spec.id, filled.role)}.md"
                (permits / name).write_text(render_companion_sheet(filled, item, NOTICE), encoding="utf-8")
                index.append(f"| {name} | {item.name} | {spec.url} | form read {spec.read_on} |")
        functions = {f.id: f for f in task_spec.functions}
        for item in report.items:
            if item.status != ComplianceStatus.REQUIRED or item.format != "C":
                continue
            function = functions.get(item.function_id) if item.function_id else None
            name = f"portal_{_slug(item.name + ' ' + (item.function_name or ''))}.md"
            (permits / name).write_text(render_portal_sheet(item, _context(state, profile, function), NOTICE), encoding="utf-8")
            index.append(f"| {name} | {item.name} | {item.official_url} | {item.verified_on or 'unverified'} |")
        (permits / "attachments_checklist.md").write_text(_attachments_checklist(report, proposal, task_spec), encoding="utf-8")
        (permits / "README.md").write_text(_permit_index(index, report), encoding="utf-8")
    if guests:
        write("06_guest_list.csv", sheets.guest_list_csv(guests, plan))
        write("06_guest_list_by_function.md", sheets.guest_list_by_function(task_spec, guests, plan))
        write("07_point_persons.md", sheets.point_person_sheet(guests))
        write("08_hospitality_desk.md", sheets.hospitality_sheet(guests))
    write("09_menu_signage.html", sheets.menu_signage_html(guests))
    notice = sheets.rwa_notice(task_spec, profile)
    if notice:
        write("10_rwa_neighbour_notice.md", notice)
    write("11_vendor_checklist.md", sheets.vendor_checklist(proposal, report, task_spec))
    write("12_thank_you_templates.md", sheets.thank_you_templates(task_spec))
    if settings.render_document_pdfs:
        from app.documents.pdfs import render_all
        from app.rendering.browser import BrowserSession

        with BrowserSession() as session:
            if report:
                fill_official_forms(state, profile, target, session)
            render_all(target, session)
    return list_documents(request_id)


def fill_official_forms(state: GBAState, profile: dict, target: Path, session) -> list[str]:
    from app.documents.official import OfficialFormError, fill_official, overlays

    notes = []
    permits = target / "05_permits"
    permits.mkdir(exist_ok=True)
    (target / "thumbs").mkdir(exist_ok=True)
    for item, spec in applicable_forms(state["compliance_report"].items):
        if spec.id not in overlays():
            continue
        roles = [(r.self_role, r.spouse_role) for r in spec.roles] or [None]
        for role in roles:
            stem = "official_" + form_file_stem(spec.id, role[0] if role else "")
            try:
                pdf, thumb = fill_official(spec, profile, _context(state, profile), session, role)
            except OfficialFormError as exc:
                notes.append(f"{spec.title}: {exc} The companion sheet is still in this pack.")
                break
            (permits / f"{stem}.pdf").write_bytes(pdf)
            (target / "thumbs" / f"05_permits__{stem}.png").write_bytes(thumb)
    if notes:
        (permits / "official_forms_notes.md").write_text(
            "# Official forms that could not be filled\n\n" + "\n".join(f"- {n}" for n in notes) + "\n", encoding="utf-8")
    return notes


def list_documents(request_id: str) -> list[str]:
    target = output_dir(request_id)
    if not target.exists():
        return []
    return sorted(str(p.relative_to(target)).replace("\\", "/") for p in target.rglob("*") if p.is_file())


def document_path(request_id: str, name: str) -> Path | None:
    target = output_dir(request_id).resolve()
    candidate = (target / name).resolve()
    if target not in candidate.parents or not candidate.is_file():
        return None
    return candidate


def zip_documents(request_id: str) -> bytes:
    target = output_dir(request_id)
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in list_documents(request_id):
            archive.write(target / name, arcname=name)
    return buffer.getvalue()
