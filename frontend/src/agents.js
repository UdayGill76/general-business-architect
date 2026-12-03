// Single source of truth for agent identity: each agent is one line on the transit
// diagram, and its colour is used everywhere that agent’s work shows up (stations, card
// header swatches, trace entries, sidebar stubs, the composer chip). Validated on
// porcelain; every hue clears 4.5:1 as text on white, so textColor is the same value.
export const AGENTS = [
  { id: "orchestrator", label: "Orchestrator", color: "#7B3FE4", textColor: "#7B3FE4" },
  { id: "compliance", label: "Compliance", color: "#B45309", textColor: "#B45309" },
  { id: "logistics", label: "Logistics", color: "#16834A", textColor: "#16834A" },
  { id: "financial", label: "Financial", color: "#1D4ED8", textColor: "#1D4ED8" },
  { id: "documentation", label: "Documentation", color: "#BE185D", textColor: "#BE185D" },
];

export const AGENT_MAP = Object.fromEntries(AGENTS.map((a) => [a.id, a]));

// Ordered, deduplicated list of agents that actually appear in a history trace.
export function agentTrail(history) {
  const seen = [];
  for (const event of history || []) {
    if (event.actor !== "user" && !seen.includes(event.actor)) seen.push(event.actor);
  }
  return seen;
}

// Which agent's color should represent a plan's current resting state — used for the
// sidebar status dot and the settled pipeline strip on a historical turn.
export function restingAgent(status) {
  if (status === "finalized") return "documentation";
  if (status === "awaiting_approval") return "financial";
  if (status === "negotiation_failed") return "financial";
  if (status === "choosing_vendor") return "logistics";
  if (status === "needs_details") return "compliance";
  return "orchestrator";
}

// Which agent would receive the user's next message, given the composer's mode —
// drives the inline "who's listening" chip.
export function nextRecipient(mode) {
  // Both a revision message and a mid-picker message go to Logistics — the only
  // agent involved in either reopening a category or answering a vendor question.
  if (mode === "awaiting_approval" || mode === "choosing_vendor") return "logistics";
  return "orchestrator"; // fresh request, retry after negotiation_failed, or answering a clarifying question
}

// The sidebar's at-a-glance status for one conversation — a coarser grouping than
// PlanStatus: the user asked for a clear visual split between "hasn't been approved
// yet" (awaiting_approval), "failed negotiation" (negotiation_failed), and "still
// being worked on" (everything mid-flow), plus a fourth state for the ones already
// done. Returns null for a brand-new conversation with no plan yet — nothing to
// badge.
export function sidebarStatus(status) {
  if (!status) return null;
  if (status === "finalized") return { tone: "done", label: "Approved" };
  if (status === "awaiting_approval") return { tone: "waiting", label: "Needs approval" };
  if (status === "negotiation_failed") return { tone: "failed", label: "Failed" };
  return { tone: "progress", label: "In progress" }; // drafting, needs_clarification, choosing_vendor, negotiating
}

const TERMINAL_STATUSES = ["awaiting_approval", "negotiation_failed", "needs_clarification", "choosing_vendor", "needs_details"];
// Mirrors backend/app/graph/workflow.py's edges: orchestrator -> logistics -> financial,
// and financial's conditional edge loops back to logistics on a rejection.
const NEXT_AGENT = { orchestrator: "compliance", compliance: "logistics", logistics: "financial", financial: "logistics" };

// Turns one streamed plan snapshot (see api.js's createRequestStream/continueClarificationStream)
// into what the pending turn should show: which nodes are already reached, which one is
// running right now, and a sentence naming it — all derived from the real graph state
// instead of a client-timed guess.
export function deriveLiveState(event) {
  const history = event?.history || [];
  const reached = agentTrail(history);
  const lastActor = [...history].reverse().find((h) => h.actor !== "user")?.actor;
  const done = TERMINAL_STATUSES.includes(event?.status);
  const active = done ? null : lastActor ? NEXT_AGENT[lastActor] || null : "orchestrator";
  const round = event?.negotiation_round || 0;

  let label;
  if (done) label = "Wrapping up…";
  else if (!lastActor) label = "Orchestrator is parsing your request…";
  else if (lastActor === "orchestrator") label = "Compliance is checking permits and fees…";
  else if (lastActor === "compliance") label = "Logistics is sourcing vendors…";
  else if (lastActor === "logistics") label = `Financial is checking round ${round} against budget…`;
  else label = `Logistics is revising the proposal for round ${round + 1}…`;

  return { reached, active, label };
}

const CHOICE_TERMINAL_STATUSES = ["choosing_vendor", "awaiting_approval", "negotiation_failed", "needs_details"];

// Same idea as deriveLiveState, for the interactive category-choice stream (see
// api.js's chooseVendorStream/skipCategoryStream) instead of the composer-driven
// ones. That flow's server-side messages (offering/skipping/reopening a category —
// see backend/app/agents/logistics.py's offer_next_category) are already
// well-composed, human-readable sentences, so this surfaces the latest one directly
// rather than re-deriving separate client-side phrasing for a different narrative.
export function deriveChoiceLiveState(event) {
  const history = event?.history || [];
  const done = CHOICE_TERMINAL_STATUSES.includes(event?.status);
  const last = history[history.length - 1];
  return {
    reached: agentTrail(history),
    active: done ? null : "logistics",
    label: done ? "Wrapping up…" : last?.message || "Logistics is working on it…",
  };
}
