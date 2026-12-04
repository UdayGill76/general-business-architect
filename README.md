# General Event Planner (GEP)

Multi-agent system that turns a natural-language event-planning request into a
complete, budget-compliant, human-approved proposal. Capstone project CPG 2026-117, Thapar Institute of Engineering and
Technology (TIET), Patiala.

## Layout

```
backend/    FastAPI + LangGraph orchestrator, agents, vendor and permit data, tests
frontend/   React (Vite) UI
docs/       SRS section, diagrams, compliance notes and evaluation results
```

## Running it

### Backend

```
cd backend
python -m venv .venv
.venv\Scripts\activate          # Windows
pip install -r requirements.txt
python -m playwright install chromium   # one-time: renders invitation cards
uvicorn app.main:app --port 8000
```

`--reload` also works, but on Windows it can leave a worker process holding port 8000 with old code
after a crash; without it, restart the server by hand after changing backend code.

Runs with **zero configuration** — no API keys needed. `LLM_PROVIDER` defaults to
`mock`, which parses requests and writes the final proposal with rule-based logic
instead of a real LLM. `VENDOR_SOURCE` defaults to `listed` (real vendors with their
published prices, see "Vendor prices" below); `mock` switches back to the built-in
demo catalog (`app/data/mock_data.py`), which the test suite uses. Copy `backend/.env.example` to `backend/.env` to switch either of those on
later once you have keys.

Run tests: `cd backend && python -m pytest` (backend), `cd frontend && npm test` (frontend)

### Frontend

```
cd frontend
npm install
npm run dev
```

Opens on `http://localhost:5173`, talks to the backend at `http://localhost:8000`
(override with a `VITE_API_BASE_URL` env var / `frontend/.env` if needed).

## What's implemented

- **Orchestrator Agent** (`backend/app/agents/orchestrator.py`): parses the request into a `TaskSpec`:
  occasion, event type, guests, budget, city, date, venue type, marriage act, and per-function facts
  (alcohol, DJ/band, procession on public roads, pandal, generator, drone, ticketed).
- **Compliance Agent** (`backend/app/agents/compliance.py`, `backend/app/compliance/`): a deterministic
  rule engine over a versioned, source-cited registry (`compliance/registry/*.json`): Delhi,
  Chandigarh, Punjab and national items in full, plus each state's one-day liquor licence for 16 more
  states (46 rules in all). It decides which permits apply, applies venue-held licence
  exemptions, and reserves mandatory fees, gifts and a 10–15% buffer before any vendor is picked. If those
  alone don't fit, it stops early and says which choices would remove a fee. Every entry carries its
  official source and a verified date, or is marked unverified. Contradictory official sources are shown
  side by side.
- **Logistics Agent** (`backend/app/agents/logistics.py`): interactive, category-by-category vendor
  picker over real listed vendors (see "Vendor prices and locations"), with a reserve check that keeps
  every offered option solvable. Stated preferences ("garden venue", "DJ") narrow each category to the
  vendors that match.
- **Financial Agent** (`backend/app/core/financial_validator.py`): deterministic validation; separates
  mandatory from negotiable costs and only ever targets negotiable vendor lines.
- **Event details step**: after the request is parsed, a separate card asks the yes/no permit questions
  that fit the kind of event and takes an optional guest list CSV before any vendor is offered. A wedding
  is asked about the baraat, the marriage act, alcohol and a pandal; a conference or product launch about
  ticketing, alcohol and music, and about a tent only if the venue is outdoors; a puja about a shobha
  yatra and never alcohol. A question that is not asked counts as "no", but anything the request itself
  says ("cocktail hour") still applies (`backend/app/compliance/engine.py`, `ASKED_FOR_KIND`). A mock list is at `docs/samples/mock_guest_list.csv` and
  `GET /api/guests/sample.csv`.
- **Documentation Agent** (`backend/app/agents/documentation.py`, `backend/app/documents/`): on approval,
  writes the document pack to `backend/output/<request_id>/`:
  - proposal and cost breakdown (with the family split)
  - dated roadmap
  - compliance report
  - permit pack: the official Delhi marriage forms with your answers printed onto them (downloaded from
    revenue.delhi.gov.in on demand, cached in `backend/data/forms`, and only filled if the file matches the
    SHA-256 recorded in `backend/app/compliance/forms/overlays.json`), plus companion sheets, portal data
    sheets and an attachments checklist
  - guest list by function, point-person sheet, hospitality desk sheet
  - menu signage, RWA notice, vendor checklist, thank-you templates
- **Guests and gifting** (`backend/app/planning/`): CSV guest list by household (tier, side, functions,
  invite mode, diet, point person, out-of-town). Mithai, gifts, return gifts and shagun are priced into
  the budget, with a bride/groom/shared family split.
- **Invitation cards** (`backend/app/cards/`): 9 original templates rendered with Playwright, in English,
  Hindi or both:
  - print PDFs with 3 mm bleed and crop marks
  - WhatsApp PNGs
  - per-function inserts
  - personalised cards per household
  - the user approves before export
- **Personal data** (`backend/app/pii/`): form details are stored locally with Fernet encryption,
  masked in API responses and logs, never sent to the LLM, and deleted on request or 30 days after the event.
- **After approval only**: the approved plan card holds the workspace (documents with previews,
  invitation designer, legal-form intake, guests, permits). Planning and failed cards stay uncluttered.
- **Services you already have** (`backend/app/planning/provided.py`): an event "at Thapar University" (or
  "at our home", "the college auditorium") already has its venue; "we have our own photographer", "catering is
  arranged by the family" or "no need for decor" skips that stop too. This works in the first message or
  mid-plan, needs no LLM, and the plan ticket lists those services as "arranged by you" at no cost. Budget
  suggestions leave them out as well.
- **Questions in the chat** (`backend/app/qa/`): ask anything at any step, including after approval
  ("how much alcohol for 500 people?", "is the venue indoor and outdoor?", "where can I save?"). Each answer
  gets its own card under the question, naming the agent that answered and where the answer came from:
  - **your plan**: totals, the biggest cost, "what if we drop the DJ" or "what if 400 guests"
  - **the vendor's own page**: spaces, indoor/outdoor, parking, rooms, alcohol and DJ policy, read once per
    vendor when asked and saved for 30 days (`app/qa/vendor_pages.py`)
  - **GEP estimates**: drinks, food, seating, parking, generator size, staff, return gifts and rooms, worked
    out in plain arithmetic from assumptions the card shows and lets you change (`app/qa/calculators.py`)
  - **permit rules**: which permits in your plan match, and which would apply if your answers changed
  - **listed prices**: where you could save, and whether a price is high for that city
  - **typical booking lead times**, your guest list, and how to use GEP
  - **general guidance** for weather and customs, clearly labelled and only when Gemini is reachable
  Clear questions are routed by pattern with no LLM call; only unclear ones cost one lite-model call to
  classify. No answer changes the plan: follow-ups ("Show cheaper options") go through the normal flow.
  `POST /api/requests/{id}/ask` asks; `POST /api/calculators/{id}` recalculates an estimate.
- **Vendor choice**: each choice is headed "Pick a venue" (or caterer, DJ…) with what it covers, the route of
  every stop for the event, and each option's total for your guest count and what it would leave in the
  budget. The plan collapses to one line while you choose. When the options or the Approve button scroll
  out of view, a strip above the message box says what the plan is waiting for and jumps back to it (or
  approves directly).
- **Document side panel** (`frontend/src/components/DocumentPanel.jsx`, `PdfView.jsx`): clicking a
  document opens it beside the chat instead of in a new tab, with download, a zoom menu, a page counter,
  expand to the whole window and hide (Esc). PDFs are drawn by pdf.js (`react-pdf`), so they look the same
  on phones, where browsers will not show a PDF inside a page. Ctrl/cmd-click still opens a new tab.
- **HITL checkpoints**: `POST /api/requests/{id}/approve` for the plan and
  `POST /api/requests/{id}/card/approve` for the card.
- **LLM provider abstraction** (`backend/app/llm/provider.py`): `mock` / `gemini` / `groq` / `openrouter`,
  with automatic fallback to mock. The LLM only reads requests and writes prose; every total and the
  budget check are plain arithmetic.
- **Frontend** (`frontend/`): the "Transit Line" light theme. The five agents are
  coloured lines on a network diagram above the chat, with a train that moves to the agent working (or
  waiting on you); vendor choices are departure-board rows; the plan is a journey ticket with the total
  and the Approve button on its stub. No glass effects or animated backgrounds, for speed.

Research notes, decisions and the source of every legal item: `docs/compliance/PHASE3_PROPOSAL.md`.
Proposed SRS wording for the new scope: `docs/compliance/SRS_SCOPE_UPDATE.md`.

Nothing GEP produces is sent to guests or authorities. Every legal output carries the notice that rules
vary by state, must be confirmed with the issuing authority, and are not legal advice.

## Vendor prices and locations

- **Any place in India** (`backend/app/data/places.py`): a city, town or alias (Bombay, Gurgaon, Trivandrum)
  resolves offline to its state and a price tier. Tier comes from the official HRA city classification
  (Dept. of Expenditure O.M. No. 2/5/2017-E.II(B), 07.07.2017: X = tier 1, Y = tier 2, everything else = tier 3),
  transcribed in `app/data/geo/hra_classification.json`. State for smaller towns comes from an MIT-licensed list
  of ~1,200 cities (`app/data/geo/cities.json`). Compliance picks its state registry from the resolved state.
- **Listed prices** (`app/data/pricing/listed_vendors.json`): named vendors with the price they publish
  on WedMeGood, WeddingWire.in or VenueLook, the page link and the date it was read, plus a few
  hand-checked rows and 7 public halls at their published rent (`backend/scripts/listed_rows.py`). See
  "Vendor counts" below for the current numbers. Banquet venues are priced per plate with food included,
  so catering is not bought twice. These are listed or starting prices, usually before tax, not quotes.
- **Same vendor on two sites**: when one business is listed on several sites at the same kind of price
  (per plate, or flat), the cheaper listing is kept and the others are noted as "also listed on …".
  Names are matched loosely ("Amanda at Hotel Amanda" and "Hotel Amanda" are one vendor). Hand-checked
  rows always win.
- **Ranges where nothing is listed** (`app/data/pricing/ranges.json`): GEP shows a budget / mid / premium range,
  never a made-up single price. Ranges are the 10th–90th percentile of the listed prices in cities of the same
  tier, computed by `backend/scripts/build_listed_vendors.py` (no hand-typed numbers). The plan uses a range's
  midpoint, shows the full range, and the Financial Agent warns if the high end would break the budget.
- **Collecting prices** (`backend/scripts/collect_vendors.py`, run from `backend/`): one worker per site,
  all three running at once, each starting at a different point in the city list so they are never on
  the same city. Each site gets one request every 8–10 seconds; a site that rate-limits twice stops and
  the others carry on. Only public business facts are kept (name, listed price and unit, rating, review
  count, capacity, link): no photos, reviews or contacts. WedMeGood and BookEventz ask for reference use
  and no AI training; GEP uses the data only as cited reference. BookEventz and WeddingBazaar show no
  prices on their list pages and are not collected; Justdial's terms forbid it.
  - Run or resume: `python -u scripts/collect_vendors.py 300` (already collected pages are skipped)
  - Progress: `python scripts/collect_vendors.py --status`
  - Then rebuild: `python scripts/build_listed_vendors.py` and `python scripts/build_rag_index.py`
  - Cities: the first 100 by HRA class, then the hand-picked district towns and destinations in
    `backend/scripts/more_cities.py`.
- Hand-checked rows: edit `backend/scripts/listed_rows.py`, then run `python scripts/build_listed_vendors.py`.

### Vendor counts

Collected 2026-11-29 to 2026-12-02 across 300 cities, then merged (cheaper listing kept when one
business is on two sites):

| | Count |
|---|---|
| Listed vendors in the app | 31,516 in 291 cities (242 with all five core categories) |
| From WeddingWire.in / WedMeGood / VenueLook | 19,616 / 9,868 / 2,021 |
| Hand-checked rows and public halls | 11 |
| Duplicates merged across sites | 1,121 (967 vendors tagged "also listed on …") |
| Dropped as implausible prices | 172 |
| By category | 8,621 venues, 7,020 photographers, 5,394 DJs and bands, 5,244 caterers, 5,237 decorators |
| Per city | median 101 vendors (Patiala 109) |

Sound and AV, cakes, pandits, security and printing have no listings on these sites, so they are priced
from cited ranges. Cities outside the list still get real vendor names from OpenStreetMap (5,753 vendors
in 481 cities) with a price range. The RAG index covers 37,336 documents.

## Also implemented

- **Event kinds** (`backend/app/planning/templates.py`): wedding, conference, birthday, college fest,
  religious/puja, concert, private party and other each get their own vendor categories (for example sound
  and AV, cake, pandit and samagri, security, printing) and their own list of essentials. Fests and concerts
  are offered halls and grounds for hire at a flat rent instead of per-plate banquets.
- **Several functions** (`backend/app/planning/slots.py`): the event-details card can add functions to any
  event (Haldi, Mehendi, Sangeet, Wedding, Reception; Day 1, Day 2, Gala dinner; or your own), each with its
  own date, guest count and "at home". Each function gets its own venue, catering, decor and sound stops at
  its own guest count (no venue for a function at home); photography, printing and cake are booked once, a
  photographer's day rate counted for each day. The reserve check covers every function's remaining stops,
  so the whole multi-day plan stays within budget. "Use my pick for every function" reuses a pick at later
  functions when it still fits and isn't already covered (a venue with food included). The cost breakdown
  shows a subtotal per function.
- **Open vendor list** (`backend/app/data/vendors/osm_vendors.json.gz`): real named venues, caterers,
  bakeries, photographers, florists and printers across India from OpenStreetMap, built by
  `backend/scripts/extract_osm_vendors.py` from the free Geofabrik India extract. Map data has no prices,
  so these show the city's price range. (c) OpenStreetMap contributors, ODbL 1.0.
- **RAG** (`backend/app/rag/`): a local ChromaDB index over every vendor, price range and permit rule, each
  with its source link. It ranks options by the preferences you state, grounds answers about a price in the
  retrieved evidence, and is searchable at `GET /api/evidence?q=...`. Retrieval never produces a number used
  in budget math. Rebuilds itself when the data changes; `python scripts/build_rag_index.py` rebuilds it by hand.
- **Saved plans** (`backend/app/plan_persistence.py`): plans survive restarts, stored encrypted with the PII
  key in `backend/data/plans.sqlite3`.
- **LLM time limit**: one LLM step never takes longer than `LLM_TIME_BUDGET_SECONDS` (45 s), and one try
  of a model waits at most `LLM_ATTEMPT_SECONDS` (12 s) while lighter models are queued behind it. Reading
  requests tries the fast lite models first (`gemini-3.5-flash-lite`, `gemini-3.1-flash-lite`: answers in
  1–2 s); writing the plan summary tries the larger `gemini-3.6-flash` first. A model that fails or times
  out is skipped for `LLM_COOLDOWN_SECONDS` (30 s) while the others keep answering; only when every model
  fails does GEP fall back to rule-based parsing. A spent key moves on to the next key. Short requests the
  rules fully understand skip the LLM.
- **Any town in India**: besides the HRA list and ~1,200 cities, `backend/app/data/places.py` knows district
  towns and destinations that list missed (Ambala, Kurukshetra, Haldwani, Ayodhya, Jalgaon, Itanagar and
  others). Names that are also common words or other places ("Dwarka", "Hassan") are left out so a
  sentence is not misread.
- **Permits in every state**: Uttar Pradesh, Maharashtra, Rajasthan, Haryana, Tamil Nadu, Madhya Pradesh,
  Karnataka, Kerala, Telangana, Andhra Pradesh, Uttarakhand, Odisha, Goa, Himachal Pradesh, Chhattisgarh
  and Jharkhand have their own one-day liquor licence (name, authority, fee by venue type, lead time,
  sources; unverified, review after April 2027), and keep generic loudspeaker, procession, fire and
  entertainment entries. Other states get the generic versions, labelled unverified, with fees taken from
  the matching Delhi, Chandigarh and Punjab rules. Bihar, Gujarat, Mizoram and Nagaland are flagged as
  liquor-prohibited, and the alcohol question is not asked there.

## Still open

- **Unverified legal items**: several Chandigarh, Punjab and Delhi rules, the 16 state liquor licences
  (taken from news reports and secondary guides) and the IPRS tariff could not be confirmed on official pages; they are labelled unverified in every output. Re-verify registry entries
  after their `review_after` date.
- **Prices are listed prices, not quotes**, and cities without listings get a price range from their tier.
- **Gemini's larger model** (`gemini-3.6-flash`) has been timing out on Google's side; the lite models
  cover for it, but the first plan summary after a restart can take about 12 s longer.
- **Evaluation numbers** for the paper (how often plans fit, rounds to converge, agent timings,
  how often the LLM falls back) are not collected yet.

## Optional API keys

- **Gemini**: get a free key from Google AI Studio, put it in `backend/.env` as `GEMINI_API_KEY`,
  set `LLM_PROVIDER=gemini`. Everything also runs with `LLM_PROVIDER=mock` and no keys at all.
- **Groq / OpenRouter**: same pattern, if you choose to use them.

Nothing else needs installing — Python 3.13, Node 24, and npm 11 (already on this
machine) are all that's required to run everything above.
