from app.models.schemas import ComplianceItem, ComplianceReport, ComplianceStatus

STATUS_LABEL = {
    ComplianceStatus.REQUIRED: "Required",
    ComplianceStatus.EXEMPT: "Covered by venue",
    ComplianceStatus.UNDETERMINED: "Needs your answer",
    ComplianceStatus.ADVISORY: "Probably exempt",
}

FORMAT_LABEL = {
    "A": "Official fillable PDF",
    "B": "Official PDF form (not fillable)",
    "C": "Online portal",
    "checklist": "Checklist (no application)",
    "unknown": "Format not confirmed",
}


def _money(amount, currency: str) -> str:
    return f"{currency} {amount:,.0f}"


def _fee_text(item: ComplianceItem, currency: str) -> str:
    if item.fee_low is None and item.fee_high is None:
        text = "Not known"
    elif item.fee_low == item.fee_high:
        text = _money(item.fee_high, currency)
    else:
        text = f"{_money(item.fee_low, currency)} to {_money(item.fee_high, currency)}"
    if item.fee_reserve_kind == "optional" and item.fee_high:
        text += " (optional, not reserved)"
    return text


def _item_section(item: ComplianceItem, currency: str) -> list[str]:
    title = item.name if not item.function_name else f"{item.name}: {item.function_name}"
    lines = [
        f"### {title}",
        "",
        f"**Status:** {STATUS_LABEL[item.status]}. {item.reason}",
        f"**Issuing authority:** {item.authority}",
        f"**Fee:** {_fee_text(item, currency)}",
    ]
    if item.fee_reserved:
        lines.append(f"**Reserved in budget:** {_money(item.fee_reserved, currency)}")
    if item.fee_note:
        lines.append(f"**Fee note:** {item.fee_note}")
    if item.deadline:
        lines.append(f"**Act by:** {item.deadline}")
    if item.lead_time_note:
        lines.append(f"**Timing:** {item.lead_time_note}")
    lines.append(f"**Format:** {FORMAT_LABEL.get(item.format, item.format)}")
    if item.official_url:
        lines.append(f"**Official link:** {item.official_url}")
    lines.append(f"**Verification:** {item.verification}")
    if item.stale:
        lines.append(f"**Warning:** this entry was due for re-verification on {item.review_after}.")
    if item.conflicts:
        lines += ["", "**Official sources disagree:**"]
        for conflict in item.conflicts:
            lines.append(f"- {conflict.field}:")
            for value in conflict.values:
                lines.append(f"  - {value.value} ({value.source.title}, {value.source.url})")
            lines.append(f"  - What to do: {conflict.contact}")
    if item.attachments:
        lines += ["", "**Documents to prepare:**"]
        lines += [f"- [ ] {a}" for a in item.attachments]
    if item.caveats:
        lines += ["", "**Notes:**"]
        lines += [f"- {c}" for c in item.caveats]
    if item.sources:
        lines += ["", "**Sources:**"]
        for source in item.sources:
            kind = "official" if source.official else "secondary, not official"
            updated = f", page updated {source.page_updated}" if source.page_updated else ""
            lines.append(f"- {source.title} ({kind}{updated}): {source.url}")
    lines.append("")
    return lines


def render_compliance_summary(report: ComplianceReport, currency: str = "INR") -> str:
    lines = ["## Permits and licences", "", f"> {report.notice}", ""]
    if report.items:
        lines += ["| Item | Status | Reserved |", "|---|---|---|"]
        for item in report.items:
            title = item.name if not item.function_name else f"{item.name} ({item.function_name})"
            reserved = _money(item.fee_reserved, currency) if item.fee_reserved else "-"
            lines.append(f"| {title} | {STATUS_LABEL[item.status]} | {reserved} |")
    lines += ["", "Full details, official links and verification dates are in the compliance document and the Permits tab."]
    return "\n".join(lines) + "\n"


def render_compliance_markdown(report: ComplianceReport, currency: str = "INR") -> str:
    lines = ["## Permits, licences and compliance", "", f"> {report.notice}", ""]
    place = report.jurisdiction_name or "your location"
    lines.append(f"Checked for **{place}** on {report.evaluated_on}.")
    if report.coverage_note:
        lines.append(f"**Coverage:** {report.coverage_note}")
    lines.append("")

    if report.items:
        lines += ["| Item | Status | Fee | Reserved |", "|---|---|---|---|"]
        for item in report.items:
            title = item.name if not item.function_name else f"{item.name} ({item.function_name})"
            reserved = _money(item.fee_reserved, currency) if item.fee_reserved else "-"
            lines.append(f"| {title} | {STATUS_LABEL[item.status]} | {_fee_text(item, currency)} | {reserved} |")
        lines += ["", f"**Total reserved for mandatory fees:** {_money(report.reserved_total, currency)}", ""]
    else:
        lines += ["No permits or licences were identified for this event.", ""]

    if report.questions:
        lines += ["### Please confirm", ""]
        for question in report.questions:
            assumed = f" (assumed: {question.assumed})" if question.assumed else ""
            lines.append(f"- {question.question}{assumed}")
        lines.append("")

    for item in report.items:
        lines += _item_section(item, currency)
    return "\n".join(lines).rstrip() + "\n"
