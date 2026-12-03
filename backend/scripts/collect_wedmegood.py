"""Collects public vendor listings (name, city, listed price, rating, review count, page
link) from WedMeGood city listing pages into data/collected/wedmegood.jsonl.

Scope and manners, decided with the project owner on 2026-11-29:
- WedMeGood's robots.txt allows crawling (Allow: /) with content signals
  search=yes, ai-train=no, use=reference. GBA uses these facts as cited reference
  data and never to train a model.
- One listing page (about 20 vendors) per city and category, one request every
  REQUEST_GAP seconds, an honest User-Agent, and a stop on repeated rate limiting.
- Only public business facts are kept: no photos, descriptions, reviews or contacts.
- Resumable: city/category pairs already in the output file are skipped.

Run from backend/:  python scripts/collect_wedmegood.py [max_cities]
Then: python scripts/build_listed_vendors.py  (merges these with the hand-collected rows)
"""

import json
import re
import sys
import time
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.data.places import _hra, resolve_place  # noqa: E402

OUT = ROOT / "data" / "collected" / "wedmegood.jsonl"
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) GBA-capstone-research/0.1 (academic prototype, reference use)"
REQUEST_GAP = 10
CATEGORIES = {
    "venue": "wedding-venues",
    "catering": "wedding-catering",
    "photography": "wedding-photographers",
    "decor": "wedding-decorators",
    "entertainment": "djs",
}
# WedMeGood slugs that differ from GBA's canonical city names.
SLUG_OVERRIDES = {"Delhi": "delhi-ncr", "Bengaluru": "bangalore", "Gurugram": "gurgaon", "Prayagraj": "allahabad",
                  "Mysuru": "mysore", "Mangaluru": "mangalore", "Thiruvananthapuram": "trivandrum-thiruvananthapuram-",
                  "Kozhikode": "kozhikode-calicut-", "Tiruppur": "tirupur", "Vasai-Virar": "vasai",
                  "Vadodara": "vadodara", "Chhatrapati Sambhajinagar": "aurangabad", "Puducherry": "pondicherry",
                  "Visakhapatnam": "visakhapatnam-vizag-", "Belagavi": "belgaum", "Hubballi-Dharwad": "hubli", "Kalaburagi": "kalaburagi",
                  "Durg-Bhilai Nagar": "bhilai", "Tiruchirappalli": "tiruchirappalli", "Kochi": "kochi", "Bokaro Steel City": "bokaro"}
EXTRA_CITIES = ["Patiala", "Mohali", "Zirakpur", "Panchkula", "Bathinda", "Udaipur", "Goa", "Shimla", "Rishikesh",
                "Jim Corbett", "Mussoorie", "Varanasi", "Ayodhya", "Pushkar"]


def city_list(limit: int) -> list[str]:
    hra, _ = _hra()
    canonical = []
    for city, _state, cls in hra.values():
        if city not in canonical:
            canonical.append((0 if cls == "X" else 1, city))
    ordered = [c for _, c in sorted(set(canonical))]
    seen, out = set(), []
    for c in ["Patiala", "Chandigarh", *ordered, *EXTRA_CITIES]:
        if c not in seen:
            seen.add(c)
            out.append(c)
    return out[:limit]


def slug_for(city: str) -> str:
    return SLUG_OVERRIDES.get(city) or re.sub(r"[^a-z0-9]+", "-", city.lower()).strip("-")


class RateLimited(Exception):
    pass


def fetch(url: str) -> str | None:
    """httpx verifies TLS against certifi's current CA bundle (this machine's Python
    store has an expired root that fails verification)."""
    import httpx

    for attempt in range(2):
        resp = httpx.get(url, headers={"User-Agent": USER_AGENT, "Accept-Language": "en-IN,en"}, timeout=40,
                         follow_redirects=True)
        if resp.status_code == 404:
            return None
        if resp.status_code == 429:
            if attempt == 0:
                print("  rate limited; waiting 60s", flush=True)
                time.sleep(60)
                continue
            raise RateLimited(url)
        resp.raise_for_status()
        return resp.text
    return None


def vendors_in(html: str) -> list[dict]:
    start = html.find("window.__INITIAL_STATE__")
    if start < 0:
        return []
    start = html.index("{", start)
    text = re.sub(r"(?<=[:\[,])\s*undefined(?=\s*[,\]\}])", "null", html[start:])
    state, _ = json.JSONDecoder().raw_decode(text)
    return (state.get("vendorList") or {}).get("vendorsArray") or []


def price(value) -> float | None:
    digits = re.sub(r"[^\d.]", "", str(value or ""))
    try:
        number = float(digits)
    except ValueError:
        return None
    return number if number > 0 else None


def main(max_cities: int) -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    done = set()
    if OUT.exists():
        for line in OUT.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            done.add((row["gba_city"], row["category"]))
    limited = 0
    with OUT.open("a", encoding="utf-8") as fh:
        for city in city_list(max_cities):
            place = resolve_place(city)
            for category, path in CATEGORIES.items():
                if (place.city, category) in done:
                    continue
                url = f"https://www.wedmegood.com/vendors/{slug_for(place.city)}/{path}/"
                try:
                    html = fetch(url)
                except RateLimited:
                    limited += 1
                    print(f"  {city} {category}: rate limited", flush=True)
                    if limited >= 2:
                        print("Stopping: rate limited twice. Resume later; finished pages are kept.", flush=True)
                        return
                    time.sleep(REQUEST_GAP)
                    continue
                except Exception as exc:
                    print(f"  {city} {category}: {str(exc)[:120]}", flush=True)
                    time.sleep(REQUEST_GAP)
                    continue
                rows = vendors_in(html) if html else []
                kept = 0
                for v in rows:
                    amount = price(v.get("vendor_price"))
                    if not v.get("name") or amount is None or v.get("non_numeric_price"):
                        continue
                    record = {
                        "gba_city": place.city, "state": place.state, "category": category,
                        "name": v["name"].strip(), "listing_city": v.get("city"),
                        "price": amount, "price_unit": (v.get("vendor_price_subtext") or "").strip(),
                        "rating": price(v.get("vendor_rating")), "reviews": int(price(v.get("reviews_count")) or 0),
                        "url": "https://www.wedmegood.com" + (v.get("new_slug") or ""),
                        "listing_page": url, "collected_on": date.today().isoformat(),
                    }
                    fh.write(json.dumps(record, ensure_ascii=False) + "\n")
                    kept += 1
                if kept == 0:
                    fh.write(json.dumps({"gba_city": place.city, "category": category, "empty": True,
                                         "listing_page": url, "collected_on": date.today().isoformat()}) + "\n")
                fh.flush()
                print(f"{city:22} {category:13} {kept:3} priced vendors", flush=True)
                time.sleep(REQUEST_GAP)


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 100)
