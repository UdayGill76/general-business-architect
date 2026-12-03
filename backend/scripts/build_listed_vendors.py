"""Builds app/data/pricing/listed_vendors.json and ranges.json from listed_rows.py.

ranges.json is derived only from the listed prices themselves: for each city tier and
category, the 10th to 90th percentile of the listed prices in cities of that tier.
Where a tier has fewer than MIN_SAMPLES listings for a category, its neighbouring
tier's listings are pooled in and the range says so. No number in ranges.json is
typed in by hand.

Run from backend/:  python scripts/build_listed_vendors.py
"""

import json
import re
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.data.places import resolve_place  # noqa: E402
from listed_rows import HIRE_ROWS, ROWS  # noqa: E402

CHECKED_ON = "2026-11-29"
MIN_SAMPLES = 5
CATEGORIES = ["venue", "catering", "decor", "photography", "entertainment"]
PRICING_UNIT = {"venue": "per_guest", "catering": "per_guest", "decor": "flat", "photography": "flat", "entertainment": "flat"}
NEIGHBOURS = {1: [2], 2: [1, 3], 3: [2]}


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:48]


def venue_type(name: str) -> str:
    lower = name.lower()
    if "hotel" in lower or "hyatt" in lower or "hometel" in lower:
        return "hotel"
    if any(w in lower for w in ("lawn", "garden", "bagh", "bageecha", "gardens")):
        return "open_ground"
    if "farm" in lower:
        return "farmhouse"
    if any(w in lower for w in ("bhawan", "guest house", "community")):
        return "community_centre"
    return "banquet_hall"


def source_name(url: str) -> str:
    if "weddingbazaar" in url:
        return "WeddingBazaar"
    if "weddingwire" in url:
        return "WeddingWire"
    if "venuelook" in url:
        return "VenueLook"
    return "WedMeGood"


def percentile(values: list[float], pct: float) -> float:
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    k = (len(ordered) - 1) * pct
    lo, hi = int(k), min(int(k) + 1, len(ordered) - 1)
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (k - lo)


def round_price(value: float, unit: str) -> float:
    step = 50 if unit == "per_guest" else 5000
    return max(step, round(value / step) * step)


COLLECTED_DIR = ROOT / "data" / "collected"
# Plausible listed-price bounds per unit; anything outside is a listing error.
PLAUSIBLE = {"per_guest": (100, 10_000), "flat": (1_000, 5_000_000)}
# Words that differ between sites' spellings of the same business and carry no identity.
_FILLER = r"\b(the|hotel|hotels|banquet|banquets|hall|halls|lawn|lawns|resort|resorts|and|by|at|in|of|caterers?|"\
          r"catering|photography|photographers?|studios?|films?|decorators?|decor|events?|dj|djs|services?|"\
          r"pvt|ltd|private|limited|llp|co|company|sons)\b"


def norm_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", name.lower())


def match_key(name: str, city: str) -> str:
    """The same business is often spelled a little differently on each site
    ("Amanda at Hotel Amanda", "Hotel Amanda"), so names are compared without filler
    words or the city name."""
    text = re.sub(_FILLER, " ", name.lower())
    text = re.sub(re.escape(city.lower()), " ", text)
    return re.sub(r"[^a-z0-9]+", "", text) or norm_name(name)


def collected_rows() -> list[dict]:
    rows = []
    for path in sorted(COLLECTED_DIR.glob("*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            if not row.get("empty"):
                row.setdefault("site", path.stem)
                rows.append(row)
    return rows


def pricing_unit_for(row: dict) -> str:
    unit_text = (row.get("price_unit") or "").lower()
    if row["category"] == "venue":
        return "per_guest" if "plate" in unit_text else "flat"
    return "per_guest" if row["category"] == "catering" else "flat"


def merge_collected(vendors: list, by_tier: dict, seen: set) -> tuple[int, int, int]:
    """Adds listings collected from the vendor sites (scripts/collect_vendors.py). When one
    business is listed on several sites at the same kind of price (per plate, or flat),
    the cheaper listing is kept, as the project owner asked; hand-checked rows from
    listed_rows.py always stay. A venue priced per plate is a banquet with food; a venue
    with any other unit is a hall for hire."""
    hand = {(v["city"], v["category"], match_key(v["name"], v["city"])) for v in vendors}
    best: dict[tuple, dict] = {}
    dropped = duplicates = 0
    for row in collected_rows():
        unit = pricing_unit_for(row)
        low, high = PLAUSIBLE[unit]
        if not (low <= row["price"] <= high):
            dropped += 1
            continue
        key = (row["gba_city"], row["category"], match_key(row["name"], row["gba_city"]), unit)
        if key[:3] in hand:
            duplicates += 1
            continue
        current = best.get(key)
        if current is None:
            best[key] = {**row, "also_on": []}
            continue
        duplicates += 1
        cheaper, other = (row, current) if row["price"] < current["price"] else (current, row)
        sites = sorted({*current["also_on"], current["site"], row["site"]} - {cheaper["site"]})
        best[key] = {**cheaper, "also_on": sites, "capacity": cheaper.get("capacity") or other.get("capacity")}

    added = 0
    for (city, category, _, unit), row in best.items():
        vendor_id = f"{row['site'][:3]}-{slug(city)}-{category[:3]}-{slug(row['name'])}"
        if vendor_id in seen:
            dropped += 1
            continue
        seen.add(vendor_id)
        hire = category == "venue" and unit == "flat"
        place = resolve_place(city)
        tags = ["hall or ground hire", "no food included"] if hire else []
        if row.get("reviews"):
            tags.append(f"{row['reviews']} reviews")
        if row["also_on"]:
            tags.append("also listed on " + ", ".join(source_name(s) for s in row["also_on"]))
        vendors.append(
            {
                "id": vendor_id,
                "name": row["name"],
                "category": category,
                "city": city,
                "state": row.get("state") or place.state,
                "rating": min(5.0, max(0.0, row.get("rating") or 0.0)),
                "tags": tags,
                "unit_cost": float(row["price"]),
                "non_veg_unit_cost": float(row["non_veg_price"]) if row.get("non_veg_price") else None,
                "pricing_unit": unit,
                "capacity": row.get("capacity"),
                "venue_type": (("open_ground" if hire else venue_type(row["name"])) if category == "venue" else None),
                "includes_catering": category == "venue" and not hire,
                "price_basis": "listed",
                "price_note": row.get("price_unit") or "listed price",
                "price_source": source_name(row["url"]),
                "price_source_url": row["url"],
                "price_checked_on": row["collected_on"],
            }
        )
        if not hire:
            by_tier.setdefault((place.tier, category), []).append(float(row["price"]))
        added += 1
    return added, dropped, duplicates


def main() -> None:
    vendors = []
    by_tier: dict[tuple[int, str], list[float]] = {}
    seen = set()
    for city, category, name, price, non_veg, note, url, capacity in ROWS:
        place = resolve_place(city)
        vendor_id = f"lv-{slug(place.city)}-{category[:3]}-{slug(name)}"
        if vendor_id in seen:
            raise SystemExit(f"duplicate row: {city} {category} {name}")
        seen.add(vendor_id)
        tags = []
        if non_veg:
            tags.append("veg and non-veg")
        vendors.append(
            {
                "id": vendor_id,
                "name": name,
                "category": category,
                "city": place.city,
                "state": place.state,
                "rating": 0.0,
                "tags": tags,
                "unit_cost": float(price),
                "non_veg_unit_cost": float(non_veg) if non_veg else None,
                "pricing_unit": PRICING_UNIT[category],
                "capacity": capacity,
                "venue_type": venue_type(name) if category == "venue" else None,
                "includes_catering": category == "venue",
                "price_basis": "listed",
                "price_note": note,
                "price_source": source_name(url),
                "price_source_url": url,
                "price_checked_on": CHECKED_ON,
            }
        )
        by_tier.setdefault((place.tier, category), []).append(float(price))

    for city, name, rent, note, url, capacity in HIRE_ROWS:
        place = resolve_place(city)
        vendors.append(
            {
                "id": f"lv-{slug(place.city)}-hire-{slug(name)}",
                "name": name,
                "category": "venue",
                "city": place.city,
                "state": place.state,
                "rating": 0.0,
                "tags": ["hall or ground hire", "no food included"],
                "unit_cost": float(rent),
                "pricing_unit": "flat",
                "capacity": capacity,
                "venue_type": "community_centre",
                "includes_catering": False,
                "price_basis": "listed",
                "price_note": note,
                "price_source": "published rent",
                "price_source_url": url,
                "price_checked_on": CHECKED_ON,
            }
        )

    added, dropped, duplicates = merge_collected(vendors, by_tier, seen)
    print(f"collected listings: {added} added, {duplicates} duplicates merged (cheaper kept), {dropped} dropped as implausible")

    ranges = {}
    for tier in (1, 2, 3):
        for category in CATEGORIES:
            values = list(by_tier.get((tier, category), []))
            pooled = []
            if len(values) < MIN_SAMPLES:
                for other in NEIGHBOURS[tier]:
                    extra = by_tier.get((other, category), [])
                    if extra:
                        values += extra
                        pooled.append(other)
            unit = PRICING_UNIT[category]
            low = round_price(percentile(values, 0.10), unit)
            high = round_price(percentile(values, 0.90), unit)
            basis = f"10th-90th percentile of {len(values)} listed prices in tier {tier} cities"
            if pooled:
                basis = (
                    f"10th-90th percentile of {len(values)} listed prices in tier {tier} cities, "
                    f"pooled with tier {', '.join(map(str, pooled))} because tier {tier} had fewer than {MIN_SAMPLES}"
                )
            ranges[f"{tier}:{category}"] = {
                "tier": tier,
                "category": category,
                "pricing_unit": unit,
                "low": low,
                "high": high,
                "median": round_price(statistics.median(values), unit),
                "samples": len(values),
                "basis": basis,
            }

    out = ROOT / "app" / "data" / "pricing"
    out.mkdir(parents=True, exist_ok=True)
    header = {
        "checked_on": CHECKED_ON,
        "method": (
            "Hand-collected from public vendor listing pages (WedMeGood, WeddingBazaar, WeddingWire), one row per named "
            "vendor with the price as listed on that page. Listed or starting prices, usually before taxes; not quotes."
        ),
    }
    (out / "listed_vendors.json").write_text(json.dumps({**header, "vendors": vendors}, indent=1, ensure_ascii=False), encoding="utf-8")
    (out / "ranges.json").write_text(
        json.dumps({**header, "derived_from": "listed_vendors.json", "ranges": ranges}, indent=1, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"{len(vendors)} listed vendors")
    for key, r in ranges.items():
        print(f"{key:18} {r['low']:>9,.0f} - {r['high']:>9,.0f}  n={r['samples']:<3} {'POOLED' if 'pooled' in r['basis'] else ''}")


if __name__ == "__main__":
    main()
