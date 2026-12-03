import { useState } from "react";
import { getGuestSampleUrl, getGuestTemplateUrl, putGiftPlan, uploadGuestCsv } from "../../api";
import { formatCurrency } from "../../utils";

const FUNDERS = [
  { id: "bride_family", label: "Bride's family" },
  { id: "groom_family", label: "Groom's family" },
  { id: "shared", label: "Shared" },
  { id: "host", label: "Host" },
];
const FUNDER_LABEL = Object.fromEntries(FUNDERS.map((f) => [f.id, f.label]));
const EDITABLE = ["choosing_vendor", "awaiting_approval", "negotiation_failed", "finalized"];

export default function GuestsPanel({ plan, onPlanUpdate, busy }) {
  const [csv, setCsv] = useState("");
  const [fileName, setFileName] = useState("");
  const [error, setError] = useState(null);
  const [saving, setSaving] = useState(false);
  const [shagun, setShagun] = useState({ recipient: "", amount: "", funded_by: "bride_family" });
  const currency = plan.task_spec?.currency || "INR";
  const editable = EDITABLE.includes(plan.status);
  const budgetLocked = plan.status === "finalized";
  const guests = plan.guests || [];
  const giftPlan = plan.gift_plan;
  const giftLines = (plan.proposal?.line_items || []).filter((li) => li.kind === "gifting");
  const people = guests.reduce((n, h) => n + h.members, 0);

  async function run(action) {
    setError(null);
    setSaving(true);
    try {
      onPlanUpdate(await action());
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  }

  async function readFile(event) {
    const file = event.target.files?.[0];
    if (!file) return;
    setFileName(file.name);
    setCsv(await file.text());
  }

  function updateUnitCost(key, value) {
    const amount = Number(value);
    if (!giftPlan || Number.isNaN(amount) || amount < 0) return;
    const catalog = { ...giftPlan.catalog, [key]: { ...giftPlan.catalog[key], unit_cost: amount, estimate: false } };
    run(() => putGiftPlan(plan.request_id, { ...giftPlan, catalog }));
  }

  function addShagun(event) {
    event.preventDefault();
    const amount = Number(shagun.amount);
    if (!giftPlan || !shagun.recipient.trim() || !(amount > 0)) return;
    const entry = { recipient: shagun.recipient.trim(), amount, funded_by: shagun.funded_by };
    run(() => putGiftPlan(plan.request_id, { ...giftPlan, shagun: [...giftPlan.shagun, entry] }));
    setShagun({ ...shagun, recipient: "", amount: "" });
  }

  function removeShagun(index) {
    run(() => putGiftPlan(plan.request_id, { ...giftPlan, shagun: giftPlan.shagun.filter((_, i) => i !== index) }));
  }

  return (
    <div className="ws-stack">
      {guests.length > 0 && (
        <div className="ws-summary">
          <div>
            <span className="ws-stat">{guests.length}</span>
            <span className="ws-faint">households</span>
          </div>
          <div>
            <span className="ws-stat">{people}</span>
            <span className="ws-faint">people</span>
          </div>
          <div>
            <span className="ws-stat">{guests.filter((h) => h.invite_mode === "in_person").length}</span>
            <span className="ws-faint">in-person invites</span>
          </div>
          <div>
            <span className="ws-stat">{guests.filter((h) => h.out_of_town).length}</span>
            <span className="ws-faint">out of town</span>
          </div>
        </div>
      )}
      {guests.length > 0 && people !== plan.task_spec?.guest_count && (
        <p className="ws-faint">
          The guest list has {people} people; the plan was priced for {plan.task_spec.guest_count}. Per-guest vendor
          costs may need re-quoting.
        </p>
      )}

      {editable ? (
        <div className="ws-card">
          <p className="ws-callout-title">{guests.length ? "Replace the guest list" : "Add your guest list"}</p>
          <p className="ws-faint">
            One row per household: tier (T1 eldest/deity to T4 colleagues), side, functions invited to, in-person or
            digital invite, dietary counts, point person and out-of-town status.{" "}
            <a href={getGuestTemplateUrl()} target="_blank" rel="noreferrer">
              View the CSV template
            </a>{" "}
            ·{" "}
            <a href={getGuestSampleUrl()} target="_blank" rel="noreferrer">
              Open a sample guest list
            </a>
            {budgetLocked && " The plan is approved, so the guest list is used for invitations and documents; gift costs are not added to the approved budget."}
          </p>
          <label className="details-file">
            <input type="file" accept=".csv,text/csv" onChange={readFile} aria-label="Upload guest list CSV" />
            <span>{fileName || "Choose a CSV file"}</span>
          </label>
          <textarea
            className="ws-textarea"
            rows={5}
            value={csv}
            onChange={(e) => setCsv(e.target.value)}
            placeholder="…or paste CSV here"
            aria-label="Guest list CSV"
          />
          <div className="ws-actions">
            <button
              type="button"
              className="btn-approve"
              disabled={!csv.trim() || saving || busy}
              onClick={() => run(() => uploadGuestCsv(plan.request_id, csv))}
            >
              {saving ? "Saving…" : "Save guest list"}
            </button>
            {!budgetLocked && (
              <span className="ws-faint">Gift, mithai and shagun costs are added to the budget and never negotiated away.</span>
            )}
          </div>
        </div>
      ) : null}

      {giftLines.length > 0 && (
        <div className="ws-card">
          <p className="ws-callout-title">Gifts, mithai and shagun in the budget</p>
          <table className="ws-table">
            <tbody>
              {giftLines.map((li) => (
                <tr key={li.label}>
                  <td>{li.label}</td>
                  <td className="num">{li.quantity > 1 ? `${li.quantity} × ${formatCurrency(li.unit_cost, currency)}` : ""}</td>
                  <td className="num">{formatCurrency(li.subtotal, currency)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {giftPlan && editable && !budgetLocked && (
        <div className="ws-card">
          <p className="ws-callout-title">Unit prices</p>
          <p className="ws-faint">Prices marked "estimate" are GBA's placeholders. Replace them with your shop's quotes.</p>
          <div className="ws-grid">
            {Object.values(giftPlan.catalog).map((item) => (
              <label key={item.key} className="ws-field">
                <span>
                  {item.label} {item.estimate ? <em className="ws-faint">(estimate)</em> : null}
                  <span className="ws-faint"> per {item.per === "attendee" ? "guest" : "household"}</span>
                </span>
                <input
                  type="number"
                  min="0"
                  defaultValue={item.unit_cost}
                  onBlur={(e) => Number(e.target.value) !== item.unit_cost && updateUnitCost(item.key, e.target.value)}
                />
              </label>
            ))}
          </div>

          <p className="ws-callout-title">Shagun</p>
          {giftPlan.shagun.length > 0 && (
            <ul className="ws-bullets">
              {giftPlan.shagun.map((s, i) => (
                <li key={`${s.recipient}-${i}`}>
                  {s.recipient}: {formatCurrency(s.amount, currency)} ({FUNDER_LABEL[s.funded_by]}){" "}
                  <button type="button" className="ws-link-btn" onClick={() => removeShagun(i)}>
                    Remove
                  </button>
                </li>
              ))}
            </ul>
          )}
          <form className="ws-inline-form" onSubmit={addShagun}>
            <input
              placeholder="Recipient"
              value={shagun.recipient}
              onChange={(e) => setShagun({ ...shagun, recipient: e.target.value })}
              aria-label="Shagun recipient"
            />
            <input
              type="number"
              min="1"
              placeholder="Amount"
              value={shagun.amount}
              onChange={(e) => setShagun({ ...shagun, amount: e.target.value })}
              aria-label="Shagun amount"
            />
            <select value={shagun.funded_by} onChange={(e) => setShagun({ ...shagun, funded_by: e.target.value })} aria-label="Paid by">
              {FUNDERS.map((f) => (
                <option key={f.id} value={f.id}>
                  {f.label}
                </option>
              ))}
            </select>
            <button type="submit" className="ws-btn" disabled={saving}>
              Add
            </button>
          </form>
        </div>
      )}

      {plan.family_totals && Object.keys(plan.family_totals).length > 1 && (
        <div className="ws-card">
          <p className="ws-callout-title">Who pays</p>
          <table className="ws-table">
            <tbody>
              {Object.entries(plan.family_totals).map(([party, amount]) => (
                <tr key={party}>
                  <td>{FUNDER_LABEL[party] || party}</td>
                  <td className="num">{formatCurrency(amount, currency)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {error && <p className="ws-error">{error}</p>}
    </div>
  );
}
