import { memo, useState } from "react";
import { AGENT_MAP } from "../agents";
import { recalculate } from "../api";

// One answer to a question typed in the chat, in its own card right under the question.
// The header says which agent answered and where the answer came from (the plan, a
// vendor's own page, a GBA estimate, the permit rules, general guidance); estimates show
// their assumptions, which the reader can change to recompute (plain arithmetic on the
// server, no AI). Follow-ups go through the normal flow: they never edit the plan directly.

function ExternalIcon() {
  return (
    <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M7 17 17 7M8 7h9v9" />
    </svg>
  );
}

function Assumptions({ answer, onResult }) {
  const [values, setValues] = useState(() => Object.fromEntries(answer.assumptions.map((a) => [a.key, a.value])));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const changed = answer.assumptions.some((a) => Number(values[a.key]) !== a.value);

  async function apply(e) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      onResult(await recalculate(answer.calculator, values, answer.question));
    } catch (err) {
      setError(err.message || "Could not recalculate.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="answer-assumptions" onSubmit={apply}>
      <p className="answer-assumptions-title">Assumptions</p>
      <div className="answer-assumptions-grid">
        {answer.assumptions.map((a) => (
          <label key={a.key} className="answer-assumption">
            <span>{a.label}</span>
            <span className="answer-assumption-input">
              <input
                type="number"
                inputMode="decimal"
                min={a.min}
                max={a.max}
                step={a.step}
                value={values[a.key]}
                onChange={(e) => setValues((v) => ({ ...v, [a.key]: e.target.value }))}
              />
              {a.unit && <small>{a.unit}</small>}
            </span>
          </label>
        ))}
      </div>
      <div className="answer-assumptions-foot">
        <button type="submit" className="ws-btn" disabled={busy || !changed}>
          {busy ? "Recalculating…" : "Recalculate"}
        </button>
        <span className="ws-faint">Rules of thumb, not measurements. Adjust them to your crowd.</span>
      </div>
      {error && <p className="ws-error">{error}</p>}
    </form>
  );
}

function AnswerCard({ answer: initial, canOpenTabs, onAction }) {
  const [answer, setAnswer] = useState(initial);
  const agent = AGENT_MAP[answer.agent] || AGENT_MAP.orchestrator;
  const actions = (answer.actions || []).filter((a) => a.kind !== "open_tab" || canOpenTabs);
  const guidance = answer.source_kind === "guidance";

  return (
    <div className="message-row assistant">
      <article className="answer-card" style={{ "--answer-line": `var(--agent-${agent.id})` }}>
        <header className="answer-head">
          <i className="answer-line" aria-hidden="true" />
          <span className="answer-agent">{agent.label}</span>
          <span className={`answer-source ${guidance ? "is-guidance" : ""}`}>
            {answer.source_label}
            {answer.source_url && (
              <>
                {" · "}
                <a href={answer.source_url} target="_blank" rel="noreferrer">
                  page <ExternalIcon />
                </a>
              </>
            )}
            {answer.checked_on && <span className="answer-checked"> · checked {answer.checked_on}</span>}
          </span>
        </header>

        <p className="answer-text">{answer.text}</p>

        {answer.rows?.length > 0 && (
          <dl className="answer-rows">
            {answer.rows.map((row, i) => (
              <div key={`${row.label}-${i}`} className="answer-row">
                <dt>{row.label}</dt>
                <dd>
                  <span className={/^[₹d][d,.₹ –-]*(sS+)?$/.test(row.value) ? "num" : ""}>{row.value}</span>
                  {row.note && <small>{row.note}</small>}
                </dd>
              </div>
            ))}
          </dl>
        )}

        {answer.calculator && answer.assumptions?.length > 0 && (
          <Assumptions key={answer.calculator} answer={answer} onResult={(next) => setAnswer({ ...answer, ...next })} />
        )}

        {actions.length > 0 && (
          <div className="answer-actions">
            {actions.map((a) => (
              <button key={a.label} type="button" className={a.kind === "approve" ? "btn-approve" : "ws-btn"} onClick={() => onAction?.(a)}>
                {a.label}
              </button>
            ))}
          </div>
        )}
      </article>
    </div>
  );
}

export default memo(AnswerCard);
