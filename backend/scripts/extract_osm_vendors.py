"""Extracts named event vendors in India from an OpenStreetMap extract into
app/data/vendors/osm_vendors.json.gz.

These are real places with real names and locations, but OpenStreetMap carries no
prices, so GEP shows each one with its city's price range and labels it that way.

Input: india-latest.osm.pbf from https://download.geofabrik.de/asia/india.html
(free, no account). Output data is (c) OpenStreetMap contributors, under the Open
Database License (ODbL 1.0): https://www.openstreetmap.org/copyright

Two streaming passes keep memory small: pass 1 keeps matching nodes, matching ways
(as their node ids) and city/town points; pass 2 reads coordinates for just those
way nodes.

Run from backend/:  python scripts/extract_osm_vendors.py data/osm/india-latest.osm.pbf
"""

import gzip
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path

import osmium

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.data.places import resolve_place  # noqa: E402

PER_CITY_CATEGORY = 15
MAX_CITY_DISTANCE_KM = 25


def category_for(tags) -> tuple[str, str] | None:
    """(GEP category, venue style) for a tag set, or None. Venue style is "banquet"
    for halls that usually quote per plate with food, "hire" for halls rented bare."""
    amenity, shop, craft = tags.get("amenity"), tags.get("shop"), tags.get("craft")
    if amenity in ("events_venue", "marriage_hall", "wedding_hall"):
        return "venue", "banquet"
    if amenity in ("conference_centre", "community_centre", "exhibition_centre"):
        return "venue", "hire"
    if craft == "caterer" or shop in ("caterer", "catering"):
        return "catering", ""
    if shop in ("bakery", "pastry", "cake"):
        return "cake", ""
    if craft == "photographer" or shop in ("photo", "photo_studio"):
        return "photography", ""
    if shop in ("florist", "party"):
        return "decor", ""
    if craft == "printer" or shop in ("copyshop", "printing", "printer"):
        return "printing", ""
    if craft == "dj" or shop == "dj":
        return "entertainment", ""
    return None


class FirstPass(osmium.SimpleHandler):
    def __init__(self):
        super().__init__()
        self.vendors = []
        self.ways = {}
        self.places = []

    def _record(self, kind, obj, match):
        tags = obj.tags
        return {
            "osm": f"{kind}/{obj.id}",
            "name": tags.get("name:en") or tags.get("name"),
            "category": match[0],
            "style": match[1],
            "addr_city": tags.get("addr:city") or tags.get("addr:district"),
            "addr_state": tags.get("addr:state"),
            "phone": tags.get("phone") or tags.get("contact:phone"),
            "website": tags.get("website") or tags.get("contact:website"),
        }

    def node(self, n):
        tags = n.tags
        if tags.get("place") in ("city", "town") and "name" in tags and n.location.valid():
            self.places.append((tags.get("name:en") or tags["name"], n.location.lat, n.location.lon))
            return
        if "name" not in tags:
            return
        match = category_for(tags)
        if match and n.location.valid():
            rec = self._record("node", n, match)
            rec["lat"], rec["lon"] = n.location.lat, n.location.lon
            self.vendors.append(rec)

    def way(self, w):
        if "name" not in w.tags:
            return
        match = category_for(w.tags)
        if match:
            rec = self._record("way", w, match)
            self.ways[w.id] = (rec, [n.ref for n in w.nodes])


class NodeCoords(osmium.SimpleHandler):
    def __init__(self, wanted):
        super().__init__()
        self.wanted = wanted
        self.coords = {}

    def node(self, n):
        if n.id in self.wanted and n.location.valid():
            self.coords[n.id] = (n.location.lat, n.location.lon)


def km(a, b):
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))


def main(pbf: str) -> None:
    # osmium's C++ filters drop the ~99% of objects with none of these keys before
    # Python sees them; without this a Python callback runs for every node in India.
    first = FirstPass()
    for obj in osmium.FileProcessor(pbf, osmium.osm.NODE | osmium.osm.WAY).with_filter(
        osmium.filter.KeyFilter("amenity", "shop", "craft", "place")
    ):
        if obj.is_node():
            first.node(obj)
        elif obj.is_way():
            first.way(obj)
    print(f"pass 1: {len(first.vendors)} vendor nodes, {len(first.ways)} vendor ways, {len(first.places)} cities/towns")

    wanted = {ref for _, refs in first.ways.values() for ref in refs}
    second = NodeCoords(wanted)
    for node in osmium.FileProcessor(pbf, osmium.osm.NODE).with_filter(osmium.filter.IdFilter(wanted)):
        second.node(node)
    for rec, refs in first.ways.values():
        pts = [second.coords[r] for r in refs if r in second.coords]
        if pts:
            rec["lat"] = sum(p[0] for p in pts) / len(pts)
            rec["lon"] = sum(p[1] for p in pts) / len(pts)
            first.vendors.append(rec)

    grid = defaultdict(list)
    for name, lat, lon in first.places:
        grid[(round(lat), round(lon))].append((name, lat, lon))

    def nearest_city(lat, lon):
        best = None
        for dlat in (-1, 0, 1):
            for dlon in (-1, 0, 1):
                for name, plat, plon in grid.get((round(lat) + dlat, round(lon) + dlon), []):
                    d = km((lat, lon), (plat, plon))
                    if best is None or d < best[0]:
                        best = (d, name)
        return best[1] if best and best[0] <= MAX_CITY_DISTANCE_KM else None

    resolved_cache = {}
    buckets = defaultdict(list)
    for rec in first.vendors:
        city_name = nearest_city(rec["lat"], rec["lon"]) or rec["addr_city"]
        if not city_name:
            continue
        key = (city_name, rec["addr_state"] or "")
        if key not in resolved_cache:
            resolved_cache[key] = resolve_place(city_name, context=rec["addr_state"] or "")
        place = resolved_cache[key]
        if place is None or not place.known:
            continue
        rec["city"], rec["state"], rec["tier"] = place.city, place.state, place.tier
        buckets[(place.city, rec["category"], rec["style"])].append(rec)

    kept = []
    for (_, _, _), recs in buckets.items():
        recs.sort(key=lambda r: (not r["phone"], not r["website"], r["name"]))
        seen = set()
        for rec in recs:
            if rec["name"].lower() in seen:
                continue
            seen.add(rec["name"].lower())
            kept.append(
                {
                    "osm": rec["osm"], "name": rec["name"], "category": rec["category"], "style": rec["style"],
                    "city": rec["city"], "state": rec["state"], "tier": rec["tier"],
                    "lat": round(rec["lat"], 5), "lon": round(rec["lon"], 5),
                    "phone": rec["phone"], "website": rec["website"],
                }
            )
            if len(seen) == PER_CITY_CATEGORY:
                break

    out = ROOT / "app" / "data" / "vendors"
    out.mkdir(parents=True, exist_ok=True)
    payload = {
        "source": "OpenStreetMap via Geofabrik India extract",
        "license": "(c) OpenStreetMap contributors, ODbL 1.0, https://www.openstreetmap.org/copyright",
        "extracted_from": Path(pbf).name,
        "per_city_category_cap": PER_CITY_CATEGORY,
        "vendors": kept,
    }
    with gzip.open(out / "osm_vendors.json.gz", "wt", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False)
    print(f"kept {len(kept)} vendors in {len({v['city'] for v in kept})} cities")
    print(Counter(v["category"] for v in kept))


if __name__ == "__main__":
    main(sys.argv[1])
