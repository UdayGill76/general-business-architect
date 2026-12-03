import { useEffect, useRef, useState } from "react";
import { AGENT_MAP, nextRecipient } from "../agents";
import CountUp from "./reactbits/CountUp";
import WaitingStrip from "./WaitingStrip";

export default function Composer({ mode, onSend, loading, readout, waiting, choosingNoun }) {
  const [text, setText] = useState("");
  const areaRef = useRef(null);
  const formRef = useRef(null);

  // The composer floats over the thread, so the thread needs bottom padding equal to
  // the composer's live height (it grows as you type) — published as --composer-h on
  // the chat column for .chat-scroll to read.
  useEffect(() => {
    const form = formRef.current;
    const column = form?.parentElement;
    if (!form || !column) return undefined;
    const ro = new ResizeObserver(() => column.style.setProperty("--composer-h", `${form.offsetHeight}px`));
    ro.observe(form);
    return () => ro.disconnect();
  }, []);

  const disabled = mode === "needs_details";
  const recipient = disabled ? null : AGENT_MAP[nextRecipient(mode)];

  const placeholder =
    mode === "awaiting_approval"
      ? "Ask, or say what to change"
      : mode === "choosing_vendor"
        ? `Ask about these ${choosingNoun || "options"}`
        : mode === "negotiation_failed"
          ? "Try a larger budget or fewer guests"
          : mode === "needs_details"
            ? "Answer the details above first"
          : mode === "needs_clarification"
            ? "Add just the missing details"
            : "Describe your event";

  function submit(e) {
    e.preventDefault();
    if (!text.trim() || loading || disabled) return;
    onSend(text.trim());
    setText("");
    if (areaRef.current) areaRef.current.style.height = "auto";
  }

  function handleKeyDown(e) {
    if (e.key === "Enter" && !e.shiftKey) {
      submit(e);
    }
  }

  function autoGrow(e) {
    setText(e.target.value);
    e.target.style.height = "auto";
    e.target.style.height = `${Math.min(e.target.scrollHeight, 200)}px`;
  }

  return (
    <form className="composer" onSubmit={submit} ref={formRef}>
      <WaitingStrip waiting={waiting} busy={loading} />
      {readout && <RunningTotal {...readout} />}
      <div className={`composer-glass ${disabled ? "disabled" : ""}`}>
        <div className="composer-box">
          {recipient && (
            <span className="composer-chip" style={{ "--agent-color": recipient.color, "--agent-text-color": recipient.textColor }}>
              {recipient.label}
            </span>
          )}
          <textarea
            ref={areaRef}
            rows={1}
            value={text}
            placeholder={mode === "finalized" ? "Ask anything about this event" : placeholder}
            onChange={autoGrow}
            onKeyDown={handleKeyDown}
            disabled={disabled || loading}
          />
          <button type="submit" className="composer-send" aria-label="Send" disabled={disabled || loading || !text.trim()}>
            {loading ? (
              <span className="spinner" />
            ) : (
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                <path d="M12 19V5M5.5 11.5 12 5l6.5 6.5" />
              </svg>
            )}
          </button>
        </div>
      </div>
    </form>
  );
}

// The live total ticks (React Bits CountUp) as vendors are locked in, measured against
// the budget on a meter; the meter goes red only when the plan is actually over.
function RunningTotal({ total, budget, high, currency = "INR" }) {
  const symbol = currency === "INR" ? "₹" : `${currency} `;
  const share = budget > 0 ? Math.min(1, total / budget) : 0;
  const over = total > budget;
  return (
    <div className={`composer-readout ${over ? "is-over" : ""}`}>
      <span className="composer-readout-label">{over ? "Over budget" : "Running total"}</span>
      <span className="composer-readout-meter" aria-hidden="true">
        <i style={{ transform: `scaleX(${share})` }} />
      </span>
      <span className="composer-readout-figures num">
        <CountUp to={Math.round(total)} prefix={symbol} separator="indian" duration={0.8} trigger="load" />
        <span className="composer-readout-of"> of </span>
        {symbol}
        {Math.round(budget).toLocaleString("en-IN")}
        {high && high > total ? <span className="composer-readout-high"> · up to {symbol}{Math.round(high).toLocaleString("en-IN")}</span> : null}
      </span>
    </div>
  );
}
