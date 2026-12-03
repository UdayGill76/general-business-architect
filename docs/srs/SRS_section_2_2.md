# SRS: Section 2.2 of the Mid-Semester Evaluation Report

> Extracted as text from MidSemEvalReport.pdf (pages 34-41) on 2026-11-29. Tables lost their layout in extraction; the PDF is the authoritative copy.

2.2 Software Requirement Specification
This Software Requirement Specification (SRS) describes the intended functional and
non-functional behaviour of the General Business Architect (GBA), the multi-agent
software system planned for Phase 2 of this capstone project. As implementation has
not yet begun at the time of this Mid-Semester Evaluation, the requirements below
represent the agreed design intent that will guide backend development, agent
orchestration, and interface design in the remainder of the semester.

2.2.1 Introduction
2.2.1.1 Purpose
The purpose of this document is to define, in a single consolidated reference, the
requirements governing the design and development of the General Business Architect
software system. It specifies what the system is intended to do, who it is intended for,
the boundaries of the system, and the external interfaces it must support. This SRS is
intended to serve two audiences simultaneously: it functions as an internal design
reference for the project team as Phase 2 implementation begins, and as a formal artifact
for the faculty mentor and evaluation panel to assess whether the planned system
satisfies the objectives approved during the original Proposal Evaluation.

This document does not describe the completed Phase 1 research paper, which is treated
separately in Section 2.1; it is concerned solely with the software artifact to be produced
in Phase 2. Because development has not yet started, the requirements captured here
are treated as the current baseline and may be refined as design decisions are finalized
during Phases 2 and 3 of the project methodology described in Section 1.8.

2.2.1.2 Intended Audience and Reading Suggestions
This SRS is intended for four groups of readers. The project team (Saksham Panwar,
Vrinda Chhabra, Uday Partap Singh Gill, Priyal Gupta, and Punya Kalra) will use it as
the primary reference while designing the agent architecture and implementing the
backend in Phases 2 and 3. The faculty mentors, Dr. Ashima Singh and Dr. Inderveer
Channa, will use it to verify that the planned system remains aligned with the objectives
approved at the Proposal Evaluation stage. The Mid-Semester and End-Semester
evaluation panels will use it to assess design maturity and technical feasibility. Finally,
any future developer extending the General Business Architect beyond the event-
planning use case demonstrated in this project will use it as an onboarding reference.

Readers primarily interested in what the system does should read Section 2.2.2 (Overall
Description). Readers interested in how users and external systems will interact with it
should read Section 2.2.3 (External Interface Requirements). Readers interested in the
theoretical and empirical basis for the design choices made here should refer back to
Section 2.1 (Literature Survey), which establishes the architectural precedents this
specification builds upon.

2.2.1.3 Project Scope
The General Business Architect is a multi-agent software system designed to
autonomously convert an unstructured, natural-language description of a non-technical
planning goal into a complete, constraint-compliant proposal, without requiring the user
to possess any technical expertise. Within the scope of this capstone project, the
system's capabilities will be designed generically but demonstrated and validated
through a single representative use case: large-scale event planning, in which a user
specifies a budget, occasion, and guest count, and the system autonomously produces
venue and catering recommendations, a budget breakdown, and a drafted invitation,
negotiating between competing constraints such as venue cost and headcount along the
way.

The scope of this SRS is limited to the software product itself and does not re-state the
broader project scope, assumptions, or constraints already documented in Sections 1.4
and 1.5 of this report, which continue to apply in full. Consistent with those sections,
real financial transactions, legal contract execution, and multi-industry generalization
beyond the event-planning demonstration remain outside the scope of the Phase 2
deliverable.

2.2.2 Overall Description
2.2.2.1 Product Perspective
The General Business Architect is a new, self-contained software product; it is not an
extension or module of an existing enterprise system. As identified in the literature
survey (Section 2.1.2), existing business-planning tools such as traditional Enterprise
Resource Planning (ERP) platforms are rigid and rely on manual data entry, and no
comparable agentic, negotiation-driven planning tool currently exists in the market. The
GBA is therefore positioned as a standalone web-based application, independent of any
pre-existing organizational software, though it is designed to interoperate with external
third-party data sources through standardized API and tool-access interfaces.

At a conceptual level, the product consists of a central Orchestrator Agent that receives
the user's natural-language request and constraints, and delegates sub-tasks to a set of
specialized agents, a Logistics Agent responsible for sourcing venues and materials, a
Financial Agent responsible for enforcing the user's stated budget, and a Documentation
Agent responsible for drafting the final proposal and invitation. These agents
communicate through an internal negotiation loop, in which the Financial Agent may
reject and request revisions to suggestions made by the Logistics Agent until a plan that
satisfies the stated budget is reached, before the Documentation Agent compiles the
final, human-reviewable output. This places the GBA architecturally in the same family
as the multi-agent orchestration frameworks reviewed in Section 2.1.2 (e.g., CrewAI,
AutoGen, LangGraph), but applied to a non-technical planning domain rather than to
software engineering tasks.

2.2.2.2 Product Features
At a high level, the General Business Architect is expected to provide the following
features:
Table 2.3: Planned Product Features
Feature Description
Conversational Intake
Accepts an unstructured natural-language description of the user's goal,
budget, and constraints through a chat-style interface, and asks clarifying
questions where information is missing or ambiguous.
Feature Description
Orchestrated Task Delegation
The Orchestrator Agent parses user intent and assigns sub-tasks to the
Logistics, Financial, and Documentation agents, coordinating their outputs
into a single coherent plan.
Logistics Recommendation The Logistics Agent sources and ranks venues, caterers, and materials appropriate to the stated occasion and guest count.
Budget Enforcement and
Negotiation
The Financial Agent validates every proposed line item against the user's
stated budget and iteratively renegotiates with the Logistics Agent until a
compliant plan is produced.
Data-Grounded
Recommendations (RAG)
Recommendations are grounded in external data retrieved through a
Retrieval-Augmented Generation pipeline rather than generated
speculatively, so that cost estimates and vendor details reflect real-world
data where available.
Automated Documentation
Generation
The Documentation Agent drafts a structured proposal document and an
invitation based on the finalized, budget-compliant plan.
Human-in-the-Loop
Approval
The finalized plan is presented to the user for explicit review and approval
before being treated as final output, consistent with the governance model
discussed in Section 1.10.
Execution Roadmap Output
The system produces a summarized, milestone-based roadmap alongside
the proposal, so the output functions as an actionable plan rather than a
static document.

2.2.3 External Interface Requirements
2.2.3.1 User Interfaces
The primary user interface will be a web-based, chat-style front end through which the
user describes their planning goal in natural language and answers any clarifying
questions posed by the Orchestrator Agent. Alongside the conversational panel, a
structured summary panel will display the evolving plan, budget and guest-count fields,
and the current recommendations from the Logistics Agent as they are proposed and,
where applicable, revised during negotiation.
Once a finalized plan has been reached, the interface will present a review screen
summarizing the complete proposal, including cost breakdown, selected venue and
catering options, and the drafted invitation, with explicit "Approve" and "Request
Changes" controls implementing the Human-in-the-Loop checkpoint described in
Section 2.2.2.2. The interface is intended to require no technical knowledge of AI,
agents, or orchestration on the part of the user; all agent activity will occur behind a
single, simplified conversational and review experience.

2.2.3.2 Hardware Interfaces
The General Business Architect is a cloud/web-hosted application and does not require
any specialized or dedicated hardware on the client side. End users will access the
system through any standard internet-connected device (laptop, desktop, or mobile)
equipped with a modern web browser; no additional peripherals, sensors, or local
hardware integration are required.
On the server side, the system does not require locally hosted GPU or specialized
compute hardware for its core reasoning capability, since the underlying language
model will be accessed remotely through a third-party LLM API rather than being
hosted or fine-tuned locally by the project team. Standard cloud compute resources,
sufficient to run the FastAPI backend, the orchestration logic, and the vector database
used for retrieval, will be sufficient for the scope of this project.
2.2.3.3 Software Interfaces
The system is expected to interface with the following external software components
and services:
Table 2.4: Planned Software Interfaces
Software Interface Purpose
LLM API (e.g., Anthropic
Claude API or equivalent)
Provides the core reasoning, planning, and natural-language generation
capability for the Orchestrator and all specialized sub-agents.
Vector Database (e.g.,
ChromaDB)
Stores embeddings for the Retrieval-Augmented Generation pipeline,
enabling agents to ground recommendations in retrieved, real-world
reference data rather than speculative generation.
Backend Web Framework
(FastAPI)
Hosts the orchestration logic, exposes the API endpoints consumed by
the front end, and manages agent state across a session.
Mapping / Places API Supplies venue location data, distance, and basic venue metadata to the Logistics Agent.
Pricing / Vendor Data Source Supplies cost estimates for venues, catering, and materials, used by the Financial Agent to validate proposals against the stated budget.
Software Interface Purpose
Document Generation Library Used by the Documentation Agent to render the final proposal and invitation into a shareable document format.
Model Context Protocol (MCP)
Interface
Provides the standardized, permissioned interface through which agents
access the external APIs and data sources listed above, consistent with
the architecture reviewed in Section 2.1.1.
2.2.4 Other Non-functional Requirements
In addition to the functional features and external interfaces described above, the
General Business Architect must satisfy the following non-functional requirements,
covering performance, safety, and security, which are treated as first-class design
constraints given that the system will make budget-affecting recommendations on
behalf of non-technical users.
2.2.4.1 Performance Requirements
The Orchestrator Agent shall acknowledge a user request and return an initial draft plan
within an interactive timeframe suitable for a conversational interface, targeted at a few
seconds per agent turn under normal API load. Because the Financial and Logistics
agents are designed to negotiate iteratively, the total number of negotiation rounds
required to reach a budget-compliant plan shall be bounded programmatically, with an
upper limit (targeted at 5 to 10 rounds) after which the system either converges on a
compliant plan or surfaces the unresolved conflict directly to the user rather than
continuing indefinitely. This bound keeps end-to-end response time for a complete
proposal within a practical range for a live demonstration, targeted at under a few
minutes from initial request to final reviewable plan.
The system shall be capable of supporting a small number of concurrent sessions,
sufficient for simultaneous use during evaluation and demonstration, without
significant degradation in response time. Given that each negotiation round consumes
LLM API tokens, the system shall track and cap the token budget consumed per session,
both to bound cost and to prevent a single runaway session from degrading performance
for others.
2.2.4.2 Safety Requirements
Consistent with the constraint already established in Section 1.5, the system shall not
execute any irreversible, real-world action, such as a financial transaction, a binding
vendor booking, or a legal filing, on the user's behalf. All outputs produced by the
Documentation Agent are advisory in nature and require explicit human confirmation,
through the Human-in-the-Loop approval step described in Section 2.2.2.2, before any
action based on them is taken outside the system.
The inter-agent negotiation loop between the Financial and Logistics agents shall be
bounded by a hard iteration cap, as described under Performance Requirements, to
prevent a runaway or non-converging negotiation from consuming unbounded time or
API resources. If the cap is reached without convergence, the system shall fail safely
by presenting the closest available plan along with a clearly flagged, unresolved
conflict, rather than silently returning an incomplete or non-compliant result as if it
were final.
Where an external data source, such as the mapping or pricing API, is unavailable or
returns incomplete data, the system shall degrade gracefully by falling back to clearly
labeled cached or approximate data rather than failing silently or fabricating unlabeled
figures. Any recommendation whose supporting cost or availability data could not be
verified through the Retrieval-Augmented Generation pipeline shall be explicitly
flagged as an estimate in the final proposal, so that the user is not misled into treating
an ungrounded figure as verified fact.
2.2.4.3 Security Requirements
The system shall follow data-minimization principles, retaining only the session-scoped
information (budget, preferences, guest count, and similar planning details) necessary
to generate a proposal, and shall not persist sensitive personal or financial data beyond
what is required for the active session, consistent with the constraint already established
in Section 1.5.
All communication between the client interface, the backend orchestration layer, and
external APIs shall be conducted over encrypted channels (HTTPS/TLS). API keys and
credentials for the LLM provider and any third-party data sources shall be managed
through server-side secret storage and shall never be exposed to the client interface.
Each specialized sub-agent shall be granted access, through the Model Context Protocol
interface described in Section 2.2.3.3, only to the specific external tools and data
sources required for its role, following a least-privilege access model; the Logistics
Agent, for instance, shall not require or be granted access to any payment-related
interface. Content retrieved from external sources such as mapping or pricing APIs shall
be treated strictly as untrusted data for grounding purposes, and shall not be interpreted
or executed as instructions by any agent, guarding against prompt-injection-style
manipulation through retrieved content. Finally, key actions taken during the
orchestration and negotiation process shall be logged in a session-level audit trail,
supporting traceability and enabling the human reviewer to understand how a given
recommendation was reached before approving it.
