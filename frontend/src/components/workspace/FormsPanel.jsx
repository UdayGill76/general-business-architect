import { useEffect, useState } from "react";
import { deleteProfile, documentUrl, getDocumentRequirements, getRequest, saveProfile } from "../../api";
import { panelClick, useDocumentViewer } from "../../documentViewer";

const CHOICE_LABEL = {
  unmarried: "Unmarried",
  widower: "Widower",
  widow: "Widow",
  divorcee: "Divorcee",
  voter_id: "Voter ID",
  driving_licence: "Driving licence",
  passport: "Passport",
  pan: "PAN",
};

export default function FormsPanel({ plan, onPlanUpdate }) {
  const openDocument = useDocumentViewer();
  const [req, setReq] = useState(null);
  const [values, setValues] = useState({});
  const [error, setError] = useState(null);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    let live = true;
    getDocumentRequirements(plan.request_id)
      .then((r) => live && setReq(r))
      .catch((err) => live && setError(err.message));
    return () => {
      live = false;
    };
  }, [plan.request_id, plan.compliance_report]);

  async function submit(event) {
    event.preventDefault();
    setError(null);
    setSaving(true);
    try {
      setReq(await saveProfile(plan.request_id, values));
      setValues({});
      setSaved(true);
      if (onPlanUpdate) onPlanUpdate(await getRequest(plan.request_id));
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  }

  async function forget() {
    setError(null);
    try {
      await deleteProfile(plan.request_id);
      setReq(await getDocumentRequirements(plan.request_id));
      setSaved(false);
      if (onPlanUpdate) onPlanUpdate(await getRequest(plan.request_id));
    } catch (err) {
      setError(err.message);
    }
  }

  if (error && !req) return <p className="ws-error">{error}</p>;
  if (!req) return <p className="ws-empty">Checking which forms apply…</p>;

  const stored = Object.entries(req.profile);

  return (
    <div className="ws-stack">
      <p className="ws-notice">{req.notice}</p>
      <p className="ws-meta">
        GEP fills these on your computer only. Your details are encrypted at rest, never sent to the AI model, and deleted
        {req.delete_after ? ` on ${req.delete_after}` : " 30 days after the event"} or whenever you choose.
      </p>

      <p className="ws-faint">
        GEP prints your answers directly onto the official government form, ready to print and sign. A companion sheet
        lists the same answers line by line as a backup. Both also appear under Documents → Permit pack.
      </p>
      {req.forms.length > 0 ? (
        <ul className="ws-list">
          {req.forms.map((f) => (
            <li key={f.form_id} className="ws-item ws-item--flat">
              <span className={`ws-pill ws-pill--${f.missing.length ? "pending" : "exempt"}`}>
                {f.missing.length ? `${f.missing.length} details missing` : "Ready"}
              </span>
              <span className="ws-item-title">
                {f.title}
                <span className="ws-faint"> · for {f.permit}</span>
              </span>
              <a href={f.official_url} target="_blank" rel="noreferrer" className="ws-item-fee">
                Blank official form
              </a>
              {f.files?.length > 0 && (
                <span className="ws-form-files">
                  {f.files.map((file) => (
                    <a
                      key={file.open}
                      href={documentUrl(plan.request_id, file.open)}
                      onClick={panelClick(openDocument, {
                        url: documentUrl(plan.request_id, file.open),
                        name: file.open,
                        title: file.title,
                      })}
                      className={file.open.includes("/official_") ? "btn-approve ws-link-button" : "ws-btn ws-link-button"}
                    >
                      {file.open.includes("/official_") ? "Open filled official form" : "Companion sheet"}
                      {file.title.match(/\(([^)]*)\)$/) ? ` (${file.title.match(/\(([^)]*)\)$/)[1]})` : ""}
                    </a>
                  ))}
                </span>
              )}
            </li>
          ))}
        </ul>
      ) : (
        // Only Delhi marriage registration has fillable official forms in the registry so far;
        // say so, so an empty tab on any other plan doesn't read as broken.
        <div className="ws-card">
          <p className="ws-callout-title">No fillable form for this plan</p>
          <p className="ws-faint">
            GEP can fill official forms for marriage registration in Delhi (Hindu Marriage Act and Special Marriage
            Act). This plan's permits are listed in the Permits tab, and the details each application asks for are in
            Documents → Permit pack.
          </p>
        </div>
      )}

      {req.questions.length > 0 && (
        <form className="ws-card" onSubmit={submit}>
          <p className="ws-callout-title">Details the forms need</p>
          <p className="ws-faint">Only what the applicable forms ask for. Leave anything you don't have yet.</p>
          <div className="ws-grid">
            {req.questions.map((q) => (
              <label key={q.path} className="ws-field">
                <span>{q.label}</span>
                {q.kind === "choice" ? (
                  <select value={values[q.path] || ""} onChange={(e) => setValues({ ...values, [q.path]: e.target.value })}>
                    <option value="">Choose…</option>
                    {q.choices.map((c) => (
                      <option key={c} value={c}>
                        {CHOICE_LABEL[c] || c}
                      </option>
                    ))}
                  </select>
                ) : (
                  <input
                    type={q.kind === "date" ? "date" : "text"}
                    autoComplete="off"
                    value={values[q.path] || ""}
                    onChange={(e) => setValues({ ...values, [q.path]: e.target.value })}
                  />
                )}
              </label>
            ))}
          </div>
          <div className="ws-actions">
            <button type="submit" className="btn-approve" disabled={saving || !Object.values(values).some((v) => v)}>
              {saving ? "Saving…" : "Save details"}
            </button>
            {saved && (
              <span className="ws-faint">Saved. Open the filled forms above, or find them under Documents → Permit pack.</span>
            )}
          </div>
        </form>
      )}

      {stored.length > 0 && (
        <details className="ws-card">
          <summary className="ws-callout-title">Stored details ({stored.length}, masked)</summary>
          <dl className="ws-facts">
            {stored.map(([path, value]) => (
              <div key={path} className="ws-fact-row">
                <dt>{path}</dt>
                <dd>{value}</dd>
              </div>
            ))}
          </dl>
          <button type="button" className="ws-btn ws-btn--danger" onClick={forget}>
            Delete my details and generated files
          </button>
        </details>
      )}
      {error && <p className="ws-error">{error}</p>}
    </div>
  );
}
