"""Turns stated preferences into a hard filter on the options offered, per category.

A preference only filters the categories it describes: "garden" narrows venues, "DJ"
narrows entertainment, and neither touches the other. Matching is plain keyword
matching against what GEP knows about a vendor (name, tags, venue type, price note),
so it is deterministic and explainable: if nothing matches, every option is kept and
the plan says so rather than silently showing non-matching vendors as matches.
"""

from app.models.schemas import Vendor, VendorCategory as C

# preference word -> (categories it applies to, words that count as a match)
VOCABULARY: dict[str, tuple[set[C], set[str]]] = {
    "garden": ({C.VENUE}, {"garden", "lawn", "bagh", "bageecha", "open_ground", "farm"}),
    "lawn": ({C.VENUE}, {"lawn", "garden", "open_ground"}),
    "outdoor": ({C.VENUE}, {"lawn", "garden", "open_ground", "farm", "ground", "bagh", "terrace", "rooftop"}),
    "rooftop": ({C.VENUE}, {"rooftop", "terrace"}),
    "farmhouse": ({C.VENUE}, {"farm", "farmhouse"}),
    "hotel": ({C.VENUE}, {"hotel", "hyatt", "residency", "palace", "grand"}),
    "banquet": ({C.VENUE}, {"banquet", "hall", "banquet_hall", "mahal", "mandap", "mantapa", "convention"}),
    "indoor": ({C.VENUE}, {"banquet", "hall", "hotel", "banquet_hall", "auditorium", "convention", "mahal"}),
    "heritage": ({C.VENUE}, {"haveli", "heritage", "palace", "fort", "bagh"}),
    "luxury": ({C.VENUE, C.DECOR, C.CATERING}, {"luxury", "palace", "grand", "hyatt", "premium", "hotel"}),
    "vegetarian": ({C.CATERING}, {"veg", "vegetarian", "jain"}),
    "jain": ({C.CATERING}, {"jain"}),
    "non veg": ({C.CATERING, C.VENUE}, {"non-veg", "non veg", "veg and non-veg"}),
    "non-vegetarian": ({C.CATERING, C.VENUE}, {"non-veg", "non veg", "veg and non-veg"}),
    "dj": ({C.ENTERTAINMENT}, {"dj", "deejay", "sound"}),
    "band": ({C.ENTERTAINMENT}, {"band", "live"}),
    "live music": ({C.ENTERTAINMENT}, {"band", "live", "music"}),
    "candid": ({C.PHOTOGRAPHY}, {"candid"}),
    "cinematic": ({C.PHOTOGRAPHY}, {"cinematic", "film", "video", "photo + video"}),
    "drone": ({C.PHOTOGRAPHY}, {"drone"}),
    "themed": ({C.DECOR}, {"theme", "themed"}),
    "floral": ({C.DECOR}, {"flower", "floral", "florist"}),
    "traditional": ({C.DECOR}, {"traditional", "tent", "mandap"}),
}


def _vendor_text(vendor: Vendor) -> str:
    parts = [vendor.name, " ".join(vendor.tags), vendor.venue_type.value if vendor.venue_type else "", vendor.price_note or ""]
    return " ".join(parts).lower()


def relevant_preferences(preferences: list[str], category: C) -> list[str]:
    """Vocabulary words found in the stated preferences (which may be phrases such as
    "garden venue" from the LLM) that apply to this category."""
    out = []
    for pref in preferences:
        text = f" {pref.lower().strip()} "
        for key, (categories, _) in VOCABULARY.items():
            if category in categories and f" {key} " in text and key not in out:
                out.append(key)
    return out


def filter_by_preferences(candidates: list[Vendor], preferences: list[str], category: C) -> tuple[list[Vendor], list[str], bool]:
    """(options to show, preferences applied, whether anything matched). Every relevant
    preference must match. Ranges (no named vendor) can't be judged, so they never count
    as a match and are dropped when real matches exist."""
    applied = relevant_preferences(preferences, category)
    if not applied:
        return candidates, [], True
    matching = [
        v for v in candidates
        if all(any(word in _vendor_text(v) for word in VOCABULARY[p][1]) for p in applied)
    ]
    if matching:
        return matching, applied, True
    return candidates, applied, False
