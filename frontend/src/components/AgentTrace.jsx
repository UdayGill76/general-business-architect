import { useId, useRef, useState } from "react";
import { AGENT_MAP } from "../agents";

// Orchestrator (parsing the request) and the user (replying/rejecting) aren't part
// of the Logistics<->Financial negotiation loop itself — only they get listed here,
// so "Negotiated N of M rounds" and the trace under it only ever describe real
// negotiation activity. A plan that never got that far (e.g. still needs
// clarification) has no such events and this renders nothing at all.
//
// The disclosure is the standard animated-accordion pattern: the panel is always
// mounted and its height animates via grid-template-rows 0fr → 1fr (so it opens to
// the content's real height, and can animate *closed* too — a conditional render
// can't), the chevron rotates on a shorter beat, and rows stagger in ~35ms apart.
export default function AgentTrace({ history, round, maxRounds, defaultOpen = false }) {
  const [open, setOpen] = useState(defaultOpen);
  const panelId = useId();
  const panelRef = useRef(null);

  // Opening a trace near the bottom of the thread would unfold it under the floating
  // composer — once the height animation settles, bring it into view (the scroller's
  // scroll-padding-bottom keeps it clear of the composer).
  function toggle() {
    const opening = !open;
    setOpen(opening);
    if (opening) {
      setTimeout(() => panelRef.current?.scrollIntoView({ block: "nearest", behavior: "smooth" }), 340);
    }
  }
  const negotiationEvents = (history || []).filter((e) => e.actor === "logistics" || e.actor === "financial");
  if (!negotiationEvents.length) return null;

  return (
    <div className={`agent-trace ${open ? "is-open" : ""}`}>
      <button
        type="button"
        className="agent-trace-toggle"
        aria-expanded={open}
        aria-controls={panelId}
        onClick={toggle}
      >
        <span className="agent-trace-chevron" aria-hidden="true">
          <svg viewBox="0 0 16 16" width="12" height="12">
            <path d="m6 3.5 4.5 4.5L6 12.5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        </span>
        <span>
          {round > 0
            ? `Negotiated ${round} of ${maxRounds} round${maxRounds === 1 ? "" : "s"}`
            : "What Logistics did"}
        </span>
        <span className="agent-trace-count">{negotiationEvents.length} steps</span>
      </button>
      <div className="agent-trace-panel" id={panelId} inert={!open} ref={panelRef}>
        <div className="agent-trace-clip">
          <ol className="agent-trace-list">
            {negotiationEvents.map((event, i) => {
              const agent = AGENT_MAP[event.actor];
              return (
                <li
                  key={i}
                  style={{
                    "--i": Math.min(i, 12),
                    ...(agent ? { "--agent-color": agent.color, "--agent-text-color": agent.textColor } : null),
                  }}
                >
                  <span className="trace-round">R{event.round}</span>
                  <span className={`trace-actor ${agent ? "trace-actor--agent" : ""}`}>{agent?.label || "You"}</span>
                  <span className="trace-message">{event.message}</span>
                </li>
              );
            })}
          </ol>
        </div>
      </div>
    </div>
  );
}
