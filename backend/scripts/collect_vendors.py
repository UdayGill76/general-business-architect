"""Collects public vendor listings from several wedding-vendor sites at once, one worker
per site, into data/collected/<site>.jsonl (same row shape as collect_wedmegood.py).

Scope and manners, decided with the project owner on 2026-12-02:
- Sites: WedMeGood, WeddingWire.in and VenueLook. All three allow general crawling in
  robots.txt; WedMeGood asks for search/reference use and no AI training. GEP uses the
  facts as cited reference data and never to train a model.
- One worker per site, so each site sees one request every GAP[site] seconds no matter
  how many sites run. Workers start at different points in the city list, so at any
  moment they are on different cities.
- One listing page per city and category; only public business facts are kept (name,
  listed price and its unit, rating, review count, capacity, page link). No photos,
  descriptions, reviews or contacts.
- A site that rate-limits twice stops; the others carry on. Everything is resumable:
  city/category pairs already in a site's file are skipped.

Run from backend/:  python scripts/collect_vendors.py [max_cities] [sites, comma separated]
Status at any time: python scripts/collect_vendors.py --status
Then: python scripts/build_listed_vendors.py
"""

import gzip
import html as htmllib
import json
import re
import sys
import threading
import time
from collections import Counter
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.data.places import resolve_place  # noqa: E402
from collect_wedmegood import CATEGORIES as WMG_PATHS  # noqa: E402
from collect_wedmegood import city_list as wmg_cities  # noqa: E402
from collect_wedmegood import price, slug_for as wmg_slug, vendors_in as wmg_vendors  # noqa: E402

OUT_DIR = ROOT / "data" / "collected"
LOG = ROOT / "data" / "collected_vendors.log"
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) GEP-capstone-research/0.1 (academic prototype, reference use)"
GAP = {"wedmegood": 10, "weddingwire": 8, "venuelook": 8}
_log_lock = threading.Lock()

# Older or alternative names the sites use in their URLs.
ALIASES = {"Bengaluru": ["bangalore"], "Gurugram": ["gurgaon"], "Prayagraj": ["allahabad"], "Mysuru": ["mysore"],
           "Mangaluru": ["mangalore"], "Thiruvananthapuram": ["trivandrum"], "Kozhikode": ["calicut"],
           "Puducherry": ["pondicherry"], "Belagavi": ["belgaum"], "Hubballi-Dharwad": ["hubli"],
           "Chhatrapati Sambhajinagar": ["aurangabad"], "Vadodara": ["baroda"], "Visakhapatnam": ["vizag"],
           "Delhi": ["delhi-ncr", "new-delhi"], "Durg-Bhilai Nagar": ["bhilai"], "Tiruppur": ["tirupur"]}

WW_PATHS = {"venue": "wedding-venues", "catering": "caterers", "photography": "wedding-photographers",
            "decor": "wedding-decorators", "entertainment": "wedding-dj"}
VL_PATHS = {"venue": "banquet-halls"}


def log(site: str, text: str) -> None:
    with _log_lock, LOG.open("a", encoding="utf-8") as fh:
        fh.write(f"{time.strftime('%H:%M:%S')} {site:11} {text}\n")


def plain_slug(city: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", city.lower()).strip("-")


def all_cities(limit: int) -> list[str]:
    """The cities already collected first, then the hand-picked district towns and
    destinations in more_cities.py, then any other city with OpenStreetMap vendors.
    Each name is resolved, so aliases of a city already in the list are dropped."""
    from more_cities import MORE_CITIES

    names = list(dict.fromkeys([*wmg_cities(1000), *MORE_CITIES]))
    path = ROOT / "app" / "data" / "vendors" / "osm_vendors.json.gz"
    if path.exists():
        rows = json.loads(gzip.decompress(path.read_bytes()))
        rows = rows.get("vendors", rows) if isinstance(rows, dict) else rows
        names += [c for c, _ in Counter(r.get("city") for r in rows if r.get("city")).most_common()]
    cities, seen = [], set()
    for name in names:
        place = resolve_place(name)
        if place is None or not place.known or place.city in seen:
            continue
        seen.add(place.city)
        cities.append(place.city)
    return cities[:limit]


class RateLimited(Exception):
    pass


def fetch(client, url: str) -> str | None:
    for attempt in range(2):
        resp = client.get(url)
        if resp.status_code in (404, 410):
            return None
        if resp.status_code == 429:
            if attempt == 0:
                time.sleep(60)
                continue
            raise RateLimited(url)
        resp.raise_for_status()
        return resp.text
    return None


def record(site, place, category, name, amount, unit, url, page, rating=None, reviews=0, capacity=None, non_veg=None):
    return {"site": site, "gba_city": place.city, "state": place.state, "category": category,
            "name": htmllib.unescape(name).strip(), "price": amount, "price_unit": unit, "non_veg_price": non_veg,
            "rating": rating, "reviews": reviews, "capacity": capacity, "url": url,
            "listing_page": page, "collected_on": date.today().isoformat()}


# ---------- per-site parsers: (client, place, category) -> (page url, rows) or None ----------

def wedmegood(client, place, category):
    path = WMG_PATHS.get(category)
    url = f"https://www.wedmegood.com/vendors/{wmg_slug(place.city)}/{path}/"
    html = fetch(client, url)
    rows = []
    for v in wmg_vendors(html) if html else []:
        amount = price(v.get("vendor_price"))
        if not v.get("name") or amount is None or v.get("non_numeric_price"):
            continue
        rows.append(record("wedmegood", place, category, v["name"], amount, (v.get("vendor_price_subtext") or "").strip(),
                           "https://www.wedmegood.com" + (v.get("new_slug") or ""), url,
                           rating=price(v.get("vendor_rating")), reviews=int(price(v.get("reviews_count")) or 0)))
    return url, rows


def weddingwire(client, place, category):
    path = WW_PATHS[category]
    for slug in [*ALIASES.get(place.city, []), plain_slug(place.city)]:
        url = f"https://www.weddingwire.in/{path}/{slug}"
        html = fetch(client, url)
        if html:
            break
        time.sleep(2)
    else:
        return url, []
    starts = [m.start() for m in re.finditer(r'<li[^>]*class="[^"]*vendorTile[ "]', html)] + [len(html)]
    rows = []
    for a, b in zip(starts, starts[1:]):
        seg = html[a:b]
        name = re.search(r'class="[^"]*vendorTile__title[^"]*"[^>]*>(.*?)</', seg, re.S)
        cost = re.search(r'vendorTileFooter__price[^"]*"[^>]*>(.*?)</div>', seg, re.S)
        link = re.search(r'href="(https://www\.weddingwire\.in/[a-z-]+/[^"#?]+--e\d+)"', seg)
        if not (name and cost and link):
            continue
        amount = price(re.sub(r"<[^>]+>", "", cost.group(1)))
        if amount is None:
            continue
        guests = re.search(r"(\d[\d,]*)\s*to\s*(\d[\d,]*)\s*Guests", re.sub(r"<[^>]+>", " ", seg))
        rating = re.search(r'vendorTile__rating[^>]*>\s*(?:<[^>]+>\s*)*([0-5](?:\.\d)?)', seg)
        if category == "venue":
            unit = "per plate" if amount <= 10_000 else "rental"
        elif category == "catering":
            unit = "per plate"
        else:
            unit = "starting price"
        rows.append(record("weddingwire", place, category, re.sub(r"<[^>]+>", "", name.group(1)), amount, unit,
                           link.group(1), url, rating=float(rating.group(1)) if rating else None,
                           capacity=int(guests.group(2).replace(",", "")) if guests else None))
    return url, rows


def venuelook(client, place, category):
    path = VL_PATHS.get(category)
    for slug in [*ALIASES.get(place.city, []), plain_slug(place.city)]:
        url = f"https://www.venuelook.com/{slug}/{path}"
        html = fetch(client, url)
        if html:
            break
        time.sleep(2)
    else:
        return url, []
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    if not m:
        return url, []
    try:
        data = json.loads(m.group(1))["props"]["pageProps"]["resp"]["data"][0]["data"]["hits"]
    except (KeyError, IndexError, TypeError):
        return url, []
    rows = []
    for hit in data:
        s = hit.get("_source", hit)
        name = s.get("item_fullname") or s.get("item_vname")
        veg, non_veg, rent = s.get("item_veg_price") or 0, s.get("item_nonveg_price") or 0, s.get("item_fulrental") or 0
        if not name or not (veg or rent):
            continue
        link = s.get("item_url") or ""
        link = link if link.startswith("http") else "https://www.venuelook.com/" + link.lstrip("/")
        amount, unit = (float(veg), "per plate (veg)") if veg else (float(rent), "rental (full day)")
        rows.append(record("venuelook", place, "venue", name, amount, unit, link, url,
                           rating=float(s["item_rating"]) if s.get("item_rating") else None,
                           reviews=int(s.get("item_reviews") or 0) if str(s.get("item_reviews") or "0").isdigit() else 0,
                           capacity=int(s["item_capacity"]) if s.get("item_capacity") else None,
                           non_veg=float(non_veg) if veg and non_veg else None))
    return url, rows


SITES = {"wedmegood": (wedmegood, list(WMG_PATHS)), "weddingwire": (weddingwire, list(WW_PATHS)),
         "venuelook": (venuelook, list(VL_PATHS))}


def run_site(site: str, cities: list[str], offset: int) -> None:
    import httpx

    collect, categories = SITES[site]
    out = OUT_DIR / f"{site}.jsonl"
    done = set()
    if out.exists():
        for line in out.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            done.add((row["gba_city"], row["category"]))
    order = cities[offset:] + cities[:offset]
    limited = 0
    log(site, f"start: {len(order)} cities, {len(done)} city/category pages already done")
    with httpx.Client(headers={"User-Agent": USER_AGENT, "Accept-Language": "en-IN,en"}, timeout=40,
                      follow_redirects=True) as client, out.open("a", encoding="utf-8") as fh:
        for city in order:
            place = resolve_place(city)
            if place is None or not place.known:
                continue
            for category in categories:
                if (place.city, category) in done:
                    continue
                try:
                    url, rows = collect(client, place, category)
                except RateLimited:
                    limited += 1
                    log(site, f"{place.city} {category}: rate limited")
                    if limited >= 2:
                        log(site, "STOPPED: rate limited twice. Rerun later to resume.")
                        return
                    time.sleep(GAP[site] * 6)
                    continue
                except Exception as exc:
                    log(site, f"{place.city} {category}: error {str(exc)[:120]}")
                    time.sleep(GAP[site])
                    continue
                for row in rows:
                    fh.write(json.dumps(row, ensure_ascii=False) + "\n")
                if not rows:
                    fh.write(json.dumps({"site": site, "gba_city": place.city, "category": category, "empty": True,
                                         "listing_page": url, "collected_on": date.today().isoformat()}) + "\n")
                fh.flush()
                done.add((place.city, category))
                log(site, f"{place.city:22} {category:13} {len(rows):3} priced")
                time.sleep(GAP[site])
    log(site, "FINISHED")


def status() -> None:
    for site in SITES:
        out = OUT_DIR / f"{site}.jsonl"
        if not out.exists():
            print(f"{site:12} not started")
            continue
        rows = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
        priced = [r for r in rows if not r.get("empty")]
        pages = {(r["gba_city"], r["category"]) for r in rows}
        print(f"{site:12} {len(priced):6} priced vendors  {len({r['gba_city'] for r in priced}):4} cities  {len(pages):5} pages")
    if LOG.exists():
        print("\nlast lines:")
        print("\n".join(LOG.read_text(encoding="utf-8").splitlines()[-6:]))


def main(limit: int, sites: list[str]) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    cities = all_cities(limit)
    log("all", f"collecting {len(cities)} cities from {', '.join(sites)}")
    threads = []
    # WedMeGood already has the first 100 cities, so it starts on the new ones; WeddingWire
    # starts at the top and VenueLook (venues only, so it moves fastest) halfway down.
    # At their request gaps they never reach the same city at the same time.
    start_at = {"wedmegood": 100, "weddingwire": 0, "venuelook": len(cities) // 2}
    for i, site in enumerate(sites):
        offset = min(start_at.get(site, (len(cities) * i) // len(sites)), len(cities) - 1)
        t = threading.Thread(target=run_site, args=(site, cities, offset), name=site)
        t.start()
        threads.append(t)
    for t in threads:
        t.join()
    log("all", "all sites finished")


if __name__ == "__main__":
    if "--status" in sys.argv:
        status()
    else:
        args = [a for a in sys.argv[1:] if not a.startswith("--")]
        main(int(args[0]) if args else 300, args[1].split(",") if len(args) > 1 else list(SITES))
