import json
from functools import lru_cache
from pathlib import Path

from app.compliance.models import Jurisdiction

REGISTRY_DIR = Path(__file__).parent / "registry"
NATIONAL_CODE = "IN"
GENERIC_CODE = "IN-ANY"

KNOWN_JURISDICTIONS = {
    "IN-DL": ("Delhi (NCT)", ["delhi", "new delhi"]),
    "IN-CH": ("Chandigarh (UT)", ["chandigarh"]),
    "IN-PB": ("Punjab", ["patiala", "ludhiana", "amritsar", "jalandhar", "mohali", "sas nagar", "bathinda"]),
}


@lru_cache(maxsize=1)
def load_registry() -> dict[str, Jurisdiction]:
    jurisdictions = {}
    for path in sorted(REGISTRY_DIR.glob("*.json")):
        jurisdiction = Jurisdiction.model_validate(json.loads(path.read_text(encoding="utf-8")))
        jurisdictions[jurisdiction.code] = jurisdiction
    return jurisdictions


STATE_CODES = {"Delhi": "IN-DL", "Chandigarh": "IN-CH", "Punjab": "IN-PB"}


def jurisdiction_for_city(city: str | None, state: str | None = None) -> tuple[str | None, str | None]:
    if state is None and city:
        from app.data.places import resolve_place

        place = resolve_place(city)
        state = place.state if place else None
    code = STATE_CODES.get(state or "")
    if code:
        return code, KNOWN_JURISDICTIONS[code][0]
    if state:
        # State-level registry files name the state they cover.
        for jurisdiction in load_registry().values():
            if jurisdiction.state and jurisdiction.state.lower() == state.lower():
                return jurisdiction.code, jurisdiction.name
    if not city:
        return None, None
    lower = city.strip().lower()
    for code, (name, cities) in KNOWN_JURISDICTIONS.items():
        if lower in cities:
            return code, name
    return None, None
