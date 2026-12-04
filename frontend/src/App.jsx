import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import {
  askQuestion,
  adjustBudget,
  approveRequest,
  changeCategoryStream,
  chooseVendorStream,
  continueClarificationStream,
  retryAfterFailureStream,
  createRequestStream,
  pickerMessageStream,
  reviseMessageStream,
  skipCategoryStream,
  reportClosedStream,
  submitDetailsStream,
  suggestBudget,
} from "./api";
import { agentTrail, deriveChoiceLiveState, deriveLiveState } from "./agents";
import { categoryLabel, choicePlural, choiceShort, choiceTitle } from "./categories";
import AgentTurn from "./components/AgentTurn";
import AnswerCard from "./components/AnswerCard";
import Composer from "./components/Composer";
import DocumentPanel from "./components/DocumentPanel";
import EmptyState from "./components/EmptyState";
import MessageUser from "./components/MessageUser";
import PendingTurn from "./components/PendingTurn";
import NetworkBand from "./components/NetworkBand";
import Sidebar from "./components/Sidebar";
import { DocumentViewerContext, documentView } from "./documentViewer";
import { deriveTitle, loadConversations, newConversation, saveConversations } from "./storage";
import { formatCurrency } from "./utils";
import "./App.css";

const MIN_PENDING_MS = 550;

const STAGE_TEXT = {
  needs_clarification: "waiting for a few more details",
  needs_details: "confirm the event details",
  awaiting_approval: "plan ready for your approval",
  finalized: "journey complete, documents written",
  negotiation_failed: "stopped: the budget could not close",
  approved: "approved",
};
function stageFor(plan) {
  if (plan.status === "choosing_vendor") {
    return (
      <>
        choosing <b className="network-guide-choice">{choiceShort(plan.choosing_category || "vendor")}</b>
      </>
    );
  }
  return STAGE_TEXT[plan.status] || "";
}

const SIDEBAR_WIDTH_KEY = "gba.sidebarWidth.v1";
const DEFAULT_SIDEBAR_WIDTH = 272;
const SIDEBAR_COLLAPSED_KEY = "gba.sidebarCollapsed.v1";

function loadSidebarCollapsed() {
  try {
    return localStorage.getItem(SIDEBAR_COLLAPSED_KEY) === "1";
  } catch {
    return false;
  }
}

function loadSidebarWidth() {
  try {
    const stored = Number(localStorage.getItem(SIDEBAR_WIDTH_KEY));
    return stored >= 220 && stored <= 440 ? stored : DEFAULT_SIDEBAR_WIDTH;
  } catch {
    return DEFAULT_SIDEBAR_WIDTH;
  }
}

// The station holding the plan while it waits on the user wears the amber ring, as in
// the approved demo: details at Orchestrator, a vendor pick at Logistics, approval at Financial.
const WAITING_AT = { needs_details: "orchestrator", needs_clarification: "orchestrator", choosing_vendor: "logistics", awaiting_approval: "financial" };

export default function App() {
  const [conversations, setConversations] = useState(() => {
    const stored = loadConversations();
    return stored.length ? stored : [newConversation()];
  });
  const [activeId, setActiveId] = useState(() => conversations[0].id);
  // What is in flight, per conversation: a plan being built in one chat must not show its
  // progress card, live station or busy Send button in another. Each handler is created in
  // the render where it was called, so these setters stay bound to the conversation the
  // action started in even if you switch chats while it runs.
  const [loadingByConv, setLoadingByConv] = useState({});
  const [pendingByConv, setPendingByConv] = useState({}); // { reached, active, label } while a turn is in flight
  const loading = Boolean(loadingByConv[activeId]);
  const pending = pendingByConv[activeId] || null;
  const setLoading = (value) => setLoadingByConv((m) => ({ ...m, [activeId]: value }));
  const setPending = (value) => setPendingByConv((m) => ({ ...m, [activeId]: value }));
  const [error, setError] = useState(null);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [sidebarWidth, setSidebarWidth] = useState(loadSidebarWidth);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(loadSidebarCollapsed);
  const [budgetActionBusy, setBudgetActionBusy] = useState(false);
  const scrollRef = useRef(null);

  const reducedMotion = useMemo(
    () => typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches,
    []
  );

  // Batched: a streamed turn updates conversations many times a second, and each save
  // serialises every conversation. Flushed on unload so nothing is lost.
  const latestConversations = useRef(conversations);
  useEffect(() => {
    latestConversations.current = conversations;
    const timer = setTimeout(() => saveConversations(conversations), 400);
    return () => clearTimeout(timer);
  }, [conversations]);
  useEffect(() => {
    const flush = () => saveConversations(latestConversations.current);
    window.addEventListener("beforeunload", flush);
    return () => window.removeEventListener("beforeunload", flush);
  }, []);

  useEffect(() => {
    try {
      localStorage.setItem(SIDEBAR_WIDTH_KEY, String(sidebarWidth));
    } catch {
      // storage unavailable — width just won't survive a reload
    }
  }, [sidebarWidth]);

  useEffect(() => {
    try {
      localStorage.setItem(SIDEBAR_COLLAPSED_KEY, sidebarCollapsed ? "1" : "0");
    } catch {
      // storage unavailable — collapsed state just won't survive a reload
    }
  }, [sidebarCollapsed]);

  useEffect(() => {
    if (scrollRef.current) scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
  }, [conversations, activeId, pending]);

  const active = useMemo(
    () => conversations.find((c) => c.id === activeId) || conversations[0],
    [conversations, activeId]
  );

  const lastPlan = useMemo(() => [...active.messages].reverse().find((m) => m.plan)?.plan, [active]);

  // The last PLAN turn, not literally the last message: questions and their answer
  // cards come after it in the thread, but that plan is still the one you act on.
  const lastAssistantIndex = useMemo(() => {
    for (let i = active.messages.length - 1; i >= 0; i--) {
      if (active.messages[i].plan) return i;
    }
    return -1;
  }, [active]);

  async function waitMinDisplay(startedAt) {
    if (reducedMotion) return;
    const elapsed = Date.now() - startedAt;
    if (elapsed < MIN_PENDING_MS) await new Promise((r) => setTimeout(r, MIN_PENDING_MS - elapsed));
  }

  function patchActive(patch) {
    setConversations((prev) => prev.map((c) => (c.id === active.id ? { ...c, ...patch } : c)));
  }

  function appendMessage(message) {
    setConversations((prev) =>
      prev.map((c) => (c.id === active.id ? { ...c, messages: [...c.messages, message], updatedAt: Date.now() } : c))
    );
  }

  // Updates the latest AGENT turn's plan snapshot in place, for actions that revise
  // the current turn rather than advancing to a new one (budget-suggestion
  // raise/lower, a question/unclear reply from handleSend) — unlike appendMessage,
  // nothing new is added to the thread. Deliberately the last non-user message, not
  // literally the last array entry: handleSend already appended the user's own
  // bubble before this runs, so "the last message" at that point is the question
  // itself, not the assistant turn it needs to attach the reply to.
  function patchLatestPlan(updater) {
    setConversations((prev) =>
      prev.map((c) => {
        if (c.id !== active.id) return c;
        const lastAgentIndex = c.messages.map((m, i) => (m.plan ? i : -1)).filter((i) => i !== -1).pop();
        if (lastAgentIndex === undefined) return c;
        const messages = c.messages.map((m, i) => (i === lastAgentIndex ? { ...m, plan: updater(m.plan) } : m));
        return { ...c, messages };
      })
    );
  }

  // The document side panel: one open document at a time, optionally expanded to the
  // whole window. Switching or starting a conversation closes it.
  const [openDoc, setOpenDoc] = useState(null);
  const [lastDoc, setLastDoc] = useState(null);
  const [docClosing, setDocClosing] = useState(false);
  const [docExpanded, setDocExpanded] = useState(false);
  const closeTimer = useRef(0);
  // A document belongs to the conversation it was opened from: the panel and the reopen
  // tab only show inside that conversation, however the user leaves it (switch, new,
  // delete), so a finished plan's paperwork never appears on a fresh chat.
  const [docOwner, setDocOwner] = useState(null);
  const activeIdRef = useRef(activeId);
  activeIdRef.current = activeId;
  const openDocument = useCallback((doc) => {
    window.clearTimeout(closeTimer.current);
    setDocClosing(false);
    setOpenDoc(doc);
    setLastDoc(doc);
    setDocOwner(activeIdRef.current);
  }, []);
  const { panel: shownDoc, reopen: reopenDoc } = documentView({ owner: docOwner, activeId, openDoc, lastDoc });
  // Hiding slides the panel out first, then unmounts it; the last document stays one click
  // away on the reopen tab.
  const closeDocument = useCallback(() => {
    setDocExpanded(false);
    setDocClosing(true);
    window.clearTimeout(closeTimer.current);
    closeTimer.current = window.setTimeout(() => {
      setOpenDoc(null);
      setDocClosing(false);
    }, reducedMotion ? 0 : 260);
  }, [reducedMotion]);
  // Leaving the conversation forgets its document entirely.
  const forgetDocument = useCallback(() => {
    window.clearTimeout(closeTimer.current);
    setOpenDoc(null);
    setLastDoc(null);
    setDocClosing(false);
    setDocExpanded(false);
  }, []);
  const toggleDocExpanded = useCallback(() => setDocExpanded((v) => !v), []);

  function handleNewConversation() {
    forgetDocument();
    const conv = newConversation();
    setConversations((prev) => [conv, ...prev]);
    setActiveId(conv.id);
    setError(null);
    setSidebarOpen(false);
  }

  function handleSelectConversation(id) {
    if (id !== activeId) forgetDocument();
    setActiveId(id);
    setSidebarOpen(false);
  }

  function handleRenameConversation(id, title) {
    // A manually-renamed title is sticky — deriveTitle() would otherwise overwrite it
    // the next time a plan response comes back for this conversation (see the
    // titleIsCustom guards below).
    setConversations((prev) => prev.map((c) => (c.id === id ? { ...c, title, titleIsCustom: true } : c)));
  }

  function handleDeleteConversation(id) {
    setConversations((prev) => {
      const rest = prev.filter((c) => c.id !== id);
      const next = rest.length ? rest : [newConversation()];
      if (id === activeId) setActiveId(next[0].id);
      return next;
    });
  }

  async function handleSend(text) {
    setError(null);
    appendMessage({ id: crypto.randomUUID(), role: "user", text });

    // Four ways a message can continue a plan: start fresh (no plan yet, or the last
    // one failed to converge), answer a clarifying question (re-enters at
    // Orchestrator so it can re-parse with the fuller picture), steer what's
    // currently on offer (mid-picker — a question, "show me different options", or
    // genuinely unclear), or revise an awaiting-approval plan (the same three-way
    // interpretation, but able to name any category rather than just the current
    // one) — see backend/app/store.py's prepare_picker_message/prepare_revise_message.
    // After a stop (negotiation_failed) the message continues the same plan: the
    // backend re-reads it with everything said before, so a corrected budget does not
    // lose the occasion, guest count or event-detail answers already given.
    const mode = !lastPlan
      ? "fresh"
      : lastPlan.status === "negotiation_failed"
        ? "retry"
      : lastPlan.status === "needs_clarification"
        ? "continue"
        : lastPlan.status === "choosing_vendor"
          ? "picker"
          : lastPlan.status === "awaiting_approval"
            ? "revise"
            : "ask";

    // Placeholder for the moment before the first streamed event arrives — real
    // progress (agents.js's deriveLiveState/deriveChoiceLiveState) takes over from
    // the first onEvent call.
    setPending(
      mode === "fresh"
        ? { reached: [], active: "orchestrator", label: "Orchestrator is parsing your request…" }
        : mode === "continue" || mode === "retry"
          ? { reached: [], active: "orchestrator", label: "Orchestrator is reviewing your answer…" }
          : mode === "ask"
            ? { reached: agentTrail(lastPlan.history), active: null, label: "Looking that up…" }
            : { reached: agentTrail(lastPlan.history), active: "logistics", label: "Logistics is looking into that…" }
    );
    setLoading(true);
    const startedAt = Date.now();

    try {
      // Picker/revise re-enter the same offer_category flow as choose/skip (not an
      // Orchestrator re-parse), so they need deriveChoiceLiveState's phrasing, not
      // deriveLiveState's — using the wrong one would show a misleading "Orchestrator
      // is parsing your request…" for a step Orchestrator isn't even involved in.
      const onEvent = (event) =>
        setPending(mode === "picker" || mode === "revise" ? deriveChoiceLiveState(event) : deriveLiveState(event));
      const result =
        mode === "fresh"
          ? await createRequestStream(text, onEvent)
          : mode === "continue"
            ? await continueClarificationStream(active.requestId, text, onEvent)
          : mode === "retry"
            ? await retryAfterFailureStream(active.requestId, text, onEvent)
            : mode === "picker"
              ? await pickerMessageStream(active.requestId, text, onEvent)
              : mode === "revise"
                ? await reviseMessageStream(active.requestId, text, onEvent)
                : await askQuestion(active.requestId, text);
      await waitMinDisplay(startedAt);

      if (result.answer) {
        // A question: nothing about the plan changed, so the answer gets its own card
        // right under the question instead of growing the plan card.
        appendMessage({ id: crypto.randomUUID(), role: "assistant", answer: result.answer });
      } else if (result.assistant_reply) {
        // Genuinely unclear whether this was a question or a change: ask, don't guess.
        appendMessage({
          id: crypto.randomUUID(),
          role: "assistant",
          answer: { question: text, text: result.assistant_reply, agent: "logistics", source_kind: "help",
            source_label: "Checking what you meant before changing anything", rows: [], actions: [] },
        });
      } else {
        appendMessage({ id: crypto.randomUUID(), role: "assistant", plan: result });
        patchActive({ requestId: result.request_id, ...(active.titleIsCustom ? {} : { title: deriveTitle(result, text) }) });
      }
    } catch (err) {
      setError(err.message || "Something went wrong talking to the backend.");
    } finally {
      setPending(null);
      setLoading(false);
    }
  }

  // Follow-ups offered on an answer card. A suggested message is sent as if typed (so a
  // change still goes through Logistics and Financial); a tab opens in the workspace.
  function handleAnswerAction(action) {
    if (action.kind === "approve") {
      // Offered when the person said the plan is fine; approval is still this click.
      if (lastPlan?.status === "awaiting_approval") handleApprove();
    } else if (action.kind === "message" && action.message) handleSend(action.message);
    else if (action.kind === "change_category" && action.category) handleChangeCategory(action.category);
    else if (action.kind === "open_tab" && action.tab) window.dispatchEvent(new CustomEvent("gba:open-tab", { detail: action.tab }));
  }

  // A stable identity for the memoized answer cards; each click runs the latest handler.
  const answerActionRef = useRef(null);
  useLayoutEffect(() => {
    answerActionRef.current = handleAnswerAction;
  });
  const handleAnswerActionRef = useCallback((action) => answerActionRef.current?.(action), []);

  async function handleApprove() {
    setError(null);
    // Approval is one non-streamed step (Documentation writing the final narrative) —
    // there's no multi-node loop to visualize here, so this stays a static description
    // rather than a fake per-node animation.
    setPending({ reached: ["orchestrator", "logistics", "financial"], active: "documentation", label: "Documentation is compiling the final proposal…" });
    setLoading(true);
    const startedAt = Date.now();

    try {
      const result = await approveRequest(active.requestId);
      await waitMinDisplay(startedAt);
      appendMessage({ id: crypto.randomUUID(), role: "assistant", plan: result });
    } catch (err) {
      setError(err.message || "Could not approve this plan.");
    } finally {
      setPending(null);
      setLoading(false);
    }
  }

  async function handleChooseVendor(category, vendorId, applyToAll = false) {
    setError(null);
    const what = categoryLabel(category).toLowerCase();
    setPending({ reached: agentTrail(lastPlan.history), active: "logistics",
      label: applyToAll ? `Booking the ${what} for every function…` : `Locking in ${what}…` });
    setLoading(true);
    const startedAt = Date.now();

    try {
      const onEvent = (event) => setPending(deriveChoiceLiveState(event));
      const result = await chooseVendorStream(active.requestId, category, vendorId, onEvent, applyToAll);
      await waitMinDisplay(startedAt);
      appendMessage({ id: crypto.randomUUID(), role: "assistant", plan: result });
      patchActive({ requestId: result.request_id, ...(active.titleIsCustom ? {} : { title: deriveTitle(result, active.title) }) });
    } catch (err) {
      setError(err.message || "Could not lock in that choice.");
    } finally {
      setPending(null);
      setLoading(false);
    }
  }

  async function handleSubmitDetails(answers, guestsCsv, functions = null) {
    setError(null);
    setPending({ reached: agentTrail(lastPlan.history), active: "compliance", label: "Compliance is applying your answers…" });
    setLoading(true);
    const startedAt = Date.now();

    try {
      const onEvent = (event) => setPending(deriveChoiceLiveState(event));
      const result = await submitDetailsStream(active.requestId, answers, guestsCsv, onEvent, functions);
      await waitMinDisplay(startedAt);
      appendMessage({ id: crypto.randomUUID(), role: "assistant", plan: result });
    } catch (err) {
      setError(err.message || "Could not save those details.");
    } finally {
      setPending(null);
      setLoading(false);
    }
  }

  async function handleSkipCategory(category) {
    setError(null);
    setPending({ reached: agentTrail(lastPlan.history), active: "logistics", label: `Skipping ${category}…` });
    setLoading(true);
    const startedAt = Date.now();

    try {
      const onEvent = (event) => setPending(deriveChoiceLiveState(event));
      const result = await skipCategoryStream(active.requestId, category, onEvent);
      await waitMinDisplay(startedAt);
      appendMessage({ id: crypto.randomUUID(), role: "assistant", plan: result });
      patchActive({ requestId: result.request_id, ...(active.titleIsCustom ? {} : { title: deriveTitle(result, active.title) }) });
    } catch (err) {
      setError(err.message || "Could not skip that category.");
    } finally {
      setPending(null);
      setLoading(false);
    }
  }

  // The user found an offered vendor has shut down: the backend records it so it is
  // never offered again and re-offers this category without it.
  async function handleReportClosed(vendor) {
    setError(null);
    setPending({ reached: agentTrail(lastPlan.history), active: "logistics", label: `Removing ${vendor.name} and finding another option…` });
    setLoading(true);
    const startedAt = Date.now();

    try {
      const onEvent = (event) => setPending(deriveChoiceLiveState(event));
      const result = await reportClosedStream(active.requestId, vendor.id, onEvent);
      await waitMinDisplay(startedAt);
      appendMessage({ id: crypto.randomUUID(), role: "assistant", plan: result });
    } catch (err) {
      setError(err.message || "Could not remove that vendor.");
    } finally {
      setPending(null);
      setLoading(false);
    }
  }

  async function handleSuggestBudget() {
    setError(null);
    setBudgetActionBusy(true);
    try {
      const result = await suggestBudget(active.requestId);
      patchLatestPlan(() => result);
    } catch (err) {
      setError(err.message || "Could not suggest a budget.");
    } finally {
      setBudgetActionBusy(false);
    }
  }

  async function handleAdjustBudget(direction) {
    setError(null);
    setBudgetActionBusy(true);
    try {
      const result = await adjustBudget(active.requestId, direction);
      patchLatestPlan(() => result);
    } catch (err) {
      setError(err.message || "Could not adjust the estimate.");
    } finally {
      setBudgetActionBusy(false);
    }
  }

  // Confirming a suggestion is just answering the clarifying question with that
  // number — reuses handleSend's existing "continue" path (Orchestrator re-parses
  // the combined request and proceeds normally) rather than a separate flow.
  function handleConfirmBudget() {
    if (lastPlan?.budget_suggestion == null) return;
    handleSend(`My budget is ${formatCurrency(lastPlan.budget_suggestion)}.`);
  }

  // The awaiting-approval screen's per-line-item "Change" button — reopens exactly
  // one category directly, bypassing message classification entirely (there's
  // nothing to guess: the button already knows which category it means). No user
  // bubble is appended for this, same as choosing/skipping a category — it's a
  // click, not a typed message.
  async function handleChangeCategory(category) {
    setError(null);
    setPending({ reached: agentTrail(lastPlan.history), active: "logistics", label: `Reopening ${category}…` });
    setLoading(true);
    const startedAt = Date.now();

    try {
      const onEvent = (event) => setPending(deriveChoiceLiveState(event));
      const result = await changeCategoryStream(active.requestId, category, onEvent);
      await waitMinDisplay(startedAt);
      appendMessage({ id: crypto.randomUUID(), role: "assistant", plan: result });
      patchActive({ requestId: result.request_id, ...(active.titleIsCustom ? {} : { title: deriveTitle(result, active.title) }) });
    } catch (err) {
      setError(err.message || "Could not reopen that category.");
    } finally {
      setPending(null);
      setLoading(false);
    }
  }

  const composerMode = lastPlan?.status;
  const choosingNoun = lastPlan?.choosing_category ? choicePlural(lastPlan.choosing_category) : null;

  // Is the step that needs you (the options, or the Approve button) on screen? The strip
  // only appears when it has scrolled away, so it never repeats what you can already see.
  const [targetVisible, setTargetVisible] = useState(true);
  const waitingKind =
    lastPlan?.status === "choosing_vendor" && lastPlan.category_options?.length
      ? "choose"
      : lastPlan?.status === "awaiting_approval"
        ? "approve"
        : null;
  useEffect(() => {
    if (!waitingKind) return undefined;
    const root = scrollRef.current;
    const target = root?.querySelector("[data-waiting-target]");
    if (!root || !target) return undefined;
    const io = new IntersectionObserver(([entry]) => setTargetVisible(entry.isIntersecting), { root, threshold: 0.15 });
    io.observe(target);
    return () => io.disconnect();
  }, [waitingKind, active.messages.length, lastPlan]);

  function jumpToTarget() {
    const target = scrollRef.current?.querySelector("[data-waiting-target]");
    if (!target) return;
    target.scrollIntoView({ behavior: reducedMotion ? "auto" : "smooth", block: "center" });
    target.classList.remove("is-flash");
    void target.offsetWidth;
    target.classList.add("is-flash");
    window.setTimeout(() => target.classList.remove("is-flash"), 1600);
  }

  const waiting =
    waitingKind && !targetVisible && !pending
      ? waitingKind === "choose"
        ? {
            kind: "choose",
            title: choiceTitle(lastPlan.choosing_category),
            detail: `${lastPlan.category_options.length} options`,
            actionLabel: "Show options",
            onAction: jumpToTarget,
          }
        : {
            kind: "approve",
            title: "Plan ready",
            detail: lastPlan.proposal
              ? `${formatCurrency(lastPlan.proposal.total_cost, lastPlan.task_spec?.currency)} of ${formatCurrency(
                  lastPlan.proposal.budget || lastPlan.task_spec?.budget,
                  lastPlan.task_spec?.currency
                )}`
              : null,
            onAction: handleApprove,
          }
      : null;

  // The network band shows the real pipeline: the streamed live state while a turn is
  // in flight, otherwise where the latest plan has got to.
  const band = useMemo(() => {
    const titled = active.messages.length > 0 && active.title && active.title !== "New event";
    const planLabel = active.requestId ? `Plan GEP-${active.requestId.slice(0, 4).toUpperCase()}` : null;
    if (pending) {
      return { reached: pending.reached || [], active: pending.active || null, failed: false,
        guide: titled ? active.title : null, stage: pending.label, planLabel };
    }
    if (!lastPlan) {
      return { reached: [], active: null, failed: false, guide: null,
        stage: "The network is waiting for your event", planLabel: null };
    }
    return { reached: agentTrail(lastPlan.history), active: WAITING_AT[lastPlan.status] || null, failed: lastPlan.status === "negotiation_failed",
      guide: titled ? active.title : null, stage: stageFor(lastPlan), planLabel };
  }, [pending, lastPlan, active.messages.length, active.title, active.requestId]);

  // Running total under way: what the plan costs so far against the budget.
  const readout =
    lastPlan?.proposal && lastPlan?.task_spec?.budget && ["choosing_vendor", "awaiting_approval", "finalized"].includes(lastPlan.status)
      ? { total: lastPlan.proposal.total_cost || 0, budget: lastPlan.task_spec.budget,
          high: lastPlan.proposal.total_high, currency: lastPlan.task_spec.currency }
      : null;

  // Stable identities for the per-turn callbacks, so memoized past turns don't re-render
  // on every streamed update; each call still runs the latest handler.
  const handlersRef = useRef(null);
  useLayoutEffect(() => {
    handlersRef.current = {
    onApprove: handleApprove,
    onChooseVendor: handleChooseVendor,
    onSkipCategory: handleSkipCategory,
    onReportClosed: handleReportClosed,
    onSuggestBudget: handleSuggestBudget,
    onAdjustBudget: handleAdjustBudget,
    onConfirmBudget: handleConfirmBudget,
    onChangeCategory: handleChangeCategory,
    onPlanUpdate: (next) => patchLatestPlan((prev) => ({ ...prev, ...next })),
    onSubmitDetails: handleSubmitDetails,
    };
  });
  const turnHandlers = useMemo(
    () =>
      Object.fromEntries(
        ["onApprove", "onChooseVendor", "onSkipCategory", "onReportClosed", "onSuggestBudget", "onAdjustBudget", "onConfirmBudget",
         "onChangeCategory", "onPlanUpdate", "onSubmitDetails"].map((name) => [
          name,
          (...args) => handlersRef.current[name](...args),
        ])
      ),
    []
  );

  return (
    <DocumentViewerContext.Provider value={openDocument}>
    <div
      className={`app-shell ${sidebarCollapsed ? "app-shell--rail" : ""}`}
      style={{ "--sidebar-width": `${sidebarWidth}px` }}
    >
      <button
        type="button"
        className="mobile-nav-toggle"
        onClick={() => setSidebarOpen(true)}
        aria-label="Open conversations"
      >
        <span className="mobile-nav-toggle-bars" />
      </button>

      {sidebarOpen && <div className="sidebar-scrim" onClick={() => setSidebarOpen(false)} />}

      <Sidebar
        conversations={conversations}
        activeId={active.id}
        onSelect={handleSelectConversation}
        onNew={handleNewConversation}
        onDelete={handleDeleteConversation}
        onRename={handleRenameConversation}
        open={sidebarOpen}
        onClose={() => setSidebarOpen(false)}
        width={sidebarWidth}
        onResize={setSidebarWidth}
        collapsed={sidebarCollapsed}
        onToggleCollapsed={() => setSidebarCollapsed((v) => !v)}
      />

      <div className={`main-area ${shownDoc ? "has-doc" : ""}`}>
      <div className="chat-column">
        <NetworkBand
          reached={band.reached}
          active={band.active}
          failed={band.failed}
          guide={band.guide}
          stage={band.stage}
          planLabel={band.planLabel}
        />
        <div className="chat-scroll" ref={scrollRef}>
          {active.messages.length === 0 ? (
            <EmptyState onPick={handleSend} />
          ) : (
            <div className="thread">
              {active.messages.map((m, i) =>
                m.role === "user" ? (
                  <MessageUser key={m.id} text={m.text} />
                ) : m.answer ? (
                  <AnswerCard
                    key={m.id}
                    answer={m.answer}
                    canOpenTabs={lastPlan?.status === "finalized"}
                    onAction={handleAnswerActionRef}
                  />
                ) : (
                  <AgentTurn
                    key={m.id}
                    plan={m.plan}
                    {...turnHandlers}
                    approving={loading}
                    choosing={loading}
                    budgetBusy={budgetActionBusy || loading}
                    isLatest={i === lastAssistantIndex}
                  />
                )
              )}
              {pending && <PendingTurn reached={pending.reached} active={pending.active} label={pending.label} />}
            </div>
          )}
          {error && <div className="error-banner">{error}</div>}
        </div>

        {/* The composer floats over the thread; a static porcelain fade (CSS, no blur)
            lets cards pass under it without costing a repaint per scroll frame. */}
        <Composer
          mode={composerMode}
          onSend={handleSend}
          loading={loading}
          readout={readout}
          waiting={waiting}
          choosingNoun={choosingNoun}
        />
      </div>
      {shownDoc && (
        <DocumentPanel
          doc={shownDoc}
          expanded={docExpanded}
          closing={docClosing}
          onToggleExpanded={toggleDocExpanded}
          onClose={closeDocument}
        />
      )}
      {reopenDoc && (
        <button type="button" className="doc-reopen" onClick={() => openDocument(reopenDoc)} title={`Reopen ${reopenDoc.title}`}>
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9"
            strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <path d="M4 5h16a1 1 0 0 1 1 1v12a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1z" />
            <path d="M15 5v14" />
            <path d="M11 10l-2 2 2 2" />
          </svg>
          <span>{reopenDoc.title}</span>
        </button>
      )}
      </div>
    </div>
    </DocumentViewerContext.Provider>
  );
}
