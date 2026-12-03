"""Vendor sourcing abstraction. Logistics Agent calls get_candidates() and never
touches the data source directly. Selected via settings.vendor_source:

- "listed" (default for the app): real vendors with their own published prices
  (pricing/listed_vendors.json, built by scripts/build_listed_vendors.py, each with
  its source page and the date it was read). Where a city has fewer than
  MIN_LISTED_OPTIONS listed vendors for a category, range options fill the gap: no
  vendor name, just a budget / mid / premium slice of a price range derived from the
  listed prices of cities in the same official tier (pricing/ranges.json). The plan
  uses a range's midpoint and shows the range; GBA never invents a single price.
- "mock": the original demo catalog (mock_data.py), kept for tests and offline demos.
"""

import gzip
import json
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

from app.config import settings
from app.data.closed_vendors import without_closed
from app.data.mock_data import VENDOR_CATALOG
from app.data.places import ResolvedPlace, resolve_place
from app.models.schemas import TaskSpec, Vendor, VendorCategory, VenueType
from app.planning.templates import venue_style_for

PRICING_DIR = Path(__file__).parent / "pricing"
OSM_FILE = Path(__file__).parent / "vendors" / "osm_vendors.json.gz"
MIN_LISTED_OPTIONS = 3
MAX_OPTIONS_POOL = 8
_NON_VEG_WORDS = ("non-veg", "non veg", "nonveg", "non-vegetarian", "non vegetarian")
_BANDS = [("budget", 0.0, 1 / 3), ("mid", 1 / 3, 2 / 3), ("premium", 2 / 3, 1.0)]
_RANGE_LABEL = {
    VendorCategory.VENUE: "banquet venue, food included",
    VendorCategory.CATERING: "caterer",
    VendorCategory.DECOR: "decorator",
    VendorCategory.PHOTOGRAPHY: "photographer",
    VendorCategory.ENTERTAINMENT: "DJ",
    VendorCategory.AV_SOUND: "sound and AV setup",
    VendorCategory.CAKE: "cake",
    VendorCategory.PANDIT: "pandit with samagri",
    VendorCategory.SECURITY: "security team",
    VendorCategory.PRINTING: "delegate kits and printing",
}


@lru_cache(maxsize=1)
def listed_catalog() -> list[Vendor]:
    data = json.loads((PRICING_DIR / "listed_vendors.json").read_text(encoding="utf-8"))
    return [Vendor.model_validate(row) for row in data["vendors"]]


@lru_cache(maxsize=1)
def osm_index() -> dict[tuple[str, str], list[dict]]:
    """Real named vendors from OpenStreetMap (scripts/extract_osm_vendors.py), keyed by
    (city, category). Empty when the extract has not been built."""
    index: dict[tuple[str, str], list[dict]] = defaultdict(list)
    if OSM_FILE.exists():
        with gzip.open(OSM_FILE, "rt", encoding="utf-8") as fh:
            for row in json.load(fh)["vendors"]:
                index[(row["city"], row["category"])].append(row)
    return index


def _osm_vendor(row: dict, tier: int) -> Vendor | None:
    category = VendorCategory(row["category"])
    hire = row.get("style") == "hire"
    rng = price_ranges().get("*:venue_hire") if hire else range_for(tier, category)
    if rng is None:
        return None
    tags = ["real vendor, price not listed"]
    if row.get("phone"):
        tags.append("phone on map")
    return Vendor(
        id=f"osm:{row['osm']}",
        name=row["name"],
        category=category,
        city=row["city"],
        state=row.get("state"),
        rating=0.0,
        tags=tags,
        unit_cost=round((rng["low"] + rng["high"]) / 2, 2),
        unit_cost_low=float(rng["low"]),
        unit_cost_high=float(rng["high"]),
        pricing_unit=rng["pricing_unit"],
        venue_type=(VenueType.OPEN_GROUND if hire else VenueType.BANQUET_HALL) if category == VendorCategory.VENUE else None,
        includes_catering=category == VendorCategory.VENUE and not hire,
        price_basis="range",
        price_note=f"no published price; {rng['basis']}",
        price_source="OpenStreetMap (name and location only)",
        price_source_url=f"https://www.openstreetmap.org/{row['osm']}",
    )


@lru_cache(maxsize=1)
def price_ranges() -> dict:
    ranges = json.loads((PRICING_DIR / "ranges.json").read_text(encoding="utf-8"))["ranges"]
    national = json.loads((PRICING_DIR / "national_ranges.json").read_text(encoding="utf-8"))["ranges"]
    return {**national, **ranges}


def range_for(tier: int, category: VendorCategory) -> dict | None:
    ranges = price_ranges()
    return ranges.get(f"{tier}:{category.value}") or ranges.get(f"*:{category.value}")


def _preference_score(vendor: Vendor, preferences: list[str]) -> int:
    if not preferences:
        return 0
    tags_blob = " ".join(vendor.tags).lower()
    score = 0
    for pref in preferences:
        pref_l = pref.lower()
        if pref_l in tags_blob or any(pref_l in tag or tag in pref_l for tag in vendor.tags):
            score += 1
    return score


def _wants_non_veg(task_spec: TaskSpec) -> bool:
    blob = " ".join([task_spec.raw_request, *task_spec.preferences]).lower()
    return any(word in blob for word in _NON_VEG_WORDS)


def _range_vendor(category: VendorCategory, place: ResolvedPlace, band: str, hire: bool = False) -> Vendor | None:
    rng = price_ranges().get("*:venue_hire") if hire else range_for(place.tier, category)
    if rng is None:
        return None
    start, end = next((s, e) for name, s, e in _BANDS if name == band)
    span = rng["high"] - rng["low"]
    if rng["pricing_unit"] == "per_guest":
        step = 5 if rng["high"] <= 500 else 50
    else:
        step = 500 if rng["high"] <= 50_000 else 5000
    low = round((rng["low"] + span * start) / step) * step
    high = round((rng["low"] + span * end) / step) * step
    return Vendor(
        id=f"range:{place.tier}:{category.value}{'+hire' if hire else ''}:{band}:{place.city}",
        name=f"{band.capitalize()} {'hall or ground hire' if hire else _RANGE_LABEL[category]} in {place.city} (no listed price found)",
        category=category,
        city=place.city,
        state=place.state,
        rating=0.0,
        tags=[f"{band} range"],
        unit_cost=round((low + high) / 2, 2),
        unit_cost_low=float(low),
        unit_cost_high=float(high),
        pricing_unit=rng["pricing_unit"],
        venue_type=(VenueType.OPEN_GROUND if hire else VenueType.BANQUET_HALL) if category == VendorCategory.VENUE else None,
        includes_catering=category == VendorCategory.VENUE and not hire,
        price_basis="range",
        price_note=rng["basis"],
        price_source="GBA range from listed prices",
    )


def _listed_candidates(category: VendorCategory, task_spec: TaskSpec) -> list[Vendor]:
    place = resolve_place(task_spec.city, context=task_spec.raw_request) if task_spec.city else None
    if place is None:
        place = ResolvedPlace(city="your city", state=None, tier=2, hra_class="Y", known=False, source="no city given")

    hire = category == VendorCategory.VENUE and venue_style_for(task_spec.event_kind) == "hire"
    pool = [v for v in listed_catalog() if v.category == category and v.city == place.city]
    if category == VendorCategory.VENUE:
        pool = [
            v for v in pool
            if (v.capacity is None or v.capacity >= task_spec.guest_count) and v.includes_catering != hire
        ]
    if _wants_non_veg(task_spec):
        pool = [
            v.model_copy(update={"unit_cost": v.non_veg_unit_cost, "price_note": f"non-veg per plate; {v.price_note}"})
            if v.non_veg_unit_cost
            else v
            for v in pool
        ]
    listed_count = len(pool)
    if len(pool) < MAX_OPTIONS_POOL:
        rows = [
            r for r in osm_index().get((place.city, category.value), [])
            if category != VendorCategory.VENUE or (r.get("style") == "hire") == hire
        ]
        pool += [v for v in (_osm_vendor(r, place.tier) for r in rows[: MAX_OPTIONS_POOL - len(pool)]) if v]
    pool = without_closed(pool)
    listed_count = min(listed_count, len(pool))
    if listed_count < MIN_LISTED_OPTIONS:
        pool += [r for r in (_range_vendor(category, place, band, hire) for band, _, _ in _BANDS) if r is not None]
    return pool


def get_candidates(category: VendorCategory, task_spec: TaskSpec) -> list[Vendor]:
    """Returns candidates for a category, cheapest-first, so callers can filter down
    to what's affordable deterministically."""
    if settings.vendor_source == "listed":
        pool = _listed_candidates(category, task_spec)
        pool.sort(key=lambda v: v.cost_for(task_spec.guest_count))
        return pool
    if settings.vendor_source != "mock":
        raise NotImplementedError(f"vendor_source={settings.vendor_source!r} is not supported; use 'listed' or 'mock'.")

    pool = [v for v in VENDOR_CATALOG if v.category == category]
    if not pool:
        # The demo catalog only covers the five wedding categories; others get ranges.
        place = resolve_place(task_spec.city) if task_spec.city else None
        place = place or ResolvedPlace(city="your city", state=None, tier=2, hra_class="Y", known=False, source="")
        pool = [r for r in (_range_vendor(category, place, band) for band, _, _ in _BANDS) if r is not None]
        pool.sort(key=lambda v: v.cost_for(task_spec.guest_count))
        return pool

    if task_spec.city:
        city_matches = [v for v in pool if v.city.lower() == task_spec.city.lower()]
        generic = [v for v in pool if v.city == "Any"]
        if city_matches:
            pool = city_matches + generic

    if category == VendorCategory.VENUE:
        capacity_ok = [v for v in pool if v.capacity is None or v.capacity >= task_spec.guest_count]
        if capacity_ok:
            pool = capacity_ok

    pool.sort(key=lambda v: v.cost_for(task_spec.guest_count))
    return pool


def rank_by_preference(candidates: list[Vendor], preferences: list[str]) -> list[Vendor]:
    """Best-match-first ordering by (preference match, rating) — used to pick the
    "best match" option out of an already affordability-filtered candidate list in
    logistics.py's interactive category selection. With retrieval on, vendors are
    ordered by how closely their indexed description matches the stated preferences;
    vendors the index doesn't hold keep the tag-match order after them."""
    from app.rag.index import search

    by_tags = sorted(candidates, key=lambda v: (_preference_score(v, preferences), v.rating), reverse=True)
    if not preferences or not candidates:
        return by_tags
    hits = search(" ".join(preferences), kind="vendor", ids=[v.id for v in candidates], limit=len(candidates))
    if not hits:
        return by_tags
    position = {hit["id"]: i for i, hit in enumerate(hits)}
    return sorted(by_tags, key=lambda v: position.get(v.id, len(position)))


def get_vendor_by_id(vendor_id: str) -> Vendor | None:
    """Looks up a vendor already locked into a proposal by id — ProposalLineItem
    only carries vendor_id/name/cost, not the full record."""
    if vendor_id.startswith("range:"):
        _, tier, category, band, city = vendor_id.split(":", 4)
        place = ResolvedPlace(city=city, state=None, tier=int(tier), hra_class="", known=True, source="")
        hire = category.endswith("+hire")
        return _range_vendor(VendorCategory(category.removesuffix("+hire")), place, band, hire)
    if vendor_id.startswith("osm:"):
        osm_id = vendor_id.removeprefix("osm:")
        for rows in osm_index().values():
            for row in rows:
                if row["osm"] == osm_id:
                    return _osm_vendor(row, resolve_place(row["city"]).tier)
        return None
    for catalog in (listed_catalog(), VENDOR_CATALOG):
        found = next((v for v in catalog if v.id == vendor_id), None)
        if found:
            return found
    return None


def active_catalog() -> list[Vendor]:
    return without_closed(listed_catalog()) if settings.vendor_source == "listed" else VENDOR_CATALOG
