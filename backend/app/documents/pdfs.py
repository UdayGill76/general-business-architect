import csv
import html
import io
from pathlib import Path

import markdown

from app.cards.render import FONT_DIR

PDF_DIR = "pdf"
THUMB_DIR = "thumbs"
SKIP_DIRS = {PDF_DIR, THUMB_DIR, "card"}
A4_VIEWPORT = (794, 1123)

TITLES = {
    "01_proposal": "Proposal",
    "02_cost_breakdown": "Cost breakdown",
    "03_roadmap": "Execution roadmap",
    "04_compliance": "Permits & compliance",
    "06_guest_list": "Guest list",
    "06_guest_list_by_function": "Guest list by function",
    "07_point_persons": "Point persons for elders & VIPs",
    "08_hospitality_desk": "Hospitality desk",
    "09_menu_signage": "Menu signage",
    "10_rwa_neighbour_notice": "Neighbour / RWA notice",
    "11_vendor_checklist": "Vendor checklist",
    "12_thank_you_templates": "Thank-you notes",
    "README": "Permit pack index",
    "attachments_checklist": "Attachments checklist",
}

FONTS = [("Mukta", "mukta", 400), ("Mukta", "mukta", 700), ("Tiro Devanagari Hindi", "tiro-devanagari-hindi", 400)]

CSS = """
@page { size: A4; margin: 16mm 15mm 18mm; }
* { box-sizing: border-box; }
body { font-family: 'Mukta', 'Nirmala UI', sans-serif; color: #1f1b24; font-size: 10.5pt; line-height: 1.5; margin: 0; }
header.doc { display: flex; justify-content: space-between; align-items: baseline; border-bottom: 2px solid #ffb547;
  padding-bottom: 6px; margin-bottom: 14px; }
header.doc .brand { font-size: 8pt; letter-spacing: .14em; text-transform: uppercase; color: #8a7f94; }
header.doc .title { font-size: 9pt; color: #5a5161; }
h1 { font-size: 20pt; margin: 0 0 8px; line-height: 1.15; }
h2 { font-size: 14pt; margin: 18px 0 6px; border-bottom: 1px solid #e6dfd2; padding-bottom: 3px; }
h3 { font-size: 11.5pt; margin: 14px 0 4px; }
table { border-collapse: collapse; width: 100%; margin: 8px 0 12px; font-size: 9.5pt; page-break-inside: auto; }
th, td { border: 1px solid #ddd5c8; padding: 4px 6px; text-align: left; vertical-align: top; }
th { background: #f6f0e6; }
tr { page-break-inside: avoid; }
blockquote { margin: 8px 0; padding: 6px 10px; border-left: 3px solid #5ec8f2; background: #eef8fd; color: #23414d; }
a { color: #0b6e99; word-break: break-all; }
code { font-size: 9pt; }
ul { padding-left: 18px; }
li { margin: 2px 0; }
"""


def _font_faces() -> str:
    faces = []
    for family, stem, weight in FONTS:
        for subset in ("latin", "devanagari"):
            path = FONT_DIR / f"{stem}-{subset}-{weight}-normal.woff2"
            if path.exists():
                faces.append(f"@font-face{{font-family:'{family}';src:url('{path.as_uri()}') format('woff2');font-weight:{weight};}}")
    return "".join(faces)


FORM_NAMES = {
    "dl_anx16": "Companion sheet: marriage registration application (Hindu Marriage Act)",
    "dl_marraff": "Companion sheet: affidavit",
    "dl_idcert": "Companion sheet: Gazetted Officer identification certificate",
    "dl_anx18_2": "Companion sheet: notice of intended marriage (Special Marriage Act)",
}
ROLE_NAMES = {"groom": "husband / bridegroom", "bride": "wife / bride"}


def form_file_stem(form_id: str, role: str = "") -> str:
    slug = form_id.replace(".", "_").replace("-", "_").lower()
    return f"form_{slug}" + (f"_{role}" if role else "")


def form_title(stem: str) -> str:
    body = stem[5:]
    role = ""
    for candidate in ROLE_NAMES:
        if body.endswith("_" + candidate):
            body, role = body[: -len(candidate) - 1], candidate
    base = FORM_NAMES.get(body, "Companion sheet: " + body.replace("_", " "))
    return f"{base} ({ROLE_NAMES[role]})" if role else base


def official_title(stem: str) -> str:
    return form_title("form_" + stem[len("official_form_"):]).replace("Companion sheet:", "Official form, filled:")


def title_for(name: str) -> str:
    stem = Path(name).stem
    if stem in TITLES:
        return TITLES[stem]
    if stem.startswith("form_"):
        return form_title(stem)
    if stem.startswith("portal_"):
        return "Portal sheet: " + stem[7:].replace("_", " ").capitalize()
    return stem.replace("_", " ").capitalize()


def _csv_html(text: str) -> str:
    rows = list(csv.reader(io.StringIO(text)))
    if not rows:
        return "<p>No rows.</p>"
    head = "".join(f"<th>{html.escape(c)}</th>" for c in rows[0])
    body = "".join("<tr>" + "".join(f"<td>{html.escape(c)}</td>" for c in r) + "</tr>" for r in rows[1:])
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def to_html(source: Path, title: str) -> str:
    text = source.read_text(encoding="utf-8")
    if source.suffix == ".html":
        return text
    if source.suffix == ".csv":
        body = f"<h1>{html.escape(title)}</h1>" + _csv_html(text)
        extra = "@page { size: A4 landscape; }"
    else:
        body = markdown.markdown(text, extensions=["tables", "sane_lists"])
        extra = ""
    return (
        f"<!doctype html><html><head><meta charset='utf-8'><title>{html.escape(title)}</title>"
        f"<style>{_font_faces()}{CSS}{extra}</style></head><body>"
        f"<header class='doc'><span class='brand'>General Business Architect</span><span class='title'>{html.escape(title)}</span></header>"
        f"{body}</body></html>"
    )


def _key(relative: str) -> str:
    return relative.replace("/", "__").rsplit(".", 1)[0]


def render_all(target: Path, session) -> None:
    sources = [p for p in sorted(target.rglob("*")) if p.is_file() and p.suffix in (".md", ".html", ".csv")
               and p.relative_to(target).parts[0] not in SKIP_DIRS]
    if not sources:
        return
    (target / PDF_DIR).mkdir(exist_ok=True)
    (target / THUMB_DIR).mkdir(exist_ok=True)
    for source in sources:
        relative = source.relative_to(target).as_posix()
        page_html = to_html(source, title_for(relative))
        key = _key(relative)
        (target / PDF_DIR / f"{key}.pdf").write_bytes(
            session.pdf(page_html, A4_VIEWPORT, print_background=True, prefer_css_page_size=True))
        (target / THUMB_DIR / f"{key}.png").write_bytes(session.png(page_html, A4_VIEWPORT, 0.4))


def _group(relative: str) -> str:
    if relative.startswith("05_permits/"):
        return "Permit pack"
    if relative.startswith("card/"):
        return "Invitation"
    return "Plan"


def index(target: Path) -> list[dict]:
    if not target.exists():
        return []
    entries = []
    for source in sorted(target.rglob("*")):
        if not source.is_file():
            continue
        relative = source.relative_to(target).as_posix()
        top = relative.split("/")[0]
        if top in (PDF_DIR, THUMB_DIR):
            continue
        if top == "card":
            if source.suffix not in (".pdf", ".png"):
                continue
            thumb = relative if source.suffix == ".png" else _card_thumb(target, relative)
            entries.append({"name": relative, "title": _card_title(relative), "group": "Invitation",
                            "open": relative, "thumbnail": thumb})
            continue
        if source.suffix == ".pdf" and relative.startswith("05_permits/official_"):
            key = _key(relative)
            thumb = f"{THUMB_DIR}/{key}.png"
            entries.append({"name": relative, "title": official_title(source.stem), "group": "Permit pack",
                            "open": relative, "thumbnail": thumb if (target / thumb).exists() else None})
            continue
        if source.suffix not in (".md", ".html", ".csv"):
            continue
        key = _key(relative)
        pdf = f"{PDF_DIR}/{key}.pdf"
        thumb = f"{THUMB_DIR}/{key}.png"
        entries.append({
            "name": relative,
            "title": title_for(relative),
            "group": _group(relative),
            "open": pdf if (target / pdf).exists() else relative,
            "thumbnail": thumb if (target / thumb).exists() else None,
        })
    return entries


def _card_thumb(target: Path, relative: str) -> str | None:
    stem = Path(relative).stem
    if relative.startswith("card/guests/"):
        guest = stem.rsplit("_", 1)[0]
        for candidate in (f"card/guests/{guest}_whatsapp.png", "card/whatsapp/invitation.png"):
            if (target / candidate).exists():
                return candidate
    if "inserts" in stem:
        inserts = sorted((target / "card/whatsapp").glob("insert_*.png"))
        if inserts:
            return inserts[0].relative_to(target).as_posix()
    if (target / "card/whatsapp/invitation.png").exists():
        return "card/whatsapp/invitation.png"
    return None


def _card_title(relative: str) -> str:
    stem = Path(relative).stem
    parts = relative.split("/")
    if parts[1] == "print":
        return "Invitation (print, with bleed)" if stem == "invitation_print" else "Function inserts (print)"
    if parts[1] == "whatsapp":
        return "Invitation (WhatsApp)" if stem == "invitation" else f"Insert: {stem[7:].replace('_', ' ').title()} (WhatsApp)"
    name = stem.replace("_invitation", "").replace("_inserts", " inserts").replace("_whatsapp", " (WhatsApp)")
    return f"Guest card: {name.replace('_', ' ').title()}"
