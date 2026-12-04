# GEP Compliance & Wedding-Depth Initiative: Phase 1–3 Report

Status: **awaiting approval. No code has been changed.**
Prepared 2026-11-15. Jurisdictions: Delhi (NCT), Punjab, Chandigarh (UT).
Event types: wedding; corporate event / product launch; birthday / private party.

---

## 1. Audit summary (Phase 1)

### Architecture as it actually is
| Component | Location | Reality |
|---|---|---|
| Orchestrator | `backend/app/agents/orchestrator.py` `orchestrator_node` | Extracts `TaskSpec` (occasion, guest_count, budget, currency, city, date, preferences). It only asks about occasion, guest_count and budget. `date` is never populated by either the heuristics or the LLM prompt. |
| Logistics | `backend/app/agents/logistics.py` `offer_next_category` | You pick vendors one category at a time from 5 fixed `VendorCategory` values. Venue and catering are required. `_reserve_for` holds back the cheapest price of each remaining category, so every option offered still leaves a solvable plan. |
| Financial | `backend/app/agents/financial.py`, `backend/app/core/financial_validator.py` `validate_budget` | Deterministic and unit-tested. Runs once, at the end, from inside `offer_next_category`. The old reject/renegotiate loop is effectively replaced by the reserve check plus "reopen the costliest pick". |
| Documentation | `backend/app/agents/documentation.py` `finalize` | Produces one Markdown proposal: a template in mock mode, or an LLM narrative. No invitation (the SRS §2.2.2 promises one) and no files. |
| Graph | `backend/app/graph/workflow.py` | `creation_graph` and `choose_graph`, built around a picker node that loops on itself. |
| Approval step | `POST /requests/{id}/approve` | No reject endpoint (the README claims one exists). `PlanStatus.REJECTED` is never used. |
| State | `backend/app/models/state.py`, `backend/app/store.py` | Held in memory only. |
| Data | `backend/app/data/mock_data.py` | 32 made-up vendors. No RAG and no Google Places. |
| LLM | `backend/app/llm/provider.py` | The narrative prompt receives the whole `task_spec` and `proposal`, so anything added there reaches the provider. |
| UI | `frontend/src` | Renders the Markdown in the page. The 5-category palette is fixed in `categories.js` (chosen for colour-blind contrast). |
| Tests | `backend/tests` | 71 tests, all passing. |

### Event types
`occasion` is free text (17 heuristic keywords). Nothing branches on it, so in practice GEP supports one generic event type.

### Gap table
| Item | Status | Where | Missing |
|---|---|---|---|
| Total budget | Partial | `TaskSpec.budget`, `validate_budget` | Per-function budgets, split between families |
| 10–15% buffer | Missing | — | Reserve |
| Dates / muhurat | Missing | `TaskSpec.date` unused | Date intake, lead-time arithmetic |
| Venue first, capacity, indoor/outdoor, rooms | Partial | `CATEGORIES` order, `get_candidates` | Venue **type**, licences the venue holds, room inventory |
| Key vendors | Partial | 5 categories | Makeup; DJ vs live band as structured data; early-booking timing |
| Hospitality (room blocks, transfers, desk) | Missing | — | — |
| Attire / trousseau | Missing | — | — |
| Marriage registration (HMA/SMA) | Missing | — | — |
| PPL/IPRS/Novex | Missing | — | — |
| Loudspeaker permit | Missing | — | — |
| One-day liquor licence | Missing | — | — |
| Traffic / procession NOC | Missing | — | — |
| Fire / structural NOC | Missing | — | — |
| Caterer FSSAI check | Missing | `Vendor` has no licence field | — |
| Family meetings / rituals / functions | Missing | — | Model of separate functions |
| Invitation hierarchy | Missing | — | — |
| Per-guest function invitations | Missing | `guest_count: int` only | Guest list |
| VIP / elder point persons | Missing | — | — |
| Dietary needs | Partial | veg/non-veg tags | Jain, halal, non-alcoholic zones, counts, signage |
| Neighbours / RWA notice | Missing | — | — |
| Thank-you notes | Missing | — | — |
| Addition 1: card | Missing | — | — |
| Addition 2: gifts / mithai / shagun | Missing | — | — |
| Addition 3: permit fees in budget | Missing | `ProposalLineItem.category` is a closed enum | Non-vendor line items |
| Addition 4: filled legal forms | Missing | No PDF libraries | — |
| Addition 5: full intake | Partial | 3 required fields only | — |
| Addition 6: other event types | Missing | — | — |
| Roadmap with dated milestones | Missing | — | — |
| Legal notice on outputs (rule 5) | Missing | — | — |
| Never sends anything (rule 6) | Done | No outbound integrations | — |

---

## 2. Research summary (Phase 2)

### How to read this
- **Verified** means I read the official page on 2026-11-15 and the item states exactly what that page says.
- **Unverified** means the only evidence was secondary (news, law-firm or vendor blogs), or the official page blocked automated access (HTTP 403, TLS error, or content rendered by JavaScript). The design still models these items, but their fee, form and URL fields are flagged as unknown. **They need a manual check in a browser before GEP shows them as fact.**
- Several official pages **contradict each other**. Those conflicts are recorded as they are. I did not pick a winner.

### What blocked verification
copyright.gov.in (TLS error), iprs.org, pplindia.org, pib.gov.in, india.gov.in and traffic.delhipolice.gov.in all returned 403. fssai.gov.in renders its content with JavaScript, and firenoc.lgpunjab.gov.in reset the connection. I can retry these through the Chrome extension, which uses a real browser, if you want.

### 2.1 Wedding registry: Delhi (NCT)

**D-W1. Marriage registration, Hindu Marriage Act (HMA). VERIFIED, with conflicts.**
- **Authority:** Revenue Department, GNCTD. node/7684 says the SDM office where either spouse lives; node/6459 says the ADM's or Deputy Commissioner's office. **These conflict.**
- **Trigger:** both parties are Hindu, Buddhist, Jain or Sikh, and the marriage has already been solemnised.
- **Fee:** "Rs.100/-", deposited with the Marriage Clerk (node/7684). node/6459 only says "as applicable".
- **Timing:** filed after the ceremony. Certificate issued "normally within 15 days" (node/7684) or "within 14 days" (node/6459). node/7684 also says the certificate is issued the same day when both parties and a Gazetted Officer who attended the wedding appear in person.
- **Format:** B, form `anx16.pdf` plus the affidavit `marraff.pdf`. Online appointment through e-District (https://edistrict.delhigovt.nic.in/, linked from the page navigation). Fillability not checked.
- **Fields and attachments:** signed application from both spouses; DOB proof (matriculation, passport or birth certificate); residence proof; separate affidavits from each spouse; photos attested as specified; 2 passport photos each; the wedding card if available; a priest's certificate if married at a religious place; a divorce decree or death certificate where applicable; a conversion certificate where applicable.
- **Aadhaar:** "Adhaar No. is not compulsory" if a Voter ID, driving licence, passport or PAN is provided.
- **Sources:** https://revenue.delhi.gov.in/hi/node/7684 and https://revenue.delhi.gov.in/hi/node/6459 (both "Last Updated 13/11/2026"). Verified 2026-11-15.

**D-W2. Special Marriage Act (SMA) solemnisation. VERIFIED, with a fee conflict.**
- **Authority:** the SDM office (node/7684).
- **Trigger:** the marriage is under the SMA (inter-faith, or the couple chooses it).
- **Fee:** "Rs.15/-" deposited with the District cashier (node/7684) versus "Rs. 150/-" for solemnisation (node/6459). **These conflict.**
- **Lead time:** the notice of intended marriage is posted on the SDM notice board; objections are allowed "within 30 days"; the marriage is solemnised "after 30 days of the notice". One party must have lived in Delhi for more than 30 days before the notice. The response time is given as "60 days".
- **Roadmap milestones:**
  - residence established at T−60 days or earlier
  - notice filed at T−45 days at the latest, to leave margin
  - witness names submitted one day before
- **Format:** B, `anx18_2.pdf`.
- **Fields and attachments:** form signed by both parties; DOB proof; proof of Delhi residence (ration card or SHO report); affidavits; 2 passport photos each, attested by a Gazetted Officer; **3 witnesses**; divorce or death documents where applicable.
- **Sources:** as for D-W1. Verified 2026-11-15.

**D-W3. Liquor, P-10. VERIFIED.**
- **Authority:** Excise, Entertainment & Luxury Tax Department, GNCTD.
- **Trigger:** alcohol is served at any function held at a place that isn't a licensed premises.
- **Fee:**
  - "Rs 7,500" for service at a place other than licensed premises
  - "Rs 15,000" for a motel, banquet hall or farm that has no licence to serve liquor
- **Conditions:** the service area must be screened from public view; alcohol may be served only to people over 25; bills from a Delhi retail vend must be kept in original.
- **Format:** C, applied for through the e-Abkari portal (https://eabkari.delhi.gov.in/).
- **Lead time:** not stated on the official page. Unverified; news reports say "7 days".
- **Venue exemption:** the page implies that licensed premises don't need P-10. The L-38 annual licence for venues is reported only in news (2021). Unverified.
- **Related permits on the same page:** P-10A for commercial ticketed events, Rs 1,00,000, or Rs 2,00,000 from 24 to 31 December. P-13 costs Rs 5,000, but **its purpose wasn't captured**, so it's unverified.
- **Source:** https://excise.delhi.gov.in/hi/node/1065 ("Last Updated 11/11/2026"). Verified 2026-11-15.

**D-W4. Pandals and temporary structures, Delhi Fire Service (DFS). VERIFIED, but it's a safety checklist, not a permit.**
- **Permit:** the official page does **not** state that a pandal needs an NOC. Secondary sources describe pandals as "self-regulatory" under rule 29 of the DFS Rules 2010.
- **Safety rules on the page:**
  - ceiling height at least 3 m
  - 4.5 m clear margin on all sides
  - at least 15 m from railway lines, substations and other hazards
  - exits at least 2.5 m wide
  - no synthetic materials or ropes
  - nothing under live electrical lines
  - stand-by emergency lighting and extinguishers or water buckets
  - kitchen separated by non-combustible GI-sheet walls
  - no open-flame fireworks near the structure
- **Optional cost:** a standby fire tender at "Rs. 3000/ per day … at present", which "enhances" by Rs 200 every 1 April. **It's unclear whether Rs 3,000 is the current figure or a base year**, so this is flagged.
- **Venues:** booked halls must hold a valid fire NOC. This becomes a vendor-checklist item.
- **Source:** https://dfs.delhi.gov.in/dfs/temporary-structures ("Last Updated 13/11/2026"). Verified 2026-11-15.

**D-W5. Loudspeaker / amplified sound. UNVERIFIED.**
- **Legal basis:** the Noise Pollution (Regulation and Control) Rules, 2000 (no loudspeakers from 10 pm to 6 am except in closed premises).
- **Procedure:** news reports describe an April 2025 Delhi Police standing order requiring prior written permission, and barring tent and generator suppliers from supplying equipment without it. No official page, form or fee was found.

**D-W6. Traffic / procession NOC (baraat on a public road). UNVERIFIED.** The traffic police site returned 403. The only lead is a 2025 Delhi High Court judgment that refers to a traffic police approval letter.

**D-W7. Music (PPL / IPRS / Novex). UNVERIFIED and legally contested.**
- **Exemption:** Copyright Act s.52(1)(za) exempts performances "in the course of religious ceremonies". A DPIIT public notice (No. P-24029/56/2023-IPR-VII, 24 July 2023, per secondary sources) reads this to include "marriage procession and other social festivities associated with marriage", and directs copyright societies not to demand royalties.
- **Courts:** the Punjab & Haryana High Court and the Delhi High Court have reportedly qualified this (bona fides; DJ nights may not be covered).
- **Fees:** no tariff could be read (403).
- **This challenges the checklist's statement that DJ nights are not exempt.** The law is unsettled, so GEP should present it as a flagged risk, not as settled.

**D-W8. Caterer FSSAI licence. Basis known; portal UNVERIFIED.** The caterer must hold FSSAI registration or a licence under the FSS Act, 2006. Checked through FoSCoS (foscos.fssai.gov.in; the page rendered empty for me). This is a vendor-checklist item, not a cost to the host.

### 2.2 Wedding registry: Punjab (all UNVERIFIED)
- **P-W1. Marriage registration.**
  - Under the Punjab Compulsory Registration of Marriages Act, 2012: fee "as may be prescribed" (Act text on indiacode).
  - Forms are on india.gov.in (403). The Anand Marriage Act route for Sikhs is reported.
  - Fees range from Rs 500 to Rs 1,450 in secondary sources, which contradict each other.
- **P-W2. Liquor.**
  - An L-50A permit for a function at a private place, "Rs. 2000/- per day per function", according to the Punjab Liquor Permit & Pass Rules as amended in 2018 (quoted by a secondary source).
  - Marriage-palace licences are separate.
  - The Excise portal shows no fee text.
- **P-W3. Loudspeaker / DJ.**
  - Under the Punjab Instruments (Control of Noises) Act, 1956: written permission from the DM or an authorised officer (usually the SDM). No use from 10 pm to 6 am.
  - **District orders vary and are time-limited**; Patiala's ADM order ran until 5 August 2025. So Punjab needs registry entries **per district**.
- **P-W4. Fire.**
  - The Punjab Fire and Emergency Service Act, 2024 defines "pandal" and "erector".
  - Applications go through the NOC portal firenoc.lgpunjab.gov.in, which was unreachable.
  - Amritsar's single window required event NOCs 7 days in advance (news).
- **P-W5. Traffic.** Nothing found.

### 2.3 Wedding registry: Chandigarh (all UNVERIFIED)
- **C-W1. Marriage registration.** Online since 28 March 2018 (NIC news) or through Sampark centres. Fees conflict across secondary sources.
- **C-W2. Liquor, L-42 "special occasions" permit.**
  - Rs 5,000/day at MC community centres, open spaces, residences and bhawans.
  - Rs 10,000/day at hotels, restaurants, banquet halls, marriage palaces and other commercial places.
  - Source: Notification E&T/ETO(X)-2026/4145 of 10 March 2026, effective 1 April 2026, **as reported by TeamLease RegTech**. The official gazette hasn't been seen.
  - An L-5D annual venue licence (Rs 1 lakh, 2025–26) works as the venue exemption.
- **C-W3. Loudspeaker.** The district Permission Cell needs applications at least 24 hours ahead, but for rallies, processions and public meetings (secondary source). The procedure for private functions hasn't been found.
- **C-W4. Fire, C-W5. Traffic.** Nothing found.

### 2.4 National items (apply in all three)
- **N-1. Drones.**
  - Under the Drone Rules, 2021 and the Digital Sky airspace map: green zone needs no permission, yellow zone needs ATC permission, red zone needs Central Government permission.
  - Remote pilot certificate and a UIN for each drone.
  - Official pages returned 403, so this is UNVERIFIED. **Most of central Delhi is likely yellow or red**, so this matters for aerial wedding photography.
- **N-2. Event insurance.** Not a statutory requirement. Modelled as an optional cost.
- **N-3. FSSAI temporary registration for stalls.**
  - Rs 100, valid for up to 3 months, Form A on FoSCoS.
  - Covers retailers, hawkers and food-service providers at short events. Caterers are reportedly not eligible.
  - Secondary sources only, so UNVERIFIED.

### 2.5 Compliance matrices for other event types
(V = verified above, U = unverified)

**Corporate event / product launch**
| Item | Delhi | Punjab | Chandigarh | Trigger |
|---|---|---|---|---|
| Liquor | P-10 Rs 7,500 / 15,000 (V); **P-10A Rs 1–2 lakh if ticketed (V)** | L-50A (U) | L-42 (U) | alcohol at a non-licensed venue; ticketed |
| Music licence (PPL/IPRS) | Required; **no wedding exemption** (U fee) | same | same | recorded or live music |
| Public amusement / performance licence | Delhi Public Amusement Regulations 2023, Form-A on the Licensing portal; 2025 news says police licensing was withdrawn for 7 trades (U) | U | U | public or ticketed event |
| Loudspeaker | D-W5 (U) | P-W3 (U) | C-W3 (U) | amplified sound |
| Fire | D-W4 checklist (V) | P-W4 (U) | U | temporary structure |
| FSSAI | caterer check, plus N-3 if food stalls | same | same | food stalls |
| Drone | N-1 | N-1 | N-1 | aerial filming |
| Traffic | U | U | U | road use or crowd spill-over |

**Birthday / private party**
| Item | Delhi | Punjab | Chandigarh | Trigger |
|---|---|---|---|---|
| Liquor | P-10 Rs 7,500 (V); news says no portal registration is needed at private residences (U) | L-50A (U) | L-42 Rs 5,000 at a residence (U) | alcohol, not at a licensed venue |
| Loudspeaker | D-W5 (U) | P-W3 (U) | C-W3 (U) | amplified sound |
| Music licence | Probably not required at a non-public private home party (legal interpretation, **U**); the venue's responsibility at commercial venues | same | same | — |
| RWA / neighbour notice | Good practice, not a permit | same | same | function at home |
| Fire | D-W4 (V) if pandal | U | U | tent |

---

## 3. Proposed design

```
Intake (Orchestrator) ──► Compliance (deterministic) ──► reserve mandatory costs
        │                         ▲                                  │
        │                         │ re-run on every venue pick       ▼
        │                         └───────── Logistics picker ◄──► Financial
        ▼                                                            │
   Guest list / profile (CSV + forms, PII vault)                     ▼
                                                        HITL approve plan
                                                                     │
                                         Documentation: proposal, roadmap, card,
                                         form pack, sheets ──► HITL approve card ──► export files
```

- **Registry:** versioned data files, one per jurisdiction (and per district for Punjab), in `backend/app/compliance/registry/`. Each entry holds: id, name, purpose, authority, jurisdiction, trigger expression, exemptions, lead time, fee, fee range, `fee_status`, format type, official URL, form URL plus SHA-256, field map, attachments, sources, `verified_on`, `review_after` and `status` (verified / conflict / unverified).
- **Applicability engine:** plain Python that evaluates triggers against a `EventFacts` object (functions, venue type, licences the venue holds, alcohol, DJ or band, procession, structures, generator, drone, ticketed, marriage act, date). No LLM. Unit-tested on its own, the same way as `validate_budget`.
- **Line items:** `ProposalLineItem` gains `kind` (vendor / compliance / gifting / hospitality / buffer), `negotiable`, `function_id` and `funded_by`. The vendor category becomes optional for non-vendor kinds.
- **Functions:** `TaskSpec` gains `functions: list[Function]` (name, date, venue type, guest subset, and flags for alcohol, music, procession and structure). A non-wedding event is simply one function.

---

## 4. Decisions for you

### A. Agent design
**Recommendation:** add a new **Compliance Agent**, a deterministic node that wraps the engine. The Documentation Agent is extended to *render* what Compliance decided.
- **Alternative:** extend the Documentation Agent only. Rejected, because applicability has to be known *before* budgeting (rule F), and Documentation runs after approval.
- **Routing:** Orchestrator → Compliance → Logistics picker. Compliance re-runs inside the picker whenever a venue is picked, since venue type changes what's exempt. On approval, Documentation reads Compliance's output.
- **Trade-off:** one more graph node and agent colour in the UI. This needs your approval as "a new agent" under rule 2.

### B. Applicability logic
**Recommendation:** a **deterministic, versioned registry**. The LLM only extracts facts from free text ("we'll have a DJ"), and **you confirm those facts** on a checklist before they count.
- **Hotel blanket licences:** each venue carries `holds: [liquor_service, fire_noc, ppl, iprs, …]`. An entry is exempt if the venue holds the matching licence.
- Exemptions become a "get written proof from the venue" checklist item rather than disappearing silently.
- **Alternatives:** LLM-decided (not auditable, risks inventing items); hybrid where the LLM proposes and rules confirm (more complex for little benefit).

### C. Form handling
| Type | Recommendation |
|---|---|
| A | Fill AcroForm fields with `pypdf` (new dependency), then read them back in tests. |
| B | v1: a **filled companion sheet** that lists each form field in the form's own order, with values, for copying by hand. v2: a coordinate overlay per form, which needs hand-mapped coordinates for each PDF. |
| C | A portal data sheet with step-by-step instructions, the official link and the `verified_on` date. |

- Most items found are **C** (e-Abkari, e-District, FoSCoS, Digital Sky, PPL/IPRS). The Delhi marriage forms are B.
- **Official PDFs:** **link only, plus an optional on-demand download** into a local cache, pinned by SHA-256. If the hash changes, the form is marked "changed — re-verify". I recommend against bundling the PDFs in the repo, because they go stale silently.
- **Staleness:**
  - `review_after` is `verified_on` + 90 days.
  - Overdue entries print a warning on every output.
  - A `verify_registry` script checks URLs and hashes.
  - Unverified entries are always shown as unverified.

### D. Intake
- **Upfront (about 8 quick questions):** date, city, functions, venue type, alcohol, DJ or band, procession on a public road, tent or generator, drones, ticketed? These are the trigger facts. The budget can't be correct without them.
- **Progressive, only for documents you choose to generate:** personal data (names, DOB, addresses, ID type and number, witnesses, photos).
- **One canonical profile:** `People` (bride, groom, hosts, witnesses), `Addresses` and `IDs`. Each registry form has a `field_map` from its fields to profile paths. Intake asks only for the paths that are still empty.

### E. Personal data
- **Storage:** a separate local store (SQLite) with field-level encryption (`cryptography` Fernet, new dependency). The key comes from `.env`.
- `GBAState` holds only a profile ID. **Personal data never goes to the LLM**, and form filling is deterministic.
- **Retention:** deleted on request, or automatically 30 days after the last event date.
- **Logs:** a filter masks ID numbers and DOBs.
- **Aadhaar:** don't collect full Aadhaar numbers. The official Delhi page accepts a Voter ID, driving licence, passport or PAN instead, so default to those.

### F. Budget integration
**I confirm your order, with one challenge.** Reserve, in this order:
1. Buffer, default 10%, adjustable from 10% to 15%.
2. Mandatory compliance fees. Where a fee is a range or unverified, reserve the top of the range and label it.
3. Gifting at the tiers you chose, which can be trimmed but only with your consent.
4. Then negotiate the flexible vendor items through the existing `_reserve_for` and `budget_left` path.

- **The challenge:** many "mandatory" costs are triggered by choices (alcohol, a farmhouse instead of a hotel). When mandatory costs alone exceed the budget, GEP should stop **before the vendor picker**. It shows the minimum feasible budget and names which choices create which costs (for example, "a hotel venue removes P-10, Rs 15,000"). It never trims a statutory fee.
- **Family split:** each line carries `funded_by` (bride's side, groom's side or shared), taken from function-level defaults. The proposal shows totals for each family, with optional budgets for each family.

### G. Gifts and mithai
| Tier | Gets |
|---|---|
| T1 Deity / temple, grandparents, eldest | Card, premium mithai, gift |
| T2 Close relatives, elders, VIPs | Card (in person), mithai box, gift |
| T3 Extended family, family friends | Card, mithai box |
| T4 Colleagues, distant friends | E-invite only |

- **Return gifts:** per attending guest, for each function you mark.
- **Shagun:** a line you enter (recipient and amount). GEP doesn't guess.
- **Unit costs:** a mock catalog labelled **"estimate"** (there's no real price source yet; it's a candidate for RAG later), and you can edit every value.
- **Quantities:** mithai and gifts are counted **per household invited in person**; return gifts per expected attendee.

### H. Wedding card
- **Rendering:** HTML/CSS rendered by **Playwright with headless Chromium**. It shapes Devanagari correctly and supports CSS `@page` bleed. This is a new dependency of roughly 150 MB for the browser.
- **Rejected alternatives:**
  - WeasyPrint: also shapes Devanagari through Pango, but needs a GTK install on Windows, which is painful.
  - ReportLab: shapes Devanagari poorly.
- **Fonts:** Noto Serif Devanagari and Tiro Devanagari Hindi, both under the OFL licence and bundled.
- **Templates:** 2 (traditional, modern), with original SVG ornament only.
- **Personalisation:** English, Hindi or bilingual. Names like "Shri ___ & Family" per household; insert cards per household, filtered to the functions that household is invited to.
- **Outputs:**
  - a print PDF at 5×7 in with 3 mm bleed and crop marks
  - a PNG for WhatsApp at 1080×1350
- **A second approval step:** a preview you approve before anything is exported.

### I. Guest list model
- **The unit is the household:** name, member count, side, relationship tier (T1–T4), functions invited to, invite mode (in person or digital), dietary counts (veg / Jain / halal / non-veg / non-alcoholic), assigned point person, out-of-town flag and arrival details.
- **Import:** a CSV template plus in-app editing. No LLM involved.
- **What it drives:** room blocks and transfers come from the out-of-town households; signage counts come from the dietary counts.

### J. Jurisdiction scope for v1
**Delhi first**, since it has the most verified entries. Then Chandigarh, then Punjab, starting with Patiala district, because Punjab rules vary by district.

### K. Other event types
**Order:** wedding (Delhi) → corporate / product launch (Delhi; it brings in P-10A, music licences and public-amusement rules) → birthday / private party (lightest) → the same three for Chandigarh and Punjab.

### L. Testing
- **Applicability:** a table-driven unit test for each registry entry and trigger, covering the hotel-versus-farmhouse pair.
- **Golden form tests:** fill the form, read the fields back, and compare with expected values (type A). Snapshot tests for companion sheets (type B).
- **Negotiation:**
  - mandatory costs are reserved and never trimmed
  - the plan fails fast when mandatory costs plus the buffer exceed the budget
  - per-family totals are correct
- **End to end:** the 5 acceptance scenarios, each as an API-level test.
- **Experiment:** yes, add **compliance load** (mandatory cost as a share of budget) and venue type as independent variables, alongside budget tightness, guest count and vendor options.

### Milestones (Phase 4, each shown to you before moving on)
1. Schema: functions, line-item `kind`, date and venue type in intake. Update `validate_budget` and its tests.
2. Registry for Delhi weddings, applicability engine, Compliance node, mandatory reserve plus buffer.
3. Guest list, gifting model and family split.
4. Documentation pack: roadmap, form sheets (B/C), checklists, signage, RWA letter, thank-you notes, legal notice.
5. Personal-data vault and progressive intake.
6. Card rendering.
7. Corporate and birthday event types, then Chandigarh, then Punjab.
8. UI work (new line-item kinds need palette work in `categories.js`), README and docs.

---

## 5. Open questions
1. **New agent and dependencies:** do you approve the Compliance Agent node, `pypdf`, `cryptography` and Playwright?
2. **Unverified items:** should I retry the blocked official sites through the Chrome extension (a real browser), or will someone on the team check them by hand? Until then, v1 would ship with many entries marked "unverified".
3. **Official conflicts** (Delhi SMA fee Rs 15 vs Rs 150; SDM vs ADM/DC office; 14 vs 15 days): show both values with sources, or should someone call the office?
4. **Music licence stance for weddings:** show it as "exemption claimed under s.52(1)(za), contested; check with your DJ/venue" (my recommendation), or treat it as required, as your checklist says?
5. **Scope against the SRS:** §1.5 says GEP "does not account for … region-specific regulatory variation". Should the paper be updated?
6. **Gift unit costs:** is a labelled mock estimate acceptable for the demo?
7. **Card:** which languages for v1, bilingual or English only?
8. **Retention period** for personal data (I proposed 30 days after the event)?
9. **Hospitality and attire:** full modelling (room blocks, transfers) or checklist and roadmap items only in v1? I recommend checklist only.

---

*Legal notice that every legal output will carry: "Rules vary by state and change over time. Confirm every requirement, fee and form with the issuing authority before acting. This is not legal advice."*

---

## 6. Decisions recorded (2026-11-15)
- **Approved:**
  - the new Compliance Agent node
  - the new dependencies `pypdf`, `cryptography` and Playwright
  - the build order in §4
- **Blocked sites:** retried in a real browser through the Chrome extension. Results are in §7.
- **Contradictory official sources:** GEP shows **every conflicting value with its source**, and tells the user to confirm with the named office.
- **Music licences at weddings:** shown as **"probably exempt"**, with the caveats listed.
- **SRS / paper:** updated to reflect the regional-regulation scope. See `SRS_SCOPE_UPDATE.md`.
- **The smaller questions** (gift prices, card languages, retention, hospitality depth) weren't answered. I'm using the defaults recommended in §4 until you say otherwise:
  - mock gift estimates, clearly labelled
  - bilingual card
  - personal data deleted 30 days after the event
  - hospitality and attire as checklist items only

## 7. Second pass with a real browser (2026-11-15)
| Item | Result | Official source |
|---|---|---|
| Copyright Office notice | **VERIFIED.** Public Notice No. 10-26/2019-CO, dated 27 August 2019, signed by the Registrar of Copyrights. It quotes s.52(1)(za) and its Explanation ("religious ceremony including a marriage procession and other social festivities associated with a marriage"), and concludes "no license is required to be obtained" for sound recordings at such functions. The 2023 DPIIT notice is still secondary-only. | https://copyright.gov.in/Latest_Notice37.aspx (page updated 31 July 2026) |
| IPRS on weddings | **VERIFIED.** IPRS's own homepage says it "does not charge any Royalty or License Fees for Events/Functions declared as Marriage Processions or Social Festivities as per law", and that it "issues Free of Cost (FOC) License for such events to verify claims". | https://iprs.org/ |
| PPL tariff, events without sponsors or tickets (Category 33(B)) | **VERIFIED.** §1.1 base tariff by attendance: 0–100 = Rs 77,280 (A-class cities) or 70,840 (other cities), rising to 901–1050 = Rs 2,38,280 / 2,31,840, then +168 per pax above that. Pool, terrace and lawn events add Rs 50,000. Each celebrity adds Rs 3 lakh. §1.2 family functions **at non-star and 2-star hotels only**: 0–100 = Rs 10,000 / 7,500; 101–250 = 15,750 / 11,813; 251–500 = 25,000 / 18,750; 501–1000 = 40,000 / 30,000. It is not applicable to banquets, lawns, farmhouses, resorts and similar venues. The source is a PDF titled "Annual Report 2025-26". Tax treatment isn't stated in what I read. | https://www.pplindia.org/tariffs/33-b-events-without-sponsors-tickets.pdf |
| PPL's own stance | PPL's newsroom links a Bar & Bench report (21 Aug 2024): the Bombay High Court at Goa struck down a **Goa government** circular of 30 Jan 2024 that exempted wedding music, holding that it exceeded s.52(1)(za) (*PPL v. State of Goa*). This is secondary reporting, and the ruling concerned a state circular, not the central notice. | https://www.pplindia.org/ → barandbench.com |
| Drones | **VERIFIED** (PIB, 24 Sep 2021). Green zone needs no permission for drones up to 500 kg. Yellow zone (8–12 km from an airport above 200 ft, 5–8 km from an airport above ground) needs ATC permission. Red zone needs Central Government permission. The live map is at https://digitalsky.dgca.gov.in/home. No remote pilot licence is needed for micro drones flown non-commercially. *The rules may have been amended since 2021, so re-check them.* | https://pib.gov.in/PressReleasePage.aspx?PRID=1757850 |
| FoSCoS | **VERIFIED as a portal only.** It offers "FBO Search", "Caterers near me" and Tatkal licences; helpline 1800-11-2100. fssai.gov.in/cms/registration.php now returns 404. | https://foscos.fssai.gov.in/ |
| Delhi Traffic Police | Still **403 Forbidden** in a real browser. UNVERIFIED. | — |
| Punjab fire NOC portal | Still unreachable (error page). UNVERIFIED. | — |
| india.gov.in Punjab marriage form | The page **no longer exists** (404). UNVERIFIED. | — |

### Music-licence rule GEP will use for weddings
- **Status:** "Probably exempt."
- **Grounds:** s.52(1)(za) of the Copyright Act, the 2019 Copyright Office notice and IPRS's stated free-of-cost wedding licence.
- **Caveats GEP shows:**
  - The exemption covers *bona fide* marriage functions only.
  - PPL publishes a paid tariff for family functions and has litigated the point (Goa, 2024).
  - A commercial, ticketed or sponsored DJ night is not covered.
  - Ask the venue or DJ what they hold.
- **Optional cost line:** the PPL §1.2 figure is shown as an *optional* line, not reserved, and only where the venue is a non-star or 2-star hotel.
