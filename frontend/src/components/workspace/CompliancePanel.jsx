import { formatCurrency } from "../../utils";

const STATUS = {
  required: { label: "Required", tone: "required" },
  exempt: { label: "Covered by venue", tone: "exempt" },
  undetermined: { label: "Needs your answer", tone: "pending" },
  advisory: { label: "Probably exempt", tone: "advisory" },
};

const FORMAT = {
  A: "Fillable PDF",
  B: "Official PDF form",
  C: "Online portal",
  checklist: "Checklist",
  unknown: "Format not confirmed",
};

function fee(item, currency) {
  if (item.no_cost && !item.fee_high) return item.status === "advisory" ? "No fee if exempt" : "No fee to you";
  if (item.fee_low == null && item.fee_high == null) return "Fee not known";
  if (item.fee_high === 0) return "No fee stated";
  if (item.fee_low === item.fee_high) return formatCurrency(item.fee_high, currency);
  return `${formatCurrency(item.fee_low, currency)} – ${formatCurrency(item.fee_high, currency)}`;
}

export default function CompliancePanel({ plan }) {
  const report = plan.compliance_report;
  const currency = plan.task_spec?.currency || "INR";
  if (!report) return <p className="ws-empty">Permits are checked once the event is planned.</p>;

  return (
    <div className="ws-stack">
      <p className="ws-notice">{report.notice}</p>
      <p className="ws-meta">
        Checked for <strong>{report.jurisdiction_name || "your location"}</strong> on {report.evaluated_on}.
        {report.coverage_note ? ` ${report.coverage_note}` : ""}
      </p>

      <ul className="ws-list">
        {report.items.map((item) => {
          const status = STATUS[item.status] || STATUS.required;
          return (
            <li key={`${item.entry_id}-${item.function_id || "event"}`} className="ws-item">
              <details>
                <summary>
                  <span className={`ws-pill ws-pill--${status.tone}`}>{status.label}</span>
                  <span className="ws-item-title">
                    {item.name}
                    {item.function_name ? <span className="ws-faint"> · {item.function_name}</span> : null}
                  </span>
                  <span className="ws-item-fee">
                    {item.fee_reserved ? `${formatCurrency(item.fee_reserved, currency)} reserved` : fee(item, currency)}
                    {item.fee_basis === "estimate" && item.fee_high ? " (estimate)" : ""}
                  </span>
                  {item.registry_status !== "verified" && item.fee_basis !== "estimate" && (
                    <span className={`ws-pill ws-pill--${item.registry_status === "conflict" ? "pending" : "unverified"}`}>
                      {item.registry_status === "conflict" ? "Sources disagree" : "Unverified"}
                    </span>
                  )}
                </summary>
                <div className="ws-item-body">
                  <p>{item.reason}</p>
                  <dl className="ws-facts">
                    <dt>Authority</dt>
                    <dd>{item.authority}</dd>
                    <dt>Fee</dt>
                    <dd>
                      {fee(item, currency)}
                      {item.fee_reserve_kind === "optional" && item.fee_high ? " (optional, not reserved)" : ""}
                    </dd>
                    {item.deadline && (
                      <>
                        <dt>Act by</dt>
                        <dd>{item.deadline}</dd>
                      </>
                    )}
                    <dt>Format</dt>
                    <dd>{FORMAT[item.format] || item.format}</dd>
                    {item.official_url && (
                      <>
                        <dt>Official link</dt>
                        <dd>
                          <a href={item.official_url} target="_blank" rel="noreferrer">
                            {item.official_url}
                          </a>
                        </dd>
                      </>
                    )}
                    <dt>Verification</dt>
                    <dd>
                      {item.verification}
                      {item.stale ? ` Due for re-verification since ${item.review_after}.` : ""}
                    </dd>
                  </dl>
                  {item.fee_note && <p className="ws-faint">{item.fee_note}</p>}
                  {item.lead_time_note && <p className="ws-faint">Timing: {item.lead_time_note}</p>}
                  {item.conflicts?.length > 0 && (
                    <div className="ws-conflict">
                      <p className="ws-callout-title">Official sources disagree</p>
                      {item.conflicts.map((c) => (
                        <div key={c.field}>
                          <p>
                            <strong>{c.field}</strong>
                          </p>
                          <ul>
                            {c.values.map((v) => (
                              <li key={v.source.url + v.value}>
                                {v.value} —{" "}
                                <a href={v.source.url} target="_blank" rel="noreferrer">
                                  {v.source.title}
                                </a>
                              </li>
                            ))}
                          </ul>
                          <p className="ws-faint">{c.contact}</p>
                        </div>
                      ))}
                    </div>
                  )}
                  {item.caveats?.length > 0 && (
                    <ul className="ws-bullets">
                      {item.caveats.map((c) => (
                        <li key={c}>{c}</li>
                      ))}
                    </ul>
                  )}
                  {item.attachments?.length > 0 && (
                    <>
                      <p className="ws-callout-title">Documents to prepare</p>
                      <ul className="ws-bullets">
                        {item.attachments.map((a) => (
                          <li key={a}>{a}</li>
                        ))}
                      </ul>
                    </>
                  )}
                  {item.sources?.length > 0 && (
                    <p className="ws-sources">
                      Sources:{" "}
                      {item.sources.map((s, i) => (
                        <span key={s.url}>
                          {i > 0 && " · "}
                          <a href={s.url} target="_blank" rel="noreferrer">
                            {s.title}
                          </a>
                          {s.official ? "" : " (secondary)"}
                        </span>
                      ))}
                    </p>
                  )}
                </div>
              </details>
            </li>
          );
        })}
      </ul>
      <p className="ws-meta">
        Total reserved for mandatory fees: <strong>{formatCurrency(report.reserved_total, currency)}</strong>
      </p>
    </div>
  );
}
