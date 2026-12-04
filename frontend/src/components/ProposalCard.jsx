import { useState } from "react";
import { categoryLabel, lineItemGroup, lineItemName, lineItemStop, stopFunctionName } from "../categories";
import { formatCurrency } from "../utils";

// The plan as a journey ticket: the items on the left, each hung on the line of the agent
// that put it there, and a perforated stub on the right with the total, the budget bar
// and (when the plan waits on you) the Approve action. Financial's check is arithmetic,
// so the stub states it as fact: the total, the budget, what is left or over.

// A line with no listed price is planned at its range midpoint; the range is shown under it.
const isRange = (item) =>
  item.price_basis === "range" && item.subtotal_low != null && item.subtotal_high != null && item.subtotal_low !== item.subtotal_high;

const SUMMARY_LABELS = { compliance: "Permits and fees", gifting: "Gifts, mithai and shagun", hospitality: "Hospitality" };
// Which agent's line an item hangs on.
const LINE_FOR_KIND = {
  vendor: "logistics",
  compliance: "compliance",
  buffer: "financial",
  gifting: "documentation",
  hospitality: "documentation",
};

function summarizeRows(items) {
  const rows = [];
  const grouped = {};
  for (const item of items) {
    if (item.kind === "vendor" || item.kind === "buffer") {
      rows.push(item);
      continue;
    }
    if (!grouped[item.kind]) {
      grouped[item.kind] = { ...item, label: "", subtotal: 0, count: 0, source_ref: `group-${item.kind}` };
      rows.push(grouped[item.kind]);
    }
    grouped[item.kind].subtotal += item.subtotal;
    grouped[item.kind].count += 1;
  }
  for (const group of Object.values(grouped)) {
    group.label = SUMMARY_LABELS[group.kind] || "Other items";
    group.sub = `${group.count} ${group.count === 1 ? "line" : "lines"}`;
  }
  return rows;
}

function ExternalIcon() {
  return (
    <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M7 17 17 7M8 7h9v9" />
    </svg>
  );
}

function CheckIcon() {
  return (
    <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M20 6 9 17l-5-5" />
    </svg>
  );
}

function AlertIcon() {
  return (
    <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M12 8v5M12 16.5v.5" />
      <circle cx="12" cy="12" r="9" />
    </svg>
  );
}

function itemSub(item, taskSpec) {
  if (item.kind === "vendor") {
    const fn = stopFunctionName(lineItemStop(item), taskSpec);
    return fn ? `${fn} · ${categoryLabel(lineItemGroup(item))}` : categoryLabel(lineItemGroup(item));
  }
  if (item.kind === "buffer") return "Set aside by Financial";
  return item.sub || "";
}

export default function ProposalCard({ taskSpec, proposal, partial = false, collapsed = false, onChangeCategory, onApprove, approving = false }) {
  const [open, setOpen] = useState(false);
  if (!taskSpec) return null;

  // While a vendor is being chosen, the plan steps back to one line so the choice is the
  // main thing on the card; it expands on demand, and comes back in full for approval.
  let summary = null;
  if (collapsed) {
    const spentSoFar = proposal?.total_cost ?? 0;
    const budgetNow = proposal?.budget ?? taskSpec.budget;
    summary = (
      <button type="button" className="ticket-collapsed" onClick={() => setOpen(true)} aria-expanded={open}>
        <span className="ticket-collapsed-what">
          <b>{categoryLabel(taskSpec.occasion)}{taskSpec.city ? `, ${taskSpec.city}` : ""}</b>
          <span className="num">{taskSpec.guest_count} guests</span>
        </span>
        <span className="ticket-collapsed-money">
          spent so far <span className="num">{formatCurrency(spentSoFar, taskSpec.currency)}</span> of{" "}
          <span className="num">{formatCurrency(budgetNow, taskSpec.currency)}</span>
        </span>
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <path d="M6 9l6 6 6-6" />
        </svg>
        <span className="sr-only">Show the plan so far</span>
      </button>
    );
  }

  const currency = taskSpec.currency;
  const total = proposal?.total_cost ?? 0;
  const budget = proposal?.budget ?? taskSpec.budget;
  const items = proposal?.line_items || [];
  const rows = summarizeRows(items);
  const left = budget - total;
  const over = left < 0;
  const share = budget > 0 ? Math.min(1, total / budget) : 0;
  const hasRange =
    proposal?.total_low != null && proposal?.total_high != null && proposal.total_low !== proposal.total_high;
  const place = taskSpec.city
    ? taskSpec.state && taskSpec.state !== taskSpec.city
      ? `${taskSpec.city}, ${taskSpec.state}`
      : taskSpec.city
    : "City not set";

  const ticket = (
    <div className={`proposal-card ticket ${onApprove ? "is-gate" : ""}`}>
      <div className="ticket-main">
        {collapsed && (
          <button type="button" className="ticket-collapse-btn" onClick={() => setOpen(false)}>
            Hide the plan so far
          </button>
        )}
        <div className="proposal-title">
          <h3>{categoryLabel(taskSpec.occasion)}{taskSpec.city ? `, ${taskSpec.city}` : ""}</h3>
          <p className="proposal-meta">
            <span className="num">{taskSpec.guest_count} guests</span>
            <span>{place}</span>
            <span>
              budget <span className="num">{formatCurrency(budget, currency)}</span>
            </span>
          </p>
          {taskSpec.preferences?.length > 0 && (
            <div className="proposal-prefs">
              {taskSpec.preferences.map((p) => (
                <span key={p} className="preference-tag">
                  {p}
                </span>
              ))}
            </div>
          )}
        </div>

        {items.length > 0 && (
          <ul className="ticket-items">
            {rows.map((item) => (
              <li
                key={`${item.kind}-${item.vendor_id || item.source_ref}-${item.label || ""}-${item.function_id || ""}`}
                className="ticket-item"
                style={{ "--item-line": `var(--agent-${LINE_FOR_KIND[item.kind] || "financial"})` }}
              >
                <i className="ticket-item-line" aria-hidden="true" />
                <span className="ticket-item-what">
                  <span className="ticket-item-name">{lineItemName(item)}</span>
                  <span className="ticket-item-sub">
                    {itemSub(item, taskSpec)}
                    {item.price_basis === "listed" && item.price_source_url && (
                      <>
                        {" · "}
                        <a className="price-source" href={item.price_source_url} target="_blank" rel="noreferrer">
                          listed price <ExternalIcon />
                        </a>
                      </>
                    )}
                    {item.price_basis === "range" && " · price range"}
                  </span>
                </span>
                <span className="ticket-item-amount">
                  <span className="num">{formatCurrency(item.subtotal, currency)}</span>
                  {isRange(item) && (
                    <span className="num-range num">
                      {formatCurrency(item.subtotal_low, currency)}–{formatCurrency(item.subtotal_high, currency)}
                    </span>
                  )}
                  {onChangeCategory && item.kind === "vendor" && (
                    <button type="button" className="change-category-btn" onClick={() => onChangeCategory(lineItemStop(item))}>
                      Change
                    </button>
                  )}
                </span>
              </li>
            ))}
          </ul>
        )}

        {/* Services the client already has, or does not want (backend app/planning/provided.py):
            on the ticket so the plan is complete, at no cost to it. */}
        {Object.keys(taskSpec.provided || {}).length > 0 && (
          <ul className="ticket-items ticket-provided" aria-label="Arranged by you">
            {Object.entries(taskSpec.provided).map(([category, note]) => (
              <li key={category} className="ticket-item is-provided">
                <i className="ticket-item-line" aria-hidden="true" />
                <span className="ticket-item-what">
                  <span className="ticket-item-name">{categoryLabel(category)}</span>
                  <span className="ticket-item-sub">{note === "not needed" ? "not needed" : `${note} · arranged by you`}</span>
                </span>
                <span className="ticket-item-amount">
                  <span className="ticket-item-free">{note === "not needed" ? "skipped" : "yours"}</span>
                </span>
              </li>
            ))}
          </ul>
        )}
      </div>

      {proposal && (
        <div className="ticket-stub" {...(onApprove ? { "data-waiting-target": true } : {})}>
          <span className="ticket-stub-label">{partial ? "Spent so far" : "Total"}</span>
          <span className="ticket-stub-total num">{formatCurrency(total, currency)}</span>
          <span className="ticket-bar" aria-hidden="true">
            <i className={over ? "is-over" : ""} style={{ transform: `scaleX(${share})` }} />
          </span>
          <span className={`ticket-verdict ${over ? "is-over" : ""}`}>
            {over ? <AlertIcon /> : <CheckIcon />}
            <span>
              <span className="num">{formatCurrency(Math.abs(left), currency)}</span> {over ? "over budget" : partial ? "left" : "under budget"}
            </span>
          </span>
          {hasRange && (
            <span className={`ticket-note ${proposal.high_end_over_budget ? "is-over" : ""}`}>
              {`Some prices are ranges, so the total could be ${formatCurrency(proposal.total_low, currency)} to ${formatCurrency(proposal.total_high, currency)}.`}
            </span>
          )}
          {onApprove && (
            <>
              <span className="ticket-note">Financial checked this total by arithmetic. Approve it, or type what to change below.</span>
              <button type="button" className="btn-approve" onClick={onApprove} disabled={approving}>
                {approving ? "Approving…" : "Approve plan"}
                {!approving && (
                  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                    <path d="M5 12h14M13 6l6 6-6 6" />
                  </svg>
                )}
              </button>
            </>
          )}
        </div>
      )}
    </div>
  );

  if (!collapsed) return ticket;
  // Both states stay mounted and slide: the one-line summary folds up as the full plan
  // unfolds (height animates through the grid track, as in AgentTrace).
  return (
    <div className={`ticket-fold ${open ? "is-open" : ""}`}>
      <div className="fold-panel fold-summary" inert={open}>
        <div className="fold-inner">{summary}</div>
      </div>
      <div className="fold-panel fold-ticket" inert={!open}>
        <div className="fold-inner">{ticket}</div>
      </div>
    </div>
  );
}
