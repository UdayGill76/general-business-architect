"""Services the client already has, or doesn't want, so GBA doesn't offer them.

"IEEE convention at Thapar University" means the campus is the venue; "we have our own
photographer" or "catering is arranged by the college" means that stop is covered; "no
need for decor" means it isn't wanted. Each found category is skipped by Logistics and
shown on the plan as arranged by the client, at no cost to the plan.

Plain pattern matching, so the same sentence always gives the same result."""

import re

from app.data.places import INSTITUTIONS

NOT_NEEDED = "not needed"

WORDS = {
    "venue": r"venue|hall|banquet|place",
    "catering": r"caterers?|catering|food|meals?|lunch|dinner",
    "photography": r"photographers?|photography|photos?|videographers?|videography",
    "decor": r"decorators?|decor|decoration|decorations|flowers",
    "entertainment": r"dj|djs|band|music|singers?|entertainment",
    "av_sound": r"sound( system)?|speakers|mics?|microphones?|projectors?|av|audio",
    "cake": r"cake",
    "pandit": r"pandit|panditji|priest|purohit",
    "security": r"security|bouncers|guards",
    "printing": r"printing|prints|kits|badges|invitations?|invites",
}

_HAVE = r"(?:we|i)(?:'ve| have| already have| will have|'ll have| are bringing|'re bringing| will bring| bring| arranged| booked| got| hired)"
_ARRANGED = r"(?:is|are|has been|have been|will be)\s+(?:already\s+)?(?:arranged|booked|sorted|taken care of|handled|covered|provided|organi[sz]ed|done)"
_BY_HOST = r"(?:by|from)\s+(?:us|me|the (?:college|university|institute|organi[sz]ers|family|company|office|client))"
_HOST_PROVIDES = r"(?:college|university|institute|company|office|organi[sz]ers|family)\s+(?:will\s+)?(?:provides?|arranges?|handles?|gives?|covers?)\s+(?:the\s+)?"

# Places that are the venue when the event is "at" them.
_OWN_PLACE = re.compile(
    r"\b(?:at|in|inside|on)\s+(?:our|my)\s+(own\s+)?(home|house|place|residence|office|campus|college|school|"
    r"university|institute|farm ?house|farm|society|club ?house|auditorium|hall|premises|ground|lawn|terrace|"
    r"rooftop|flat|apartment|villa|bungalow|haveli)\b|"
    r"\b(?:at|in|inside)\s+the\s+(college|university|institute|school|campus|company|office)(?:'s)?\s*"
    r"(auditorium|hall|campus|premises|ground|lawn|seminar hall|conference room)?\b", re.I)
_VENUE_FIXED = re.compile(
    r"\b(?:venue|hall|place)\s+(?:is|has been)\s+(?:already\s+)?(?:booked|sorted|fixed|arranged|finali[sz]ed|ours|"
    r"taken care of|decided)\b|\b" + _HAVE + r"\s+(?:a |the |our |my )?(?:own )?(?:venue|hall)\b|\bown venue\b", re.I)
_NO_ADVERB = r"(?:no need (?:for|of)|(?:don'?t|do not|won'?t|will not) (?:need|want|require)|without|skip(?:ping)?)"


def _institution(text: str) -> str | None:
    """The campus named as the place of the event: "at Thapar University", "in TIET"."""
    lower = text.lower()
    for key in sorted(INSTITUTIONS, key=len, reverse=True):
        m = re.search(rf"\b(?:at|in|inside|on)\s+(?:the\s+)?({re.escape(key)}(?:\s+(?:university|institute|"
                      rf"college|campus|auditorium|hall)(?:\s+(?:campus|auditorium|hall))?)?)\b", lower)
        if m:
            span = text[m.start(1):m.end(1)]
            return " ".join(w if w.isupper() else w.capitalize() for w in span.split())
    return None


def detect(text: str) -> dict[str, str]:
    """{category: what the client has (or "not needed")} found in the text."""
    found: dict[str, str] = {}
    if not text:
        return found
    campus = _institution(text)
    if campus:
        found["venue"] = campus
    else:
        m = _OWN_PLACE.search(text)
        if m:
            found["venue"] = f"your {' '.join(w for w in m.groups() if w).strip().lower()}" if m.group(0).lower().split()[1] in ("our", "my") \
                else f"the {' '.join(w for w in m.groups() if w).strip().lower()}"
        elif _VENUE_FIXED.search(text):
            found["venue"] = "your own venue"
    for category, words in WORDS.items():
        if category == "venue":
            continue
        w = rf"(?:{words})"
        if re.search(rf"\b{_NO_ADVERB}\s+(?:a |an |the |any )?(?:separate |outside )?{w}\b", text, re.I) or \
                re.search(rf"\bno\s+{w}\s+(?:needed|required|please)\b", text, re.I):
            found[category] = NOT_NEEDED
            continue
        if re.search(rf"\b{_HAVE}\s+(?:a |an |the |our |my )?(?:own )?(?:\w+\s+)?{w}\b", text, re.I) or \
                re.search(rf"\b(?:our|my) own\s+(?:\w+\s+)?{w}\b", text, re.I) or \
                re.search(rf"\b{w}\s+{_ARRANGED}\b", text, re.I) or \
                re.search(rf"\b{w}\s+(?:is\s+|are\s+)?{_BY_HOST}\b", text, re.I) or \
                re.search(rf"\b{_HOST_PROVIDES}{w}\b", text, re.I):
            found[category] = "arranged by you"
    return found


def label(note: str) -> str:
    return "not needed" if note == NOT_NEEDED else note
