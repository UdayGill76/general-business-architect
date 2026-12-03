import { useEffect, useMemo, useRef, useState } from "react";
import { m } from "motion/react";
import { AGENTS, sidebarStatus } from "../agents";
import { formatBudgetShort } from "../storage";
import GlareHover from "./reactbits/GlareHover";

const MIN_WIDTH = 240;
const MAX_WIDTH = 440;

// Two sections, not five: the HITL checkpoint makes "is this waiting on me?" the only
// question worth a section of its own. Plans awaiting approval or stuck on budget sit
// under "Needs you"; everything else is plain recency under "Recent", with its exact
// state carried by the row's status dot.
const NEEDS_YOU = new Set(["waiting", "failed"]);

const STATUS_LABEL = {
  waiting: "Needs approval",
  failed: "Couldn't fit budget",
  progress: "In progress",
  done: "Approved",
  draft: "Draft",
};

const ICONS = {
  plus: <path d="M12 5v14M5 12h14" />,
  search: (
    <>
      <circle cx="11" cy="11" r="6.5" />
      <path d="m16 16 4 4" />
    </>
  ),
  pencil: <path d="M4 20h4L19 9a2.1 2.1 0 0 0-4-4L4 16zM13.5 6.5l4 4" />,
  trash: <path d="M5 7h14M10 7V5h4v2M7 7l1 12h8l1-12" />,
  close: <path d="M6 6l12 12M18 6 6 18" />,
  panel: (
    <>
      <rect x="3.5" y="4.5" width="17" height="15" rx="3" />
      <path d="M9.5 4.5v15" />
    </>
  ),
};

function Icon({ name, size = 16 }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      {ICONS[name]}
    </svg>
  );
}

function relativeTime(ts) {
  if (!ts) return "";
  const mins = Math.round((Date.now() - ts) / 60000);
  if (mins < 1) return "now";
  if (mins < 60) return `${mins}m`;
  const hours = Math.round(mins / 60);
  if (hours < 24) return `${hours}h`;
  const days = Math.round(hours / 24);
  if (days < 7) return `${days}d`;
  return new Date(ts).toLocaleDateString("en-IN", { day: "numeric", month: "short" });
}

// Splits what the old single-line title crammed together ("Wedding · 50 guests · ₹10L")
// into a name plus a quieter facts line — read from the plan's task spec when there is
// one, so a renamed title still gets its guest/budget facts underneath.
function describe(c) {
  const lastPlan = [...c.messages].reverse().find((m) => m.plan)?.plan;
  const spec = lastPlan?.task_spec;
  const tone = sidebarStatus(lastPlan?.status)?.tone || "draft";
  const occasion = spec?.occasion ? spec.occasion.charAt(0).toUpperCase() + spec.occasion.slice(1) : null;
  const facts = spec
    ? [spec.guest_count && `${spec.guest_count} guests`, spec.budget && formatBudgetShort(spec.budget, spec.currency)]
    : [];
  return {
    name: c.titleIsCustom || !occasion ? c.title : occasion,
    facts: facts.filter(Boolean).join(" · ") || "Not started",
    when: relativeTime(c.updatedAt),
    tone,
  };
}

export default function Sidebar({
  conversations,
  activeId,
  onSelect,
  onNew,
  onDelete,
  onRename,
  open = false,
  onClose,
  width,
  onResize,
  collapsed = false,
  onToggleCollapsed,
}) {
  const [editingId, setEditingId] = useState(null);
  const [draft, setDraft] = useState("");
  const [query, setQuery] = useState("");
  const [hoverId, setHoverId] = useState(null);
  // Aceternity's sidebar behavior: collapsed, the pane is a slim rail of status dots;
  // hovering (or tabbing into) it expands it over the thread without reflowing the
  // chat column, and leaving folds it back.
  const [peek, setPeek] = useState(false);
  const compact = collapsed && !peek;
  const draggingRef = useRef(false);
  const listRef = useRef(null);
  const rowRefs = useRef(new Map());

  const sections = useMemo(() => {
    const q = query.trim().toLowerCase();
    const rows = conversations
      .map((c) => ({ c, d: describe(c) }))
      .filter(({ c, d }) => !q || `${c.title} ${d.name} ${d.facts}`.toLowerCase().includes(q))
      .sort((a, b) => (b.c.updatedAt || 0) - (a.c.updatedAt || 0));
    return [
      { key: "needs", label: "Needs you", rows: rows.filter((r) => NEEDS_YOU.has(r.d.tone)) },
      { key: "recent", label: "Recent", rows: rows.filter((r) => !NEEDS_YOU.has(r.d.tone)) },
    ].filter((s) => s.rows.length > 0);
  }, [conversations, query]);

  // The lens: one glass pill that glides to whichever row is hovered or focused and
  // settles back on the open event when the pointer leaves — a single moving
  // highlight instead of every row owning its own hover fill. It's rendered inside the
  // row it marks (Motion shared layout via layoutId), so CSS keeps it pinned to that
  // row through the collapse/peek width animation; Motion only animates the hop
  // between rows. Measuring offsetTop by hand drifted whenever the rows reflowed
  // mid-transition after the measurement was taken.
  const lensId = hoverId ?? activeId;

  useEffect(() => {
    rowRefs.current.get(activeId)?.scrollIntoView({ block: "nearest" });
  }, [activeId]);

  function startEditing(c) {
    setEditingId(c.id);
    setDraft(c.title);
  }

  function commitEdit() {
    const trimmed = draft.trim();
    if (editingId && trimmed) onRename(editingId, trimmed);
    setEditingId(null);
  }

  function handleResizeStart(e) {
    e.preventDefault();
    draggingRef.current = true;
    const startX = e.clientX;
    const startWidth = width;
    document.body.classList.add("sidebar-resizing");

    function onMove(ev) {
      if (!draggingRef.current) return;
      const next = Math.min(MAX_WIDTH, Math.max(MIN_WIDTH, startWidth + (ev.clientX - startX)));
      onResize(next);
    }
    function onUp() {
      draggingRef.current = false;
      document.body.classList.remove("sidebar-resizing");
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
    }
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
  }

  let rowIndex = 0;

  return (
    <aside
      className={`sidebar ${open ? "sidebar--open" : ""} ${collapsed ? "sidebar--rail" : ""} ${peek ? "is-peek" : ""} ${compact ? "is-compact" : ""}`}
      onPointerEnter={() => collapsed && setPeek(true)}
      onPointerLeave={() => setPeek(false)}
      onFocus={() => collapsed && setPeek(true)}
      onBlur={(e) => !e.currentTarget.contains(e.relatedTarget) && setPeek(false)}
    >
      <div className="sidebar-glass">
      <div className="sidebar-header">
        <svg className="brand-orb" width="34" height="34" viewBox="0 0 34 34" aria-hidden="true">
          {/* The interchange mark: five agent lines meeting at one station. */}
          <path d="M2 17h9" stroke="var(--agent-orchestrator)" strokeWidth="4" strokeLinecap="round" />
          <path d="M17 2v9" stroke="var(--agent-compliance)" strokeWidth="4" strokeLinecap="round" />
          <path d="M23 11l6.5-6.5" stroke="var(--agent-logistics)" strokeWidth="4" strokeLinecap="round" />
          <path d="M23 23l6.5 6.5" stroke="var(--agent-financial)" strokeWidth="4" strokeLinecap="round" />
          <path d="M17 23v9" stroke="var(--agent-documentation)" strokeWidth="4" strokeLinecap="round" />
          <circle cx="17" cy="17" r="7" fill="#fff" stroke="var(--text-primary)" strokeWidth="2.5" />
        </svg>
        <div className="brand-text">
          <span className="brand-name">GBA</span>
          <span className="brand-sub">General Business Architect</span>
        </div>
        <button
          type="button"
          className="sidebar-collapse"
          aria-label={collapsed ? "Keep sidebar open" : "Collapse sidebar"}
          aria-pressed={!collapsed}
          title={collapsed ? "Keep open" : "Collapse"}
          onClick={onToggleCollapsed}
        >
          <Icon name="panel" size={17} />
        </button>
        <button type="button" className="sidebar-close" aria-label="Close conversations" onClick={onClose}>
          <Icon name="close" size={18} />
        </button>
      </div>

      {/* React Bits GlareHover: a light streak sweeps across the pill on hover. */}
      <GlareHover
        className="new-event-glare"
        width="100%"
        height="44px"
        borderRadius="999px"
        glareColor="#ffb547"
        glareOpacity={0.55}
        glareSize={45}
        transitionDuration={700}
      >
        <button type="button" className="new-event-btn" onClick={onNew} aria-label="New event">
          <span className="new-event-plus">
            <Icon name="plus" size={14} />
          </span>
          <span className="new-event-label">New event</span>
        </button>
      </GlareHover>

      {conversations.length > 0 && (
        <label className="sidebar-search">
          <Icon name="search" size={15} />
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => e.key === "Escape" && setQuery("")}
            placeholder="Search events"
            aria-label="Search events"
          />
        </label>
      )}

      <nav className="event-list" aria-label="Your events" ref={listRef} onPointerLeave={() => setHoverId(null)}>
        {conversations.length === 0 && (
          <p className="event-empty">Nothing planned yet. Describe an event and it'll collect here.</p>
        )}
        {conversations.length > 0 && sections.length === 0 && (
          <p className="event-empty">No events match “{query.trim()}”.</p>
        )}

        {sections.map((s) => (
          <section key={s.key} className={`event-section event-section--${s.key}`}>
            <h2 className="event-section-label">
              {s.label}
              <span className="event-section-count">{s.rows.length}</span>
            </h2>
            <ul>
              {s.rows.map(({ c, d }) => {
                const isEditing = editingId === c.id;
                const isActive = c.id === activeId;
                const i = rowIndex++;
                return (
                  <li
                    key={c.id}
                    ref={(node) => (node ? rowRefs.current.set(c.id, node) : rowRefs.current.delete(c.id))}
                    className={`event-row tone-${d.tone} ${isActive ? "active" : ""}`}
                    style={{ "--i": Math.min(i, 14) }}
                    onPointerEnter={() => setHoverId(c.id)}
                    onFocus={() => setHoverId(c.id)}
                    onBlur={() => setHoverId(null)}
                  >
                    {c.id === lensId && (
                      <m.span
                        layoutId="event-lens"
                        // Animate only hops to another row — when the row itself
                        // reflows (search hiding, width change) the lens moves with it.
                        layoutDependency={lensId}
                        className={`event-lens ${isActive ? "is-resting" : ""}`}
                        style={{ borderRadius: 16 }}
                        transition={{ type: "spring", stiffness: 520, damping: 42, mass: 0.8 }}
                        aria-hidden="true"
                      />
                    )}
                    <span className="event-dot" title={STATUS_LABEL[d.tone]} />
                    {isEditing ? (
                      <input
                        className="event-rename-input"
                        value={draft}
                        autoFocus
                        onChange={(e) => setDraft(e.target.value)}
                        onBlur={commitEdit}
                        onKeyDown={(e) => {
                          if (e.key === "Enter") commitEdit();
                          if (e.key === "Escape") setEditingId(null);
                        }}
                        aria-label="Event name"
                      />
                    ) : (
                      <>
                        <button
                          type="button"
                          className="event-row-btn"
                          onClick={() => onSelect(c.id)}
                          aria-current={isActive ? "page" : undefined}
                        >
                          <span className="event-name">{d.name}</span>
                          <span className="event-facts">
                            {d.facts}
                            <span className="visually-hidden">, {STATUS_LABEL[d.tone]}</span>
                          </span>
                        </button>
                        <span className="event-when">{d.when}</span>
                        <span className="event-actions">
                          <button
                            type="button"
                            className="event-action"
                            aria-label={`Rename ${d.name}`}
                            title="Rename"
                            onClick={() => startEditing(c)}
                          >
                            <Icon name="pencil" size={14} />
                          </button>
                          <button
                            type="button"
                            className="event-action event-action--danger"
                            aria-label={`Delete ${d.name}`}
                            title="Delete"
                            onClick={() => onDelete(c.id)}
                          >
                            <Icon name="trash" size={14} />
                          </button>
                        </span>
                      </>
                    )}
                  </li>
                );
              })}
            </ul>
          </section>
        ))}
      </nav>

      {/* The four-agent pipeline as a tiny legend, in the same identity hues every
          agent carries elsewhere — the Logistics ⇄ Financial loop drawn as a double
          link, since that negotiation is the product's differentiator. */}
      <div className="sidebar-footer">
        <div className="agent-legend" role="img" aria-label={AGENTS.map((a) => a.label).join(", ")}>
          {AGENTS.map((a, i) => (
            <span key={a.id} className="agent-legend-step">
              {i > 0 && <span className={`agent-legend-link ${i === 2 ? "is-loop" : ""}`} />}
              <span className="agent-legend-dot" style={{ "--dot": a.color }} title={a.label} />
            </span>
          ))}
        </div>
        <span className="agent-legend-caption">Totals checked by arithmetic, not AI</span>
      </div>

      </div>

      {!collapsed && (
        <div
          className="sidebar-resize-handle"
          onPointerDown={handleResizeStart}
          role="separator"
          aria-orientation="vertical"
          aria-label="Resize conversation list"
        />
      )}
    </aside>
  );
}
