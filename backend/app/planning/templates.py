"""Which vendor categories an event needs, by kind of event. A conference needs sound
and printed kits rather than a mandap decorator; a puja needs a pandit; a college
fest needs sound and security. Order is the order Logistics offers them in, venue
first because its per-plate price can already include the food.

event_kind picks the template. event_type (wedding / corporate / private_party /
other) is kept separately because the compliance registry is keyed on it.
"""

import re
from enum import Enum

from app.models.schemas import EventType, VendorCategory as C


class EventKind(str, Enum):
    WEDDING = "wedding"
    CONFERENCE = "conference"
    BIRTHDAY = "birthday"
    COLLEGE_FEST = "college_fest"
    RELIGIOUS = "religious"
    CONCERT = "concert"
    PRIVATE_PARTY = "private_party"
    OTHER = "other"


TEMPLATES: dict[EventKind, tuple[list[C], set[C]]] = {
    EventKind.WEDDING: ([C.VENUE, C.CATERING, C.DECOR, C.PHOTOGRAPHY, C.ENTERTAINMENT], {C.VENUE, C.CATERING}),
    EventKind.CONFERENCE: ([C.VENUE, C.CATERING, C.AV_SOUND, C.PRINTING, C.PHOTOGRAPHY], {C.VENUE, C.CATERING, C.AV_SOUND}),
    EventKind.BIRTHDAY: ([C.VENUE, C.CATERING, C.CAKE, C.DECOR, C.ENTERTAINMENT, C.PHOTOGRAPHY], {C.VENUE, C.CATERING}),
    EventKind.COLLEGE_FEST: ([C.VENUE, C.AV_SOUND, C.SECURITY, C.CATERING, C.DECOR, C.PHOTOGRAPHY], {C.VENUE, C.AV_SOUND, C.SECURITY}),
    EventKind.RELIGIOUS: ([C.VENUE, C.PANDIT, C.CATERING, C.DECOR, C.AV_SOUND], {C.PANDIT}),
    EventKind.CONCERT: ([C.VENUE, C.AV_SOUND, C.SECURITY, C.CATERING, C.PHOTOGRAPHY], {C.VENUE, C.AV_SOUND, C.SECURITY}),
    EventKind.PRIVATE_PARTY: ([C.VENUE, C.CATERING, C.DECOR, C.ENTERTAINMENT, C.PHOTOGRAPHY], {C.VENUE, C.CATERING}),
    EventKind.OTHER: ([C.VENUE, C.CATERING, C.DECOR, C.PHOTOGRAPHY, C.ENTERTAINMENT], {C.VENUE, C.CATERING}),
}

# "banquet": per-plate halls with food included. "hire": a hall or ground rented for a
# flat fee with no food, which is how fests and concerts are actually held.
HIRE_VENUE_KINDS = {EventKind.COLLEGE_FEST, EventKind.CONCERT}


def venue_style_for(event_kind: str | None) -> str:
    return "hire" if EventKind(event_kind or EventKind.OTHER) in HIRE_VENUE_KINDS else "banquet"


COMPLIANCE_TYPE = {
    EventKind.WEDDING: EventType.WEDDING,
    EventKind.CONFERENCE: EventType.CORPORATE,
    EventKind.BIRTHDAY: EventType.PRIVATE_PARTY,
    EventKind.PRIVATE_PARTY: EventType.PRIVATE_PARTY,
    EventKind.COLLEGE_FEST: EventType.OTHER,
    EventKind.RELIGIOUS: EventType.OTHER,
    EventKind.CONCERT: EventType.OTHER,
    EventKind.OTHER: EventType.OTHER,
}

# Checked in this order, so "birthday party" is a birthday and "corporate puja" a puja.
_KIND_PATTERNS: list[tuple[EventKind, str]] = [
    (EventKind.WEDDING, r"wedding|marriage|shaadi|shadi|vivah|engagement|roka|sagai|reception|sangeet|mehendi|mehndi|haldi|baraat"),
    (EventKind.RELIGIOUS, r"puja|pooja|havan|hawan|kirtan|jagran|jagrata|satsang|path\b|akhand|griha pravesh|mundan|namkaran|katha|bhandara|langar"),
    (EventKind.COLLEGE_FEST, r"college fest|fest\b|techfest|tech fest|cultural fest|annual fest|freshers|farewell night|youth festival|hackathon"),
    (EventKind.CONCERT, r"concert|live show|music night|gig\b|stand-?up|comedy show|music festival|dj night|garba|dandiya"),
    (EventKind.CONFERENCE, r"conference|convention|conclave|convocation|seminar|summit|symposium|workshop|expo\b|exhibition|product launch|product reveal|launch event|launch party|unveil|corporate|offsite|town ?hall|meetup|agm\b|award|ieee|acm\b"),
    (EventKind.BIRTHDAY, r"birthday|b'?day|bday"),
    (EventKind.PRIVATE_PARTY, r"anniversary|party|get-?together|reunion|baby shower|farewell|retirement|graduation|kitty"),
]


def event_kind_for(*texts: str | None) -> EventKind:
    blob = " ".join(t for t in texts if t).lower()
    for kind, pattern in _KIND_PATTERNS:
        if re.search(pattern, blob):
            return kind
    return EventKind.OTHER


def categories_for(event_kind: str | None) -> list[C]:
    return TEMPLATES[EventKind(event_kind or EventKind.OTHER)][0]


def essential_for(event_kind: str | None) -> set[C]:
    return TEMPLATES[EventKind(event_kind or EventKind.OTHER)][1]
