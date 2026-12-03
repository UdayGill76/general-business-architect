// The departure-board line above the message box: what the plan is waiting on you for,
// shown only while that step has scrolled out of view. "Show options" scrolls back to
// the picker; "Approve plan" approves without scrolling.
export default function WaitingStrip({ waiting, busy }) {
  if (!waiting) return null;
  return (
    <div className="waiting-strip" role="status">
      <span className="waiting-dot" aria-hidden="true" />
      <span className="waiting-label">
        <b>{waiting.title}</b>
        {waiting.detail && <span className="num"> · {waiting.detail}</span>}
      </span>
      {waiting.kind === "approve" ? (
        <button type="button" className="btn-approve waiting-btn" onClick={waiting.onAction} disabled={busy}>
          Approve plan
        </button>
      ) : (
        <button type="button" className="ws-btn waiting-btn" onClick={waiting.onAction}>
          {waiting.actionLabel}
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2"
            strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <path d="M12 19V5M5.5 11.5 12 5l6.5 6.5" />
          </svg>
        </button>
      )}
    </div>
  );
}
