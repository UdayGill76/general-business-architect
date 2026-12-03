import { useState } from "react";
import { getGuestSampleUrl, getGuestTemplateUrl } from "../../api";
import { eventDateBounds, eventDateProblem } from "../../utils";
import "./workspace.css";

const CHOICE_LABELS = {
  hindu: "Hindu Marriage Act",
  special: "Special Marriage Act",
  anand: "Anand Marriage Act",
  other: "Other / not sure yet",
  dj: "DJ",
  live_band: "Live band",
  recorded: "Music system",
  hotel: "Hotel",
  banquet_hall: "Banquet hall",
  farmhouse: "Farmhouse",
  residence: "Home",
  open_ground: "Open ground",
  community_centre: "Community centre",
};

function initialAnswers(questions) {
  const answers = {};
  for (const q of questions) {
    if (q.kind === "boolean") answers[q.fact] = false;
    if (q.kind === "multi") answers[q.fact] = [];
  }
  return answers;
}

export default function EventDetailsCard({ plan, onSubmit, busy, active }) {
  const questions = plan.compliance_report?.questions || [];
  const [answers, setAnswers] = useState(() => initialAnswers(questions));
  const [csv, setCsv] = useState("");
  const [fileName, setFileName] = useState("");
  const missingChoice = questions.some((q) => q.kind === "choice" && !answers[q.fact]);
  const dateProblem = questions.some((q) => q.kind === "date") ? eventDateProblem(answers.date) : null;
  const blocked = missingChoice || Boolean(dateProblem);
  const isWedding = plan.task_spec?.event_type === "wedding";

  function set(fact, value) {
    setAnswers((a) => ({ ...a, [fact]: value }));
  }

  function toggle(fact, choice) {
    setAnswers((a) => {
      const current = a[fact] || [];
      return { ...a, [fact]: current.includes(choice) ? current.filter((c) => c !== choice) : [...current, choice] };
    });
  }

  async function readFile(event) {
    const file = event.target.files?.[0];
    if (!file) return;
    setFileName(file.name);
    setCsv(await file.text());
  }

  return (
    <form
      className="details-card"
      onSubmit={(e) => {
        e.preventDefault();
        if (!blocked && active) {
          const payload = Object.fromEntries(Object.entries(answers).filter(([, v]) => v !== "" && v !== undefined));
          onSubmit(payload, csv);
        }
      }}
    >
      <div>
        <p className="details-title">A few details before we plan</p>
        <p className="ws-faint">
          These decide which permits apply and what must be set aside in the budget. You can change your mind later by
          starting a new event.
        </p>
      </div>

      <div className="details-questions">
        {questions.map((q) => (
          <fieldset key={q.fact} className="details-question" disabled={!active}>
            <legend>{q.question}</legend>
            {q.kind === "boolean" && (
              <div className="seg" role="radiogroup" aria-label={q.question}>
                {[true, false].map((value) => (
                  <button
                    key={String(value)}
                    type="button"
                    role="radio"
                    aria-checked={answers[q.fact] === value}
                    className={`seg-btn ${answers[q.fact] === value ? "is-on" : ""}`}
                    onClick={() => set(q.fact, value)}
                  >
                    {value ? "Yes" : "No"}
                  </button>
                ))}
              </div>
            )}
            {q.kind === "choice" && (
              <div className="seg seg--wrap" role="radiogroup" aria-label={q.question}>
                {q.choices.map((c) => (
                  <button
                    key={c}
                    type="button"
                    role="radio"
                    aria-checked={answers[q.fact] === c}
                    className={`seg-btn ${answers[q.fact] === c ? "is-on" : ""}`}
                    onClick={() => set(q.fact, c)}
                  >
                    {CHOICE_LABELS[c] || c}
                  </button>
                ))}
              </div>
            )}
            {q.kind === "date" && (
              <div className="seg seg--wrap">
                <input
                  type="date"
                  className="details-date"
                  value={answers[q.fact] || ""}
                  onChange={(e) => set(q.fact, e.target.value)}
                  min={eventDateBounds().min}
                  max={eventDateBounds().max}
                  aria-label={q.question}
                  aria-invalid={Boolean(dateProblem)}
                />
                {dateProblem ? (
                  <span className="details-date-error" role="alert">{dateProblem}</span>
                ) : (
                  <span className="ws-faint">Optional now; it dates the roadmap, permit deadlines and the invitation.</span>
                )}
              </div>
            )}
            {q.kind === "multi" && (
              <div className="seg seg--wrap" role="group" aria-label={q.question}>
                {q.choices.map((c) => (
                  <button
                    key={c}
                    type="button"
                    aria-pressed={(answers[q.fact] || []).includes(c)}
                    className={`seg-btn ${(answers[q.fact] || []).includes(c) ? "is-on" : ""}`}
                    onClick={() => toggle(q.fact, c)}
                  >
                    {CHOICE_LABELS[c] || c}
                  </button>
                ))}
                <span className="ws-faint">Leave all off for no amplified music.</span>
              </div>
            )}
          </fieldset>
        ))}
      </div>

      <fieldset className="details-question" disabled={!active}>
        <legend>Guest list (optional)</legend>
        <p className="ws-faint">
          Upload it now so {isWedding ? "mithai, gifts and return gifts are" : "gifts are"} counted in the budget. You can
          also add it after the plan is approved, for invitations and documents only.{" "}
          <a href={getGuestTemplateUrl()} target="_blank" rel="noreferrer">
            View the CSV template
          </a>{" "}
          ·{" "}
          <a href={getGuestSampleUrl()} target="_blank" rel="noreferrer">
            Open a sample guest list
          </a>
        </p>
        <label className="details-file">
          <input type="file" accept=".csv,text/csv" onChange={readFile} />
          <span>{fileName || "Choose a CSV file"}</span>
        </label>
      </fieldset>

      {active && (
        <div className="ws-actions">
          <button type="submit" className="btn-approve" disabled={busy || blocked}>
            {busy ? "Planning…" : "Continue planning"}
          </button>
          {missingChoice && <span className="ws-faint">Choose an option for each question above.</span>}
        </div>
      )}
    </form>
  );
}
