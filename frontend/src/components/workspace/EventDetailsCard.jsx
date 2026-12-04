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

// Suggested functions per kind of event (backend app/planning/templates.py EventKind).
// Each one gets its own venue, food and decor stops; a photographer is booked once.
const FUNCTION_PRESETS = {
  wedding: ["Haldi", "Mehendi", "Sangeet", "Wedding", "Reception"],
  conference: ["Day 1", "Day 2", "Gala dinner"],
  college_fest: ["Day 1", "Day 2", "Day 3"],
  religious: ["Path", "Bhandara"],
};
const MAX_FUNCTIONS = 8;

const titleCase = (t) => (t || "").replace(/\b\w/g, (c) => c.toUpperCase());

function FunctionsEditor({ rows, setRows, kind, guests, disabled }) {
  const presets = FUNCTION_PRESETS[kind] || [];
  const has = (name) => rows.some((r) => r.name.trim().toLowerCase() === name.toLowerCase());
  const full = rows.length >= MAX_FUNCTIONS;
  const update = (i, field, value) => setRows((rs) => rs.map((r, j) => (j === i ? { ...r, [field]: value } : r)));
  const add = (name) => setRows((rs) => [...rs, { name, date: "", guest_count: guests || "", at_home: false }]);
  const nextDay = () => {
    let n = rows.length + 1;
    while (has(`Day ${n}`)) n += 1;
    return `Day ${n}`;
  };
  return (
    <fieldset className="details-question details-functions" disabled={disabled}>
      <legend>Functions</legend>
      <p className="ws-faint">
        One function is the usual. Add more for a multi-day event: each gets its own venue, food and decor at its own
        guest count, and the photographer is booked once for every day.
      </p>
      <ol className="fn-rows">
        {rows.map((r, i) => {
          const problem = r.date ? eventDateProblem(r.date) : null;
          return (
            <li key={i} className="fn-row">
              <input
                className="fn-name"
                value={r.name}
                onChange={(e) => update(i, "name", e.target.value)}
                maxLength={40}
                aria-label={`Function ${i + 1} name`}
                aria-invalid={!r.name.trim()}
              />
              <input
                type="date"
                className="details-date"
                value={r.date}
                onChange={(e) => update(i, "date", e.target.value)}
                min={eventDateBounds().min}
                max={eventDateBounds().max}
                aria-label={`${r.name || "Function"} date`}
                aria-invalid={Boolean(problem)}
              />
              <label className="fn-guests">
                <input
                  type="number"
                  min={1}
                  max={100000}
                  value={r.guest_count}
                  onChange={(e) => update(i, "guest_count", e.target.value === "" ? "" : Number(e.target.value))}
                  aria-label={`${r.name || "Function"} guests`}
                />
                <span>guests</span>
              </label>
              <button
                type="button"
                className={`seg-btn ${r.at_home ? "is-on" : ""}`}
                aria-pressed={r.at_home}
                onClick={() => update(i, "at_home", !r.at_home)}
                title="Held at home: no venue is booked for it"
              >
                At home
              </button>
              {rows.length > 1 && (
                <button type="button" className="fn-remove" onClick={() => setRows((rs) => rs.filter((_, j) => j !== i))}
                  aria-label={`Remove ${r.name || "function"}`}>
                  ×
                </button>
              )}
              {problem && <span className="details-date-error" role="alert">{problem}</span>}
            </li>
          );
        })}
      </ol>
      <div className="seg seg--wrap" role="group" aria-label="Add a function">
        {presets.filter((p) => !has(p)).map((p) => (
          <button key={p} type="button" className="seg-btn" onClick={() => add(p)} disabled={full}>
            + {p}
          </button>
        ))}
        <button type="button" className="seg-btn" onClick={() => add(presets.length ? "" : nextDay())} disabled={full}>
          + {presets.length ? "Other function" : "Another day"}
        </button>
      </div>
    </fieldset>
  );
}

// What the backend receives: only when there are several functions, in date order when
// every one is dated. One function sends nothing, so the plan stays as it was.
export function functionsPayload(rows) {
  if (rows.length < 2) return null;
  const out = rows.map((r) => ({
    name: r.name.trim(),
    ...(r.date ? { date: r.date } : {}),
    ...(r.guest_count ? { guest_count: Number(r.guest_count) } : {}),
    ...(r.at_home ? { venue_type: "residence" } : {}),
  }));
  return out.every((f) => f.date) ? [...out].sort((a, b) => a.date.localeCompare(b.date)) : out;
}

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
  const spec = plan.task_spec || {};
  const first = spec.functions?.[0];
  const [rows, setRows] = useState(() => [{
    name: titleCase(first?.name || spec.occasion || "Event"),
    date: first?.date || spec.date || "",
    guest_count: first?.guest_count || spec.guest_count || "",
    at_home: (first?.venue_type || spec.venue_type) === "residence",
  }]);
  const missingChoice = questions.some((q) => q.kind === "choice" && !answers[q.fact]);
  const dateProblem = questions.some((q) => q.kind === "date") ? eventDateProblem(answers.date) : null;
  const functionsProblem = rows.length > 1 && rows.some((r) => !r.name.trim() || (r.date && eventDateProblem(r.date)));
  const blocked = missingChoice || Boolean(dateProblem) || functionsProblem;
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
          onSubmit(payload, csv, functionsPayload(rows));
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

      <FunctionsEditor rows={rows} setRows={setRows} kind={spec.event_kind} guests={spec.guest_count} disabled={!active} />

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
          {functionsProblem && <span className="ws-faint">Give every function a name and a date that isn't past.</span>}
        </div>
      )}
    </form>
  );
}
