# Proposed SRS / paper amendments (regional compliance scope)

These are replacement texts for the Mid-Semester Evaluation Report. The PDF can't be edited here, so paste them into the source document.

## §1.5 Constraints, item 4
**Current:** "The prototype will be developed and evaluated primarily in English, and does not currently account for multi-language or region-specific regulatory variation."

**Proposed:** "The prototype is developed and evaluated primarily in English, with bilingual (English/Hindi) output for invitation artefacts. Region-specific regulatory requirements are modelled for an initial set of jurisdictions: the National Capital Territory of Delhi, the Union Territory of Chandigarh and the State of Punjab. They are held in a versioned, source-cited compliance registry. Every requirement carries its official source and a last-verified date. Requirements that cannot be verified against an official source are explicitly marked as unverified, never inferred. Where official sources contradict each other, all values are shown with their sources, and the user is directed to the issuing office. Regulatory coverage of other jurisdictions is out of scope."

## §1.5 Constraints, item 3 (addition)
Append: "The system prepares, but never submits, statutory applications and permits, and never contacts guests or authorities. Every compliance output carries a notice that rules vary by jurisdiction and change over time, that the user must confirm requirements with the issuing authority, and that the output is not legal advice."

## §2.2.2 Functional requirements (new rows)
| Feature | Description |
|---|---|
| Compliance Determination | A deterministic Compliance Agent evaluates event facts (venue type, alcohol service, amplified music, public-road processions, temporary structures, aerial filming, marriage statute) against the jurisdiction registry, applies venue-held licence exemptions, and outputs the applicable permits with fees, lead times and official sources. |
| Mandatory-Cost Reservation | Statutory fees and a 10–15% contingency buffer are reserved before negotiation. The Financial–Logistics negotiation operates only over flexible line items. Infeasibility is reported before vendor selection, naming which choices create which mandatory costs. |
| Compliance Documentation | The Documentation Agent produces filled companion sheets or portal data sheets for each applicable permit, attachment checklists, and a roadmap with dated statutory milestones. |
| Invitation Artefacts | A designed, personalised bilingual invitation card (print PDF with bleed, plus an image for messaging apps) with per-function insert cards, released only after explicit user approval. |
| Gifting and Hospitality | Mithai, gifts, return gifts and shagun are planned by guest tier and invite mode, then priced into the budget. |

## §2.2.4.3 Security requirements (addition)
"Personally identifiable information required for statutory forms is stored locally with field-level encryption. It is never transmitted to an LLM provider, is masked in logs, and is deleted on request or 30 days after the event."

## Evaluation (addition)
Add **compliance load** (mandatory statutory cost as a share of budget) and **venue type** as independent variables, alongside budget tightness, guest count and vendor-option count.
