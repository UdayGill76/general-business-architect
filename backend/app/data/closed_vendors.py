"""Vendors known to have closed, kept out of every offer.

The listing sites do not say when a business shuts, and checking each vendor's live
status would need a paid places API (excluded: nothing paid is used). So closures are
recorded when someone finds one, either by hand in data/closed_vendors.json or from the
"Permanently closed?" link on a picker option, which calls report_closed().

A closure is matched on the vendor's listing page when it has one, because the same
listing is often shown under several nearby cities (Kohinoor Catering Service appeared
under Patiala, Bathinda and Moga from one WeddingWire page); otherwise on the vendor id.
"""

import json
import threading
from datetime import date
from functools import lru_cache
from pathlib import Path

from app.models.schemas import Vendor

CLOSED_FILE = Path(__file__).resolve().parents[2] / "data" / "closed_vendors.json"
_LOCK = threading.Lock()


def _key(vendor: Vendor) -> str:
    return (vendor.price_source_url or vendor.id).strip().lower()


@lru_cache(maxsize=1)
def _closed() -> dict[str, dict]:
    if not CLOSED_FILE.exists():
        return {}
    rows = json.loads(CLOSED_FILE.read_text(encoding="utf-8")).get("closed", [])
    return {row["key"].strip().lower(): row for row in rows}


def is_closed(vendor: Vendor) -> bool:
    closed = _closed()
    return _key(vendor) in closed or vendor.id.lower() in closed


def without_closed(vendors: list[Vendor]) -> list[Vendor]:
    return [v for v in vendors if not is_closed(v)]


def report_closed(vendor: Vendor, reason: str = "reported permanently closed by a user") -> dict:
    """Records a closure so the vendor is not offered again, in any city."""
    entry = {
        "key": _key(vendor),
        "name": vendor.name,
        "city": vendor.city,
        "source": vendor.price_source,
        "reason": reason,
        "reported_on": date.today().isoformat(),
    }
    with _LOCK:
        rows = list(_closed().values())
        if entry["key"] not in {r["key"].strip().lower() for r in rows}:
            rows.append(entry)
            CLOSED_FILE.parent.mkdir(parents=True, exist_ok=True)
            CLOSED_FILE.write_text(json.dumps({"closed": rows}, indent=2, ensure_ascii=False), encoding="utf-8")
        _closed.cache_clear()
    return entry
