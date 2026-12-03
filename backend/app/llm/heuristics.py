"""Rule-based natural-language intent parsing. This is the "mock" LLM provider's
implementation — it requires no API key and is what lets the whole GBA pipeline run
end-to-end out of the box (per project decision: mock-first, real LLMs wired in later
without changing any agent code, since agents only depend on the LLMProvider
interface, not on a specific backend).
"""

import re
from datetime import date

from app.models.schemas import EventType, MarriageAct, MusicKind, TaskSpec, VenueType, main_function

_MULTIPLIERS = {
    "k": 1_000,
    "thousand": 1_000,
    "lakh": 100_000,
    "lakhs": 100_000,
    "lac": 100_000,
    "lacs": 100_000,
    "lakh rupees": 100_000,
    "l": 100_000,
    "lk": 100_000,
    "lkh": 100_000,
    "crore": 10_000_000,
    "crores": 10_000_000,
    "cr": 10_000_000,
    "cro": 10_000_000,
}

_KNOWN_CITIES = [
    "Patiala", "Chandigarh", "Delhi", "New Delhi", "Mumbai", "Bangalore", "Bengaluru",
    "Jaipur", "Pune", "Hyderabad", "Kolkata", "Chennai", "Gurgaon", "Gurugram", "Noida",
]

_OCCASION_KEYWORDS = [
    "wedding", "marriage", "sangeet", "mehendi", "haldi", "birthday", "anniversary", "engagement", "reception",
    "corporate event", "conference", "seminar", "product launch", "product reveal", "graduation",
    "farewell", "retirement", "baby shower", "festival", "corporate", "party",
    "college fest", "fest", "hackathon", "summit", "workshop", "puja", "pooja", "havan", "kirtan", "jagran",
    "satsang", "griha pravesh", "mundan", "katha", "concert", "music night", "comedy show", "garba", "dandiya",
    "convention", "conclave", "convocation", "symposium", "expo", "exhibition", "alumni meet", "meetup",
    "get-together", "reunion", "workshop", "townhall", "offsite",
]

_PREFERENCE_KEYWORDS = [
    "vegetarian", "non-vegetarian", "non veg", "veg", "outdoor", "indoor", "rooftop",
    "garden", "luxury", "budget-friendly", "budget friendly", "live music", "dj",
    "band", "photography", "candid", "cinematic", "decor", "themed", "traditional",
    "minimal", "corporate", "formal", "seafood", "multi-cuisine", "farmhouse", "hotel", "banquet",
    "lawn", "heritage", "jain", "floral", "drone",
]

# Units must end at a word boundary so "5L" and "5 lakh" read as five lakh but the
# "l" in "50 ladies" or the "k" in "100 kids" is not taken as a unit.
_NUMBER_RE = re.compile(
    r"([\d,]+(?:\.\d+)?)\s*(lakhs?|lacs?|lkh|lk|l|crores?|cro|cr|thousand|k)?(?![a-z])", re.IGNORECASE
)
_GUEST_RE = re.compile(
    r"(\d[\d,]*)\s*(?:\+\s*)?(guests?|people|persons?|pax|attendees|delegates|participants|students|visitors|members|devotees|kids|children|employees|audience)", re.IGNORECASE
)


def _to_amount(number_str: str, multiplier_word: str | None) -> float:
    value = float(number_str.replace(",", ""))
    if multiplier_word:
        value *= _MULTIPLIERS.get(multiplier_word.lower(), 1)
    return value


_MIN_BUDGET = 1000  # no event is planned on less; a smaller figure is a misread unit, so ask instead


def _amounts(text: str) -> list[float]:
    """Every amount in the text, in order, skipping guest counts ("100 guests")."""
    guest_spans = [m.span(1) for m in _GUEST_RE.finditer(text)]
    found = []
    for m in _NUMBER_RE.finditer(text):
        if not m.group(1).strip(",") or m.span(1) in guest_spans:
            continue
        found.append(_to_amount(m.group(1), m.group(2)))
    return found


def _budget_in(text: str) -> float | None:
    lower = text.lower()
    budget_idx = lower.rfind("budget")
    if budget_idx != -1:
        plausible = [a for a in _amounts(text[budget_idx: budget_idx + 60]) if a >= _MIN_BUDGET]
        if plausible:
            return round(plausible[0], 2)
    # Ignore tiny bare numbers (guest counts, dates, "5" when "5L" was meant) unless they
    # carry a unit that makes them large.
    plausible = [a for a in _amounts(text) if a >= _MIN_BUDGET]
    return round(max(plausible), 2) if plausible else None


def parse_budget(text: str) -> float | None:
    """The budget, preferring the latest message: a follow-up is joined to the earlier
    request with a newline, so a correction such as "i said 5L not 5" on the last line
    overrides an amount stated before it."""
    for line in reversed(text.splitlines()):
        amount = _budget_in(line)
        if amount is not None:
            return amount
    return None


def parse_guest_count(text: str) -> int | None:
    """The guest count from the latest message that states one (see parse_budget)."""
    for line in reversed(text.splitlines()):
        match = _GUEST_RE.search(line)
        if match:
            return int(match.group(1).replace(",", ""))
    return None


def parse_occasion(text: str) -> str | None:
    """The first known occasion word in the text, tolerating small typos
    ("conevtion" -> "convention", "weding" -> "wedding") for words of 6+ letters."""
    import difflib

    lower = text.lower()
    for kw in _OCCASION_KEYWORDS:
        if kw in lower:
            return kw
    single_words = [kw for kw in _OCCASION_KEYWORDS if " " not in kw and len(kw) >= 6]
    for token in re.findall(r"[a-z]{6,}", lower):
        close = difflib.get_close_matches(token, single_words, n=1, cutoff=0.8)
        if close:
            return close[0]
    return None


def parse_city(text: str) -> str | None:
    lower = text.lower()
    for city in _KNOWN_CITIES:
        if city.lower() in lower:
            return "Delhi" if city.lower() == "new delhi" else ("Bangalore" if city.lower() == "bengaluru" else city)
    from app.data.places import find_place_in_text

    place = find_place_in_text(text)
    return place.city if place else None


def parse_preferences(text: str) -> list[str]:
    lower = text.lower()
    found = []
    for kw in _PREFERENCE_KEYWORDS:
        if kw in lower and kw not in found:
            found.append(kw)
    return found


_MONTHS = {
    name: index
    for index, names in enumerate(
        [
            ("jan", "january"), ("feb", "february"), ("mar", "march"), ("apr", "april"),
            ("may",), ("jun", "june"), ("jul", "july"), ("aug", "august"),
            ("sep", "sept", "september"), ("oct", "october"), ("nov", "november"), ("dec", "december"),
        ],
        start=1,
    )
    for name in names
}
_MONTH_ALT = "|".join(sorted(_MONTHS, key=len, reverse=True))
_ISO_DATE_RE = re.compile(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b")
_NUMERIC_DATE_RE = re.compile(r"\b(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})\b")
_DAY_MONTH_RE = re.compile(
    rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?({_MONTH_ALT})\b\.?,?(?:\s+(\d{{4}}))?", re.IGNORECASE
)
_MONTH_DAY_RE = re.compile(
    rf"\b({_MONTH_ALT})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?\b,?(?:\s+(\d{{4}}))?", re.IGNORECASE
)


def _safe_date(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _resolve_year(month: int, day: int, year: str | None, today: date) -> date | None:
    if year:
        return _safe_date(int(year), month, day)
    candidate = _safe_date(today.year, month, day)
    if candidate and candidate < today:
        candidate = _safe_date(today.year + 1, month, day)
    return candidate


MAX_YEARS_AHEAD = 5


def event_date_problem(value: date, today: date | None = None) -> str | None:
    """Why a date can't be the event date, or None if it can. An event is planned for
    today or later, and not more than MAX_YEARS_AHEAD years out (a typo like 2062)."""
    today = today or date.today()
    if value < today:
        return f"{value.strftime('%d %B %Y').lstrip('0')} has already passed. Choose today or a later date."
    if value.year > today.year + MAX_YEARS_AHEAD:
        return f"{value.year} is more than {MAX_YEARS_AHEAD} years away. Check the year."
    return None


def parse_date(text: str, today: date | None = None) -> str | None:
    """The event date in the text as YYYY-MM-DD, or None. A date that has already passed
    (or is implausibly far off) is not taken as the event date; the details card then
    asks for it, and that card refuses past dates too."""
    today = today or date.today()
    found = _parse_date_any(text, today)
    if found is None or event_date_problem(date.fromisoformat(found), today):
        return None
    return found


def _parse_date_any(text: str, today: date) -> str | None:
    match = _ISO_DATE_RE.search(text)
    if match:
        parsed = _safe_date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
        return parsed.isoformat() if parsed else None
    match = _NUMERIC_DATE_RE.search(text)
    if match:
        parsed = _safe_date(int(match.group(3)), int(match.group(2)), int(match.group(1)))
        return parsed.isoformat() if parsed else None
    match = _DAY_MONTH_RE.search(text)
    if match:
        parsed = _resolve_year(_MONTHS[match.group(2).lower()], int(match.group(1)), match.group(3), today)
        return parsed.isoformat() if parsed else None
    match = _MONTH_DAY_RE.search(text)
    if match:
        parsed = _resolve_year(_MONTHS[match.group(1).lower()], int(match.group(2)), match.group(3), today)
        return parsed.isoformat() if parsed else None
    return None


_VENUE_TYPE_KEYWORDS = [
    (VenueType.FARMHOUSE, ("farmhouse", "farm house", "farm-house")),
    (VenueType.BANQUET_HALL, ("banquet", "marriage palace", "marriage hall", "wedding hall")),
    (VenueType.HOTEL, ("hotel", "resort")),
    (VenueType.COMMUNITY_CENTRE, ("community centre", "community center", "community hall")),
    (VenueType.OPEN_GROUND, ("open ground", "public ground", "maidan")),
    (VenueType.RESIDENCE, ("at home", "our home", "my home", "residence", "our house", "my house")),
]


def parse_venue_type(text: str) -> VenueType | None:
    lower = text.lower()
    for venue_type, keywords in _VENUE_TYPE_KEYWORDS:
        if any(keyword in lower for keyword in keywords):
            return venue_type
    return None


_EVENT_TYPE_BY_OCCASION = {
    "wedding": EventType.WEDDING,
    "marriage": EventType.WEDDING,
    "engagement": EventType.WEDDING,
    "reception": EventType.WEDDING,
    "sangeet": EventType.WEDDING,
    "mehendi": EventType.WEDDING,
    "haldi": EventType.WEDDING,
    "convention": EventType.CORPORATE,
    "conclave": EventType.CORPORATE,
    "symposium": EventType.CORPORATE,
    "summit": EventType.CORPORATE,
    "expo": EventType.CORPORATE,
    "exhibition": EventType.CORPORATE,
    "workshop": EventType.CORPORATE,
    "corporate event": EventType.CORPORATE,
    "corporate": EventType.CORPORATE,
    "conference": EventType.CORPORATE,
    "seminar": EventType.CORPORATE,
    "product launch": EventType.CORPORATE,
    "product reveal": EventType.CORPORATE,
    "unveiling": EventType.CORPORATE,
    "launch": EventType.CORPORATE,
    "birthday": EventType.PRIVATE_PARTY,
    "anniversary": EventType.PRIVATE_PARTY,
    "party": EventType.PRIVATE_PARTY,
    "baby shower": EventType.PRIVATE_PARTY,
    "graduation": EventType.PRIVATE_PARTY,
    "farewell": EventType.PRIVATE_PARTY,
    "retirement": EventType.PRIVATE_PARTY,
}


def event_type_for(occasion: str | None) -> EventType:
    if not occasion:
        return EventType.OTHER
    lower = occasion.lower()
    for keyword, event_type in sorted(_EVENT_TYPE_BY_OCCASION.items(), key=lambda kv: len(kv[0]), reverse=True):
        if keyword in lower:
            return event_type
    return EventType.OTHER


_NEGATORS = r"(?:no|without|zero|not serving|won't serve|will not serve|won't have|will not have|skip(?:ping)?)\s+(?:any\s+|a\s+)?"

_BOOLEAN_FACT_PATTERNS = {
    "serves_alcohol": (
        [r"\balcohol\b", r"\bliquor\b", r"\bdrinks\b", r"\bopen bar\b", r"\bbar\b", r"\bcocktails?\b",
         r"\bwhisk(?:e)?y\b", r"\bbeer\b", r"\bwine\b"],
        [_NEGATORS + r"(?:alcohol|liquor|drinks|bar)\b", r"\bdry (?:wedding|event|party|function)\b",
         r"\balcohol[- ]free\b"],
    ),
    "public_road_procession": (
        [r"(?:baraat|procession)[^.\n]*\b(?:road|street|public)\b", r"\b(?:road|street)[^.\n]*\b(?:baraat|procession)\b"],
        [_NEGATORS + r"(?:baraat|procession)\b", r"(?:baraat|procession)[^.\n]*\b(?:inside|within) the (?:venue|premises)\b"],
    ),
    "temporary_structure": (
        [r"\bpandals?\b", r"\btents?\b", r"\bshamiana\b", r"\bmarquee\b"],
        [_NEGATORS + r"(?:pandal|tent|shamiana|marquee)s?\b"],
    ),
    "generator": (
        [r"\bgenerators?\b", r"\bgenset\b", r"\bdg set\b"],
        [_NEGATORS + r"(?:generator|genset)s?\b"],
    ),
    "drone": (
        [r"\bdrones?\b"],
        [_NEGATORS + r"drones?\b"],
    ),
    "ticketed": (
        [r"\bticket(?:ed|s)?\b", r"\bsponsor(?:ed|s|ship)?\b"],
        [r"\bnot ticketed\b", _NEGATORS + r"tickets?\b", r"\bfree entry\b"],
    ),
}

_MUSIC_PATTERNS = {
    MusicKind.DJ: ([r"\bdj\b", r"\bdisc jockey\b"], [_NEGATORS + r"dj\b"]),
    MusicKind.LIVE_BAND: ([r"\blive (?:band|music)\b", r"\bband\b", r"\borchestra\b"], [_NEGATORS + r"(?:live )?(?:band|music)\b"]),
    MusicKind.RECORDED: ([r"\bmusic system\b", r"\bsound system\b", r"\bspeakers?\b"], [_NEGATORS + r"(?:music|sound) system\b"]),
}

_MARRIAGE_ACT_PATTERNS = [
    (MarriageAct.SPECIAL, [r"special marriage act", r"\bsma\b", r"court marriage"]),
    (MarriageAct.HINDU, [r"hindu marriage act", r"\bhma\b"]),
    (MarriageAct.ANAND, [r"anand (?:karaj|marriage act)"]),
]


def _tri_state(lower: str, positives: list[str], negatives: list[str]) -> bool | None:
    if any(re.search(p, lower) for p in negatives):
        return False
    if any(re.search(p, lower) for p in positives):
        return True
    return None


def parse_event_facts(text: str) -> dict:
    lower = text.lower()
    facts = {}
    for fact, (positives, negatives) in _BOOLEAN_FACT_PATTERNS.items():
        value = _tri_state(lower, positives, negatives)
        if value is not None:
            facts[fact] = value
    music = [kind for kind, (positives, negatives) in _MUSIC_PATTERNS.items() if _tri_state(lower, positives, negatives)]
    if music:
        facts["music"] = music
    return facts


def parse_marriage_act(text: str) -> MarriageAct | None:
    lower = text.lower()
    for act, patterns in _MARRIAGE_ACT_PATTERNS:
        if any(re.search(p, lower) for p in patterns):
            return act
    return None


_REQUIRED_FIELD_NAMES = ("occasion", "guest_count", "budget")


def parse_task_spec_or_missing(raw_request: str) -> tuple[TaskSpec | None, list[str]]:
    """The mock provider's intent parse. occasion/guest_count/budget are required —
    each one missing means the pipeline downstream can't do its job (Financial has no
    budget to validate against, Logistics has no guest count to price per-guest or
    filter venue capacity by). Returns (None, [missing field names]) rather than
    guessing at any of them, so the caller can ask instead of silently proceeding on
    invented values: a vague request like "hello"
    should not turn into a full proposal."""
    values = {
        "occasion": parse_occasion(raw_request),
        "guest_count": parse_guest_count(raw_request),
        "budget": parse_budget(raw_request),
    }
    missing = [name for name in _REQUIRED_FIELD_NAMES if values[name] is None]
    if missing:
        return None, missing

    event_date = parse_date(raw_request)
    venue_type = parse_venue_type(raw_request)
    return (
        TaskSpec(
            raw_request=raw_request,
            occasion=values["occasion"],
            event_type=event_type_for(values["occasion"]),
            guest_count=values["guest_count"],
            budget=values["budget"],
            city=parse_city(raw_request),
            date=event_date,
            venue_type=venue_type,
            marriage_act=parse_marriage_act(raw_request),
            preferences=parse_preferences(raw_request),
            functions=[
                main_function(values["occasion"], event_date, venue_type, values["guest_count"], **parse_event_facts(raw_request))
            ],
        ),
        [],
    )
