"""Fake vendor/venue catalog used as the default sourcing backend for the Logistics
Agent. Stands in for the Google Places integration so the whole system runs
end-to-end with zero external setup. See vendor_service.py for the swap point.

Price points are deliberately spread (budget / mid / premium) per category and city
so the negotiation loop has real cheaper alternatives to fall back to when the
Financial Agent rejects a proposal.
"""

from app.models.schemas import Vendor

_RAW: list[dict] = [
    # ---- Venues (flat fee, capacity matters) ----
    {"id": "v-pat-01", "name": "Patiala Heritage Lawns", "category": "venue", "city": "Patiala",
     "rating": 4.3, "tags": ["outdoor", "garden", "traditional"], "unit_cost": 180000,
     "pricing_unit": "flat", "capacity": 600, "venue_type": "open_ground"},
    {"id": "v-pat-02", "name": "Royal Baradari Banquet", "category": "venue", "city": "Patiala",
     "rating": 4.6, "tags": ["indoor", "banquet", "luxury"], "unit_cost": 350000,
     "pricing_unit": "flat", "capacity": 500, "venue_type": "banquet_hall"},
    {"id": "v-pat-03", "name": "Green Acres Community Hall", "category": "venue", "city": "Patiala",
     "rating": 3.9, "tags": ["indoor", "budget-friendly"], "unit_cost": 60000,
     "pricing_unit": "flat", "capacity": 300, "venue_type": "community_centre"},
    {"id": "v-chd-01", "name": "Chandigarh Rose Garden Grounds", "category": "venue", "city": "Chandigarh",
     "rating": 4.4, "tags": ["outdoor", "garden"], "unit_cost": 220000,
     "pricing_unit": "flat", "capacity": 800, "venue_type": "open_ground"},
    {"id": "v-chd-02", "name": "Sector 17 Rooftop Terrace", "category": "venue", "city": "Chandigarh",
     "rating": 4.1, "tags": ["outdoor", "rooftop", "intimate"], "unit_cost": 90000,
     "pricing_unit": "flat", "capacity": 150, "venue_type": "other"},
    {"id": "v-del-01", "name": "Delhi Grand Convention Centre", "category": "venue", "city": "Delhi",
     "rating": 4.7, "tags": ["indoor", "banquet", "luxury", "corporate"], "unit_cost": 650000,
     "pricing_unit": "flat", "capacity": 1200, "venue_type": "banquet_hall"},
    {"id": "v-del-02", "name": "Aravalli Farmhouse", "category": "venue", "city": "Delhi",
     "rating": 4.2, "tags": ["outdoor", "farmhouse"], "unit_cost": 280000,
     "pricing_unit": "flat", "capacity": 400, "venue_type": "farmhouse"},
    {"id": "v-del-03", "name": "Lutyens Grand Hotel", "category": "venue", "city": "Delhi",
     "rating": 4.6, "tags": ["indoor", "hotel", "luxury"], "unit_cost": 420000,
     "pricing_unit": "flat", "capacity": 600, "venue_type": "hotel",
     "licences": ["liquor_service", "fire_noc"]},
    {"id": "v-mum-01", "name": "Marine Drive Banquet Hall", "category": "venue", "city": "Mumbai",
     "rating": 4.5, "tags": ["indoor", "banquet", "sea-view"], "unit_cost": 500000,
     "pricing_unit": "flat", "capacity": 700, "venue_type": "banquet_hall"},
    {"id": "v-blr-01", "name": "Whitefield Convention Park", "category": "venue", "city": "Bangalore",
     "rating": 4.3, "tags": ["indoor", "corporate", "conference"], "unit_cost": 300000,
     "pricing_unit": "flat", "capacity": 500, "venue_type": "other"},
    {"id": "v-jai-01", "name": "Jaipur Palace Courtyard", "category": "venue", "city": "Jaipur",
     "rating": 4.8, "tags": ["outdoor", "heritage", "luxury"], "unit_cost": 450000,
     "pricing_unit": "flat", "capacity": 600, "venue_type": "other"},

    # ---- Catering (per guest) ----
    {"id": "c-pat-01", "name": "Punjab Da Swaad Caterers", "category": "catering", "city": "Patiala",
     "rating": 4.4, "tags": ["vegetarian", "non-vegetarian", "traditional"], "unit_cost": 650,
     "pricing_unit": "per_guest"},
    {"id": "c-pat-02", "name": "Budget Bites Catering", "category": "catering", "city": "Patiala",
     "rating": 3.8, "tags": ["vegetarian", "budget-friendly"], "unit_cost": 350,
     "pricing_unit": "per_guest"},
    {"id": "c-chd-01", "name": "Chandigarh Gourmet Caterers", "category": "catering", "city": "Chandigarh",
     "rating": 4.6, "tags": ["vegetarian", "non-vegetarian", "premium"], "unit_cost": 950,
     "pricing_unit": "per_guest"},
    {"id": "c-del-01", "name": "Delhi Royal Feast", "category": "catering", "city": "Delhi",
     "rating": 4.7, "tags": ["non-vegetarian", "luxury", "multi-cuisine"], "unit_cost": 1400,
     "pricing_unit": "per_guest"},
    {"id": "c-del-02", "name": "Everyday Eats Catering", "category": "catering", "city": "Delhi",
     "rating": 4.0, "tags": ["vegetarian", "budget-friendly"], "unit_cost": 400,
     "pricing_unit": "per_guest"},
    {"id": "c-mum-01", "name": "Mumbai Coastal Kitchen", "category": "catering", "city": "Mumbai",
     "rating": 4.5, "tags": ["non-vegetarian", "seafood", "premium"], "unit_cost": 1100,
     "pricing_unit": "per_guest"},
    {"id": "c-blr-01", "name": "South Spice Corporate Catering", "category": "catering", "city": "Bangalore",
     "rating": 4.3, "tags": ["vegetarian", "non-vegetarian", "corporate"], "unit_cost": 700,
     "pricing_unit": "per_guest"},
    {"id": "c-jai-01", "name": "Rajwada Rasoi Caterers", "category": "catering", "city": "Jaipur",
     "rating": 4.6, "tags": ["vegetarian", "traditional", "premium"], "unit_cost": 900,
     "pricing_unit": "per_guest"},
    {"id": "c-gen-01", "name": "Any-City Standard Caterers", "category": "catering", "city": "Any",
     "rating": 4.0, "tags": ["vegetarian", "non-vegetarian"], "unit_cost": 550,
     "pricing_unit": "per_guest"},

    # ---- Decor (per guest, scales with venue size) ----
    {"id": "d-pat-01", "name": "Petal & Thread Decor", "category": "decor", "city": "Patiala",
     "rating": 4.2, "tags": ["floral", "traditional"], "unit_cost": 180, "pricing_unit": "per_guest"},
    {"id": "d-chd-01", "name": "Minimal Studio Decor", "category": "decor", "city": "Chandigarh",
     "rating": 4.0, "tags": ["minimal", "budget-friendly"], "unit_cost": 90, "pricing_unit": "per_guest"},
    {"id": "d-del-01", "name": "Grand Occasion Decorators", "category": "decor", "city": "Delhi",
     "rating": 4.6, "tags": ["luxury", "themed"], "unit_cost": 400, "pricing_unit": "per_guest"},
    {"id": "d-mum-01", "name": "Coastal Themes Decor", "category": "decor", "city": "Mumbai",
     "rating": 4.3, "tags": ["themed", "premium"], "unit_cost": 320, "pricing_unit": "per_guest"},
    {"id": "d-blr-01", "name": "Corporate Stagecraft", "category": "decor", "city": "Bangalore",
     "rating": 4.1, "tags": ["corporate", "minimal"], "unit_cost": 150, "pricing_unit": "per_guest"},
    {"id": "d-gen-01", "name": "Any-City Basic Decor", "category": "decor", "city": "Any",
     "rating": 3.9, "tags": ["budget-friendly"], "unit_cost": 70, "pricing_unit": "per_guest"},

    # ---- Entertainment (flat) ----
    {"id": "e-pat-01", "name": "Bhangra Beats Live Band", "category": "entertainment", "city": "Patiala",
     "rating": 4.5, "tags": ["live-music", "traditional"], "unit_cost": 70000, "pricing_unit": "flat"},
    {"id": "e-chd-01", "name": "DJ Tricity Sound System", "category": "entertainment", "city": "Chandigarh",
     "rating": 4.2, "tags": ["dj", "budget-friendly"], "unit_cost": 35000, "pricing_unit": "flat"},
    {"id": "e-del-01", "name": "Capital Celebrity Performers", "category": "entertainment", "city": "Delhi",
     "rating": 4.7, "tags": ["celebrity", "luxury"], "unit_cost": 400000, "pricing_unit": "flat"},
    {"id": "e-gen-01", "name": "Any-City Anchor & DJ Combo", "category": "entertainment", "city": "Any",
     "rating": 3.9, "tags": ["dj", "budget-friendly"], "unit_cost": 25000, "pricing_unit": "flat"},

    # ---- Photography (flat) ----
    {"id": "p-pat-01", "name": "Moments Studio Photography", "category": "photography", "city": "Patiala",
     "rating": 4.3, "tags": ["candid", "traditional"], "unit_cost": 45000, "pricing_unit": "flat"},
    {"id": "p-chd-01", "name": "Frame & Focus Cinematics", "category": "photography", "city": "Chandigarh",
     "rating": 4.6, "tags": ["cinematic", "premium"], "unit_cost": 90000, "pricing_unit": "flat"},
    {"id": "p-gen-01", "name": "Any-City Budget Photography", "category": "photography", "city": "Any",
     "rating": 3.8, "tags": ["budget-friendly"], "unit_cost": 18000, "pricing_unit": "flat"},
]

VENDOR_CATALOG: list[Vendor] = [Vendor(**v) for v in _RAW]
