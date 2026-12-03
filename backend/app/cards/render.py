import html
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Optional

from app.cards.templates import TEMPLATES_BY_ID, CardTemplate
from app.models.schemas import CardDetails, CardHost, CardLanguage, EventFunction, TaskSpec

FONT_DIR = Path(__file__).parent / "fonts"
FONT_FILES = {
    "Playfair Display": "playfair-display",
    "Cormorant Garamond": "cormorant-garamond",
    "Marcellus": "marcellus",
    "Great Vibes": "great-vibes",
    "Mukta": "mukta",
    "Kalam": "kalam",
    "Rozha One": "rozha-one",
    "Yatra One": "yatra-one",
    "Tiro Devanagari Hindi": "tiro-devanagari-hindi",
    "Inter": "inter",
    "Space Grotesk": "space-grotesk",
    "Fredoka": "fredoka",
}

MAIN_SIZE = (127.0, 177.8)
INSERT_SIZE = (127.0, 88.9)
BLEED = 3.0
SLUG = 6.0
MM_TO_PX = 96 / 25.4

EN_MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
HI_MONTHS = ["जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून", "जुलाई", "अगस्त", "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर"]
EN_DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
HI_DAYS = ["सोमवार", "मंगलवार", "बुधवार", "गुरुवार", "शुक्रवार", "शनिवार", "रविवार"]

GENERIC_GUEST_EN = "Shri ______________________ & Family"
GENERIC_GUEST_HI = "श्री ______________________ एवं परिवार"
# A conference or fest invites a person, not a household.
BLANK_GUEST = {
    "conference": ("Dear ______________________", "श्री/श्रीमती ______________________"),
    "college_fest": ("Dear ______________________", "प्रिय ______________________"),
    "concert": ("Admit ______________________", "प्रवेश ______________________"),
}

# Wording for each kind of event that is not a wedding: the small line above the title,
# how the host's line ends, and the Hindi kicker and closing sentence. Formal Indian
# invitation phrasing for conferences and pujas; lighter wording for parties.
KIND_WORDING = {
    "conference": dict(kicker="Invitation", lead="cordially invites you to", lead_alone="You are cordially invited to",
                       featuring="In the presence of", hi_kicker="सादर आमंत्रण", hi_text="आप सादर आमंत्रित हैं।",
                       rsvp="Kindly confirm your attendance"),
    "college_fest": dict(kicker="Presents", lead="presents", lead_alone="", featuring="Featuring",
                         hi_kicker="आमंत्रण", hi_text="आप सादर आमंत्रित हैं।", rsvp="Passes and registration"),
    "concert": dict(kicker="Live in concert", lead="presents", lead_alone="", featuring="Featuring",
                    hi_kicker="संगीत संध्या", hi_text="आप सादर आमंत्रित हैं।", rsvp="Entry"),
    "birthday": dict(kicker="Birthday celebration", lead="invite you to celebrate", lead_alone="Join us to celebrate",
                     featuring="", hi_kicker="जन्मदिन समारोह", hi_text="इस खुशी के अवसर पर आप सपरिवार आमंत्रित हैं।",
                     rsvp="RSVP"),
    "religious": dict(kicker="Invitation", lead="request the pleasure of your presence, with family, at the",
                      lead_alone="You and your family are invited to the", featuring="Conducted by",
                      hi_kicker="सादर आमंत्रण", hi_text="इस शुभ अवसर पर आप सपरिवार सादर आमंत्रित हैं।", rsvp="RSVP"),
    "private_party": dict(kicker="You're invited", lead="invite you to", lead_alone="Join us for",
                          featuring="With", hi_kicker="आमंत्रण", hi_text="आप सपरिवार आमंत्रित हैं।", rsvp="RSVP"),
    "other": dict(kicker="Invitation", lead="invites you to", lead_alone="You are invited to", featuring="With",
                  hi_kicker="आमंत्रण", hi_text="आप सादर आमंत्रित हैं।", rsvp="RSVP"),
}


def card_kind(task_spec: TaskSpec) -> str:
    """The event kind a card is designed for. Older plans and hand-built specs may carry
    only event_type, so a wedding type with no kind still counts as a wedding."""
    kind = task_spec.event_kind or "other"
    if kind == "other" and getattr(task_spec.event_type, "value", task_spec.event_type) == "wedding":
        return "wedding"
    return kind


def blank_guest(kind: str | None) -> tuple[str, str]:
    return BLANK_GUEST.get(kind or "", (GENERIC_GUEST_EN, GENERIC_GUEST_HI))


def _e(text: Optional[str]) -> str:
    return html.escape(text or "")


def format_date(value: Optional[str], language: str) -> str:
    try:
        d = date.fromisoformat(value) if value else None
    except ValueError:
        d = None
    if d is None:
        return "Date to be announced" if language == "en" else "तिथि शीघ्र सूचित की जाएगी"
    if language == "en":
        return f"{EN_DAYS[d.weekday()]}, {d.day} {EN_MONTHS[d.month - 1]} {d.year}"
    return f"{HI_DAYS[d.weekday()]}, {d.day} {HI_MONTHS[d.month - 1]} {d.year}"


def main_function(task_spec: TaskSpec) -> EventFunction:
    for f in task_spec.functions:
        if f.id == "main":
            return f
    for f in task_spec.functions:
        if any(k in f.name.lower() for k in ("wedding", "vivah", "phera", "anand karaj", "ceremony")):
            return f
    return task_spec.functions[-1]


@dataclass
class Guest:
    salutation_en: str = GENERIC_GUEST_EN
    salutation_hi: str = GENERIC_GUEST_HI


def _names(details: CardDetails, hi: bool) -> tuple[str, str]:
    bride = (details.bride_name_hi if hi else None) or details.bride_name
    groom = (details.groom_name_hi if hi else None) or details.groom_name
    return bride, groom


def _when_where_guest(details: CardDetails, fn: EventFunction, guest: Guest, venue: str, time: Optional[str],
                      fn_date: Optional[str], show_en: bool, show_hi: bool) -> list[str]:
    parts = []
    when_en = format_date(fn_date, "en") + (f" · {_e(time)}" if time else "")
    when_hi = format_date(fn_date, "hi") + (f" · {_e(time)}" if time else "")
    if show_en:
        parts.append(f'<p class="when">{when_en}</p>')
    if show_hi:
        parts.append(f'<p class="when hi">{when_hi}</p>')
    if venue:
        parts.append(f'<p class="where">{_e(venue)}</p>')
    if details.venue_address:
        parts.append(f'<p class="address">{_e(details.venue_address)}</p>')
    guest_lines = []
    if show_en:
        guest_lines.append(f'<span>{_e(guest.salutation_en)}</span>')
    if show_hi:
        guest_lines.append(f'<span class="hi">{_e(guest.salutation_hi)}</span>')
    parts.append(f'<p class="guest">{"<br>".join(guest_lines)}</p>')
    return parts


def event_card_body(details: CardDetails, task_spec: TaskSpec, guest: Guest, default_venue: str) -> str:
    """The main card for any event that is not a wedding: the event's own title and host,
    worded for its kind (KIND_WORDING), with no couple, parents or marriage lines."""
    kind = card_kind(task_spec) if card_kind(task_spec) in KIND_WORDING else "other"
    words = KIND_WORDING[kind]
    lang = details.language
    fn = main_function(task_spec)
    fd = details.functions.get(fn.id)
    time = fd.time if fd and fd.time else None
    venue = (fd.venue if fd and fd.venue else None) or details.venue_name or default_venue
    show_en = lang in (CardLanguage.ENGLISH, CardLanguage.BILINGUAL)
    show_hi = lang in (CardLanguage.HINDI, CardLanguage.BILINGUAL)
    title = details.title or task_spec.occasion.title()
    host = details.host_line
    parts = []

    if details.invocation:
        parts.append(f'<p class="invocation">{_e(details.invocation)}</p>')
    if show_hi:
        parts.append(f'<p class="hi-kicker small">{words["hi_kicker"]}</p>')
    if show_en:
        if kind in ("college_fest", "concert") and host:
            parts.append(f'<p class="kicker">{_e(host)} {words["lead"]}</p>')
        else:
            parts.append(f'<p class="kicker">{words["kicker"]}</p>')
            if host:
                parts.append(f'<p class="host">{_e(host)}<br>{words["lead"]}</p>')
            elif words["lead_alone"]:
                parts.append(f'<p class="host">{words["lead_alone"]}</p>')

    # A birthday card leads with the person; the title ("First birthday") sits under it.
    if kind == "birthday" and details.featuring:
        headline, subline = details.featuring, details.title
    else:
        headline, subline = title, None
    if show_en or not details.title_hi:
        parts.append(f'<div class="names"><p class="en">{_e(headline)}</p></div>')
    if show_hi and details.title_hi:
        parts.append(f'<p class="names-hi">{_e(details.title_hi)}</p>')
    if subline:
        parts.append(f'<p class="tagline">{_e(subline)}</p>')
    if details.tagline:
        parts.append(f'<p class="tagline">{_e(details.tagline)}</p>')
    if details.featuring and not (kind == "birthday"):
        label = words["featuring"]
        parts.append(f'<p class="featuring">{label + " " if label else ""}<strong>{_e(details.featuring)}</strong></p>')
    if details.highlights:
        items = [i.strip() for i in details.highlights.replace(";", ",").replace("·", ",").split(",") if i.strip()]
        parts.append(f'<p class="highlights">{" · ".join(_e(i) for i in items)}</p>')
    if show_hi:
        parts.append(f'<p class="hi-text">{words["hi_text"]}</p>')

    fn_date = (fd.date if fd and fd.date else None) or fn.date or task_spec.date
    parts += _when_where_guest(details, fn, guest, venue, time, fn_date, show_en, show_hi)
    if details.rsvp:
        parts.append(f'<p class="rsvp">{words["rsvp"]} · {_e(details.rsvp)}</p>' if show_en
                     else f'<p class="rsvp hi">कृपया सूचित करें · {_e(details.rsvp)}</p>')
    return "".join(parts)


def main_card_body(details: CardDetails, task_spec: TaskSpec, guest: Guest, default_venue: str) -> str:
    if card_kind(task_spec) != "wedding":
        return event_card_body(details, task_spec, guest, default_venue)
    lang = details.language
    fn = main_function(task_spec)
    fd = details.functions.get(fn.id)
    time = fd.time if fd and fd.time else None
    venue = (fd.venue if fd and fd.venue else None) or details.venue_name or default_venue
    show_en = lang in (CardLanguage.ENGLISH, CardLanguage.BILINGUAL)
    show_hi = lang in (CardLanguage.HINDI, CardLanguage.BILINGUAL)
    bride, groom = _names(details, hi=False)
    bride_hi, groom_hi = _names(details, hi=True)
    first, second = (groom, bride) if details.hosted_by == CardHost.GROOM else (bride, groom)
    first_hi, second_hi = (groom_hi, bride_hi) if details.hosted_by == CardHost.GROOM else (bride_hi, groom_hi)
    parts = []

    if details.invocation:
        parts.append(f'<p class="invocation">{_e(details.invocation)}</p>')
    if show_hi:
        parts.append('<p class="hi-kicker">शुभ विवाह</p>')
    if show_en:
        parts.append('<p class="kicker">Wedding Invitation</p>')

    if show_en:
        if details.hosted_by == CardHost.BOTH:
            hosts = " and ".join(p for p in (details.bride_parents, details.groom_parents) if p)
            parts.append(f'<p class="host">Together with their families{(" " + _e(hosts)) if hosts else ""}<br>'
                         "invite you to celebrate the marriage of</p>")
        else:
            parents = details.bride_parents if details.hosted_by == CardHost.BRIDE else details.groom_parents
            child = "daughter" if details.hosted_by == CardHost.BRIDE else "son"
            lead = f"{_e(parents)}<br>" if parents else ""
            parts.append(f'<p class="host">{lead}request the pleasure of your company<br>at the marriage of their {child}</p>')
        parts.append(f'<div class="names"><p class="en">{_e(first)}</p><p class="amp">&amp;</p><p class="en">{_e(second)}</p></div>')
        if details.hosted_by != CardHost.BOTH:
            other_parents = details.groom_parents if details.hosted_by == CardHost.BRIDE else details.bride_parents
            relation = "son" if details.hosted_by == CardHost.BRIDE else "daughter"
            if other_parents:
                parts.append(f'<p class="parents">{relation} of {_e(other_parents)}</p>')

    if show_hi:
        if not show_en:
            parts.append(f'<div class="names hi-only"><p class="hi">{_e(first_hi)}</p><p class="amp">संग</p><p class="hi">{_e(second_hi)}</p></div>')
        elif details.bride_name_hi or details.groom_name_hi:
            parts.append(f'<p class="names-hi">{_e(first_hi)} &nbsp;संग&nbsp; {_e(second_hi)}</p>')
        if details.hosted_by == CardHost.BOTH:
            sentence = f"{_e(groom_hi)} एवं {_e(bride_hi)} के शुभ विवाह के मंगल अवसर पर आप सपरिवार सादर आमंत्रित हैं।"
        else:
            own, other = (bride_hi, groom_hi) if details.hosted_by == CardHost.BRIDE else (groom_hi, bride_hi)
            own_word, other_word = ("सुपुत्री", "सुपुत्र") if details.hosted_by == CardHost.BRIDE else ("सुपुत्र", "सुपुत्री")
            other_parents_hi = (details.groom_parents_hi if details.hosted_by == CardHost.BRIDE else details.bride_parents_hi)
            tail = f" ({other_word} {_e(other_parents_hi)})" if other_parents_hi else ""
            sentence = (f"हमारी {own_word} {_e(own)} का शुभ विवाह {_e(other)}{tail} के साथ होना निश्चित हुआ है। "
                        "इस मंगल अवसर पर आप सपरिवार सादर आमंत्रित हैं।")
            if details.hosted_by == CardHost.GROOM:
                sentence = sentence.replace("हमारी सुपुत्र", "हमारे सुपुत्र")
        parts.append(f'<p class="hi-text">{sentence}</p>')

    fn_date = (fd.date if fd and fd.date else None) or fn.date
    when_en = format_date(fn_date, "en") + (f" · {_e(time)}" if time else "")
    when_hi = format_date(fn_date, "hi") + (f" · {_e(time)}" if time else "")
    if show_en:
        parts.append(f'<p class="when">{when_en}</p>')
    if show_hi:
        parts.append(f'<p class="when hi">{when_hi}</p>')
    if venue:
        parts.append(f'<p class="where">{_e(venue)}</p>')
    if details.venue_address:
        parts.append(f'<p class="address">{_e(details.venue_address)}</p>')

    guest_lines = []
    if show_en:
        guest_lines.append(f'<span>{_e(guest.salutation_en)}</span>')
    if show_hi:
        guest_lines.append(f'<span class="hi">{_e(guest.salutation_hi)}</span>')
    parts.append(f'<p class="guest">{"<br>".join(guest_lines)}</p>')

    if details.hosted_by != CardHost.BOTH and show_hi:
        hosts_hi = details.bride_parents_hi if details.hosted_by == CardHost.BRIDE else details.groom_parents_hi
        if hosts_hi:
            parts.append(f'<p class="hi-text small">निवेदक: {_e(hosts_hi)}</p>')
    if details.rsvp:
        parts.append(f'<p class="rsvp">RSVP · {_e(details.rsvp)}</p>' if show_en else f'<p class="rsvp hi">कृपया सूचित करें · {_e(details.rsvp)}</p>')
    return "".join(parts)


def insert_body(details: CardDetails, function: EventFunction, default_venue: str, guest: Guest) -> str:
    lang = details.language
    fd = details.functions.get(function.id)
    show_en = lang in (CardLanguage.ENGLISH, CardLanguage.BILINGUAL)
    show_hi = lang in (CardLanguage.HINDI, CardLanguage.BILINGUAL)
    venue = (fd.venue if fd and fd.venue else None) or details.venue_name or default_venue
    time = fd.time if fd and fd.time else None
    when_date = (fd.date if fd and fd.date else None) or function.date
    parts = []
    if show_hi and fd and fd.name_hi:
        parts.append(f'<p class="hi-kicker">{_e(fd.name_hi)}</p>')
    if show_en or not (fd and fd.name_hi):
        parts.append(f'<div class="names"><p class="en insert-title">{_e(function.name)}</p></div>')
    if show_en:
        parts.append(f'<p class="when">{format_date(when_date, "en")}{(" · " + _e(time)) if time else ""}</p>')
    if show_hi:
        parts.append(f'<p class="when hi">{format_date(when_date, "hi")}{(" · " + _e(time)) if time else ""}</p>')
    if venue:
        parts.append(f'<p class="where">{_e(venue)}</p>')
    if fd and fd.note:
        parts.append(f'<p class="rsvp">{_e(fd.note)}</p>')
    return "".join(parts)


def _font_faces() -> str:
    faces = []
    for family, stem in FONT_FILES.items():
        for weight in (400, 700):
            for subset in ("latin", "devanagari"):
                path = FONT_DIR / f"{stem}-{subset}-{weight}-normal.woff2"
                if path.exists():
                    rng = "U+0900-097F,U+1CD0-1CF9,U+200C-200D,U+20A8,U+20B9,U+25CC,U+A830-A839,U+A8E0-A8FF" if subset == "devanagari" else "U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+2000-206F,U+2074,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD"
                    faces.append(f"@font-face{{font-family:'{family}';src:url('{path.as_uri()}') format('woff2');"
                                 f"font-weight:{weight};unicode-range:{rng};}}")
    return "".join(faces)


def _template_css(t: CardTemplate, name_scale: float) -> str:
    return f"""
:root{{--bg:{t.bg};--ink:{t.ink};--accent:{t.accent};--muted:{t.muted};}}
.card{{background:{t.bg};}}
.content{{color:var(--ink);font-family:'{t.body_font}','{t.hi_body_font}','Nirmala UI',serif;}}
.kicker{{font-family:'{t.kicker_font or t.display_font}','{t.hi_display_font}',serif;}}
.names .en{{font-family:'{t.display_font}','{t.hi_display_font}',serif;font-size:calc({t.name_size} * {name_scale:.3f});}}
.names .hi,.hi-kicker,.names-hi{{font-family:'{t.hi_display_font}','Nirmala UI',serif;}}
.hi,.hi-text{{font-family:'{t.hi_body_font}','Nirmala UI',sans-serif;}}
.frame{{{t.frame}}}
{t.extra_css}
"""


BASE_CSS = """
*{box-sizing:border-box;margin:0;padding:0}
html,body{background:#ffffff}
.sheet{position:relative;overflow:hidden;page-break-after:always;break-after:page}
.card{position:absolute;overflow:hidden}
.ornament{position:absolute;pointer-events:none}
.ornament svg{display:block;width:100%;height:100%}
.trim{position:absolute}
.frame{position:absolute;inset:5mm;pointer-events:none}
.content{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;text-align:center;padding:16mm 13mm}
.stack{display:flex;flex-direction:column;align-items:center;gap:2.6mm;max-width:100%}
.invocation{font-size:3.6mm;color:var(--accent)}
.kicker{font-size:3.6mm;letter-spacing:.3em;text-transform:uppercase;color:var(--accent)}
.hi-kicker{font-size:9mm;color:var(--accent);line-height:1.2}
.host{font-size:4.2mm;line-height:1.45;color:var(--muted)}
.names{display:flex;flex-direction:column;align-items:center;margin:1.5mm 0}
.names .en{line-height:1.05}
.names .hi{font-size:12mm;line-height:1.3}
.names .amp{font-size:6.5mm;color:var(--accent);line-height:1.3}
.names-hi{font-size:6.5mm;color:var(--ink)}
.parents{font-size:3.7mm;font-style:italic;color:var(--muted)}
.hi-text{font-size:3.7mm;line-height:1.6;color:var(--ink);max-width:92mm}
.hi-text.small{font-size:3.3mm;color:var(--muted)}
.when{font-size:4.6mm;font-weight:700;letter-spacing:.02em;margin-top:1.5mm}
.when.hi{font-size:4.2mm;font-weight:400}
.where{font-size:4.4mm}
.address{font-size:3.4mm;color:var(--muted);max-width:92mm}
.guest{margin-top:2.5mm;padding:2mm 4mm;border-top:.3mm solid var(--accent);border-bottom:.3mm solid var(--accent);font-size:3.8mm;line-height:1.6}
.rsvp{font-size:3.2mm;color:var(--muted)}
.hi-kicker.small{font-size:5.5mm}
.tagline{font-size:4.4mm;color:var(--muted);line-height:1.4;max-width:96mm}
.featuring{font-size:4mm;color:var(--ink)}
.featuring strong{color:var(--accent);font-weight:700}
.highlights{font-size:3.4mm;letter-spacing:.04em;color:var(--muted);max-width:96mm;line-height:1.5}
.insert-title{font-size:11mm !important}
.mark{position:absolute;background:#000}
"""

FIT_SCRIPT = """
for (const content of document.querySelectorAll('.content')) {
  const stack = content.querySelector('.stack');
  const style = getComputedStyle(content);
  const avail = content.clientHeight - parseFloat(style.paddingTop) - parseFloat(style.paddingBottom);
  const availW = content.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
  let z = 1;
  while ((stack.scrollHeight * z > avail || stack.scrollWidth * z > availW + 1) && z > 0.5) { z -= 0.02; stack.style.zoom = z; }
}
"""


def _ornaments(t: CardTemplate) -> str:
    return "".join(f'<div class="ornament" style="{p.css}">{p.svg()}</div>' for p in t.placements)


def _marks(trim_left: float, trim_top: float, w: float, h: float) -> str:
    out = []
    for x in (trim_left, trim_left + w):
        out.append(f'<div class="mark" style="left:{x - 0.125}mm;top:0;width:.25mm;height:{SLUG - 1}mm"></div>')
        out.append(f'<div class="mark" style="left:{x - 0.125}mm;bottom:0;width:.25mm;height:{SLUG - 1}mm"></div>')
    for y in (trim_top, trim_top + h):
        out.append(f'<div class="mark" style="top:{y - 0.125}mm;left:0;height:.25mm;width:{SLUG - 1}mm"></div>')
        out.append(f'<div class="mark" style="top:{y - 0.125}mm;right:0;height:.25mm;width:{SLUG - 1}mm"></div>')
    return "".join(out)


def _name_scale(details: CardDetails) -> float:
    if details.bride_name or details.groom_name:
        longest = max(len(details.bride_name or ""), len(details.groom_name or ""))
        return min(1.0, 11 / longest) if longest > 11 else 1.0
    # An event title wraps across lines, so its longest word and overall length decide.
    words = (details.title or details.featuring or "").split() or [""]
    longest = max(len(w) for w in words)
    scale = min(1.0, 10 / longest) if longest > 10 else 1.0
    total = len(details.title or "")
    return scale * (0.8 if total > 34 else 0.9 if total > 22 else 1.0)


def print_sheet(t: CardTemplate, body: str, size: tuple[float, float]) -> str:
    w, h = size
    pw, ph = w + 2 * (BLEED + SLUG), h + 2 * (BLEED + SLUG)
    return (
        f'<section class="sheet" style="width:{pw}mm;height:{ph}mm">'
        f'<div class="card" style="left:{SLUG}mm;top:{SLUG}mm;width:{w + 2 * BLEED}mm;height:{h + 2 * BLEED}mm">'
        f'{_ornaments(t)}'
        f'<div class="trim" style="left:{BLEED}mm;top:{BLEED}mm;width:{w}mm;height:{h}mm">'
        f'<div class="frame"></div><div class="content"><div class="stack">{body}</div></div></div></div>'
        f'{_marks(SLUG + BLEED, SLUG + BLEED, w, h)}</section>'
    )


def screen_sheet(t: CardTemplate, body: str, size: tuple[float, float], viewport: tuple[int, int]) -> str:
    w, h = size
    vw, vh = viewport
    scale = min(vw / (w * MM_TO_PX), vh / (h * MM_TO_PX)) * 0.94
    left = (vw - w * MM_TO_PX * scale) / 2
    top = (vh - h * MM_TO_PX * scale) / 2
    return (
        f'<section class="sheet" style="width:{vw}px;height:{vh}px;background:#ece6dc">'
        f'<div class="card" style="left:{left:.2f}px;top:{top:.2f}px;width:{w}mm;height:{h}mm;'
        f'transform:scale({scale:.4f});transform-origin:0 0;box-shadow:0 6px 30px rgba(0,0,0,.25)">'
        f'{_ornaments(t)}<div class="trim" style="left:0;top:0;width:{w}mm;height:{h}mm">'
        f'<div class="frame"></div><div class="content"><div class="stack">{body}</div></div></div></div></section>'
    )


def document(t: CardTemplate, sheets: list[str], details: CardDetails, page_size_mm: Optional[tuple[float, float]] = None) -> str:
    page = f"@page{{size:{page_size_mm[0]}mm {page_size_mm[1]}mm;margin:0}}" if page_size_mm else ""
    return (
        f"<!doctype html><html><head><meta charset='utf-8'><style>{_font_faces()}{BASE_CSS}"
        f"{_template_css(t, _name_scale(details))}{page}</style></head><body>{''.join(sheets)}</body></html>"
    )


class CardRenderer:
    def __enter__(self):
        from app.rendering.browser import BrowserSession

        self._session = BrowserSession().__enter__()
        return self

    def __exit__(self, *exc):
        self._session.__exit__(*exc)

    def pdf(self, t: CardTemplate, bodies: list[str], size: tuple[float, float], details: CardDetails) -> bytes:
        w, h = size[0] + 2 * (BLEED + SLUG), size[1] + 2 * (BLEED + SLUG)
        html_text = document(t, [print_sheet(t, b, size) for b in bodies], details, (w, h))
        return self._session.pdf(html_text, (int(w * MM_TO_PX) + 2, int(h * MM_TO_PX) + 2), FIT_SCRIPT,
                                 width=f"{w}mm", height=f"{h}mm", print_background=True, prefer_css_page_size=True)

    def png(self, t: CardTemplate, body: str, size: tuple[float, float], details: CardDetails,
            out_px: tuple[int, int] = (1080, 1350), scale: float = 2.25) -> bytes:
        viewport = (round(out_px[0] / scale), round(out_px[1] / scale))
        html_text = document(t, [screen_sheet(t, body, size, viewport)], details)
        return self._session.png(html_text, viewport, scale, FIT_SCRIPT)


def template(template_id: str) -> CardTemplate:
    return TEMPLATES_BY_ID[template_id]
