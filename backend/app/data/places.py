"""Resolves any Indian place name to (canonical city, state, price tier), offline and
deterministically, so planning works for a request from anywhere in India rather
than only the cities the vendor catalog happens to cover.

Tier comes from an official source: the Department of Expenditure's HRA city
classification (geo/hra_classification.json, O.M. No. 2/5/2017-E.II(B)). X cities
are tier 1, Y cities tier 2, and every other city or town tier 3, which is the
Annexure's own residual rule. It is a proxy for local price levels, not a price list.

State for towns outside the X/Y list comes from an MIT-licensed list of ~1,200
Indian cities (geo/cities.json). A place in neither list still resolves, as tier 3,
with its state taken from the request text when the user named one.
"""

import difflib
import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

GEO_DIR = Path(__file__).parent / "geo"
TIER_BY_CLASS = {"X": 1, "Y": 2, "Z": 3}

STATES = [
    "Andaman and Nicobar Islands", "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chandigarh",
    "Chhattisgarh", "Dadra and Nagar Haveli and Daman and Diu", "Delhi", "Goa", "Gujarat", "Haryana",
    "Himachal Pradesh", "Jammu and Kashmir", "Jharkhand", "Karnataka", "Kerala", "Ladakh", "Lakshadweep",
    "Madhya Pradesh", "Maharashtra", "Manipur", "Meghalaya", "Mizoram", "Nagaland", "Odisha", "Puducherry",
    "Punjab", "Rajasthan", "Sikkim", "Tamil Nadu", "Telangana", "Tripura", "Uttar Pradesh", "Uttarakhand",
    "West Bengal",
]
_STATE_ALIASES = {
    "orissa": "Odisha", "pondicherry": "Puducherry", "j&k": "Jammu and Kashmir", "jammu & kashmir": "Jammu and Kashmir",
    "up": "Uttar Pradesh", "mp": "Madhya Pradesh", "hp": "Himachal Pradesh", "uttaranchal": "Uttarakhand",
    "dadra and nagar haveli": "Dadra and Nagar Haveli and Daman and Diu", "daman and diu": "Dadra and Nagar Haveli and Daman and Diu",
    "ncr": "Delhi", "delhi ncr": "Delhi", "nct of delhi": "Delhi", "tamilnadu": "Tamil Nadu",
}

# Places that are not in either dataset but come up often for events; state only,
# tier stays the residual Z / 3.
_EXTRA_PLACES = {
    "leh": "Ladakh", "kargil": "Ladakh", "gangtok": "Sikkim", "ooty": "Tamil Nadu", "udhagamandalam": "Tamil Nadu",
    "kodaikanal": "Tamil Nadu", "munnar": "Kerala", "alleppey": "Kerala", "alappuzha": "Kerala", "coorg": "Karnataka",
    "kodagu": "Karnataka", "hampi": "Karnataka", "mussoorie": "Uttarakhand", "nainital": "Uttarakhand",
    "jim corbett": "Uttarakhand", "pushkar": "Rajasthan", "jaisalmer": "Rajasthan", "mount abu": "Rajasthan",
    "lonavala": "Maharashtra", "mahabaleshwar": "Maharashtra", "darjeeling": "West Bengal", "kasauli": "Himachal Pradesh",
    "dharamshala": "Himachal Pradesh", "mcleodganj": "Himachal Pradesh", "port blair": "Andaman and Nicobar Islands",
    "panaji": "Goa", "panjim": "Goa", "north goa": "Goa", "south goa": "Goa", "goa": "Goa", "mohali": "Punjab",
    "sas nagar": "Punjab", "zirakpur": "Punjab", "panchkula": "Haryana", "khajjiar": "Himachal Pradesh",
    # District towns and destinations missing from the city list (added 2026-12-02).
    "abohar": "Punjab",
    "ambala": "Haryana",
    "kurukshetra": "Haryana",
    "katra": "Jammu and Kashmir",
    "haldwani": "Uttarakhand",
    "ayodhya": "Uttar Pradesh",
    "faizabad": "Uttar Pradesh",
    "muzaffarnagar": "Uttar Pradesh",
    "mainpuri": "Uttar Pradesh",
    "basti": "Uttar Pradesh",
    "deoria": "Uttar Pradesh",
    "jaunpur": "Uttar Pradesh",
    "ballia": "Uttar Pradesh",
    "bulandshahr": "Uttar Pradesh",
    "bodh gaya": "Bihar",
    "sri ganganagar": "Rajasthan",
    "chittorgarh": "Rajasthan",
    "neemrana": "Rajasthan",
    "kutch": "Gujarat",
    "bhuj": "Gujarat",
    "gandhidham": "Gujarat",
    "mehsana": "Gujarat",
    "morbi": "Gujarat",
    "junagadh": "Gujarat",
    "dewas": "Madhya Pradesh",
    "khandwa": "Madhya Pradesh",
    "chhindwara": "Madhya Pradesh",
    "katni": "Madhya Pradesh",
    "jalgaon": "Maharashtra",
    "chandrapur": "Maharashtra",
    "alibaug": "Maharashtra",
    "kalyan": "Maharashtra",
    "tumakuru": "Karnataka",
    "tumkur": "Karnataka",
    "bidar": "Karnataka",
    "kumarakom": "Kerala",
    "thoothukudi": "Tamil Nadu",
    "tuticorin": "Tamil Nadu",
    "dindigul": "Tamil Nadu",
    "hosur": "Tamil Nadu",
    "nalgonda": "Telangana",
    "berhampur": "Odisha",
    "balasore": "Odisha",
    "haldia": "West Bengal",
    "burdwan": "West Bengal",
    "bardhaman": "West Bengal",
    "itanagar": "Arunachal Pradesh",
}

# Institutions people name instead of their city ("host it at Thapar"). Checked before
# city names, longest first; each maps to a city in GBA's place lists.
INSTITUTIONS = {
    "thapar": "Patiala", "tiet": "Patiala", "punjabi university": "Patiala",
    "panjab university": "Chandigarh", "pec chandigarh": "Chandigarh", "chitkara": "Chandigarh",
    "iit delhi": "Delhi", "delhi university": "Delhi", "jnu": "Delhi", "jamia": "Delhi", "dtu": "Delhi", "nsut": "Delhi",
    "iit bombay": "Mumbai", "iit madras": "Chennai", "anna university": "Chennai", "srm": "Chennai",
    "iit kanpur": "Kanpur", "iit kharagpur": "Kharagpur", "iit roorkee": "Roorkee", "iit guwahati": "Guwahati",
    "iit hyderabad": "Hyderabad", "iiit hyderabad": "Hyderabad", "iisc": "Bengaluru", "iim bangalore": "Bengaluru",
    "iim ahmedabad": "Ahmedabad", "bits pilani": "Pilani", "bits goa": "Goa", "vit vellore": "Vellore",
    "manipal": "Udupi", "lpu": "Phagwara", "lovely professional": "Phagwara", "amity": "Noida",
    "nit kurukshetra": "Kurukshetra", "nit trichy": "Tiruchirappalli", "nit warangal": "Warangal",
    "jadavpur": "Kolkata", "iiser pune": "Pune", "coep": "Pune", "bhu": "Varanasi", "amu": "Aligarh",
}

# Dataset names that are also common English or Hindi words; matching these inside a
# free-text request would misfire ("bar" in "open bar"), so they only resolve when
# passed as an explicit city value, never by scanning request text.
_TEXT_SCAN_STOPWORDS = {
    "bar", "mau", "una", "rewa", "gaya", "bhadra", "sultan", "nagar", "mandi", "deoli", "kota", "palia", "ranga",
    "kaman", "rajgir", "khair", "ahmed", "sambhal", "chanda", "mana", "achhnera", "aron", "nagina", "nawa",
    "neem", "phalodi", "pali", "bali", "sikar", "rampur", "tonk", "bari", "mehsana", "morena", "jind", "hansi",
}


@dataclass(frozen=True)
class ResolvedPlace:
    city: str
    state: str | None
    tier: int
    hra_class: str
    known: bool
    source: str


def _norm(text: str) -> str:
    text = text.lower().strip()
    text = re.sub(r"\b(city|district|town)\b", " ", text)
    return re.sub(r"[^a-z&\- ]+", " ", re.sub(r"\s+", " ", text)).strip(" -")


@lru_cache(maxsize=1)
def _hra() -> tuple[dict[str, tuple[str, str, str]], str]:
    data = json.loads((GEO_DIR / "hra_classification.json").read_text(encoding="utf-8"))
    index: dict[str, tuple[str, str, str]] = {}
    for cls in ("X", "Y"):
        for row in data[cls]:
            for name in [row["city"], *row["aliases"]]:
                index[_norm(name)] = (row["city"], row["state"], cls)
    return index, data["source"]["title"]


@lru_cache(maxsize=1)
def _cities() -> dict[str, list[str]]:
    data = json.loads((GEO_DIR / "cities.json").read_text(encoding="utf-8"))
    index: dict[str, list[str]] = {}
    for row in data["cities"]:
        index.setdefault(_norm(row["name"]), []).append(row["state"])
    for name, state in _EXTRA_PLACES.items():
        index.setdefault(name, []).append(state)
    return index


def state_in_text(text: str) -> str | None:
    lower = f" {_norm(text)} "
    for state in sorted(STATES, key=len, reverse=True):
        if f" {state.lower()} " in lower:
            return state
    for alias, state in _STATE_ALIASES.items():
        if f" {alias} " in lower:
            return state
    return None


def resolve_place(name: str | None, context: str = "") -> ResolvedPlace | None:
    """Exact (or alias) lookup first, then a close spelling match. `context` is the
    full request text, used to pick between same-named towns in different states."""
    if not name or not name.strip():
        return None
    key = _norm(name)
    hra, hra_title = _hra()
    hinted_state = state_in_text(context) if context else None

    cities = _cities()
    if key in hra:
        city, state, cls = hra[key]
        if not (hinted_state and hinted_state != state and hinted_state in cities.get(key, [])):
            return ResolvedPlace(city, state, TIER_BY_CLASS[cls], cls, True, hra_title)

    match = key if key in cities else None
    if match is None:
        close = difflib.get_close_matches(key, list(hra) + list(cities), n=1, cutoff=0.86)
        if close and close[0] in hra:
            city, state, cls = hra[close[0]]
            return ResolvedPlace(city, state, TIER_BY_CLASS[cls], cls, True, hra_title)
        match = close[0] if close else None

    if match is not None:
        states = cities[match]
        state = hinted_state if hinted_state in states else states[0]
        return ResolvedPlace(match.title(), state, 3, "Z", True, "Indian-Cities-JSON (MIT) + HRA residual class Z")

    return ResolvedPlace(name.strip().title(), hinted_state, 3, "Z", False, "not in GBA's place lists; tier assumed 3")


def find_place_in_text(text: str) -> ResolvedPlace | None:
    """Scans free text for a known place, longest names first so "navi mumbai"
    beats "mumbai". Only used when the parser didn't already pick out a city."""
    lower = f" {_norm(text)} "
    for name in sorted(INSTITUTIONS, key=len, reverse=True):
        if f" {name} " in lower:
            return resolve_place(INSTITUTIONS[name], context=text)
    hra, _ = _hra()
    candidates = sorted({*hra, *_cities()}, key=len, reverse=True)
    curated = {*hra, *_EXTRA_PLACES}
    for name in candidates:
        if name in _TEXT_SCAN_STOPWORDS or (len(name) < 4 and name not in curated):
            continue
        if f" {name} " in lower:
            return resolve_place(name, context=text)
    return None
