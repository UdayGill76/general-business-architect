import { useState } from "react";
import { CATEGORY_COLOR, categoryLabel, spendByCategory } from "../categories";
import { formatCurrency } from "../utils";
import SpendBar from "./SpendBar";

// The finalized plan's spend breakdown, laid out like a fintech spend summary rather
// than a decorative donut: the total as a hero figure, a plain-language budget verdict
// (the product's actual guarantee — Financial's deterministic check passed), one
// stacked bar against the budget, then a ledger that names every vendor. Hovering a
// ledger row or a bar segment highlights the same category in both.
export default function BudgetChart({ proposal, currency = "INR" }) {
  const [active, setActive] = useState(null);
  if (!proposal?.line_items?.length) return null;

  const groups = spendByCategory(proposal.line_items);
  const total = proposal.total_cost || groups.reduce((sum, g) => sum + g.amount, 0);
  if (total <= 0) return null;
  const budget = proposal.budget || 0;
  const within = budget <= 0 || total <= budget;
  const usedPct = budget > 0 ? Math.round((total / budget) * 100) : null;
  const delta = Math.abs(budget - total);

  return (
    <section className="spend" aria-label="Budget breakdown">
      <header className="spend-head">
        <div className="spend-figure">
          <span className="spend-total">{formatCurrency(total, currency)}</span>
          {budget > 0 && (
            <span className="spend-of">
              of {formatCurrency(budget, currency)} budget · <strong>{usedPct}% used</strong>
            </span>
          )}
        </div>
        {budget > 0 && (
          <span className={`spend-verdict ${within ? "is-within" : "is-over"}`}>
            <svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true">
              {within ? (
                <path d="m3.5 8.5 3 3 6-7" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
              ) : (
                <path d="M8 4.5v4.5M8 11.6v.1" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
              )}
            </svg>
            {formatCurrency(delta, currency)} {within ? "under budget" : "over budget"}
          </span>
        )}
      </header>

      <SpendBar groups={groups} total={total} budget={budget} currency={currency} active={active} onActive={setActive} />

      <table className="spend-ledger">
        <thead className="visually-hidden">
          <tr>
            <th>Category</th>
            <th>Vendor</th>
            <th>Amount</th>
            <th>Share of spend</th>
          </tr>
        </thead>
        <tbody onPointerLeave={() => setActive(null)}>
          {groups.map((g) => (
            <tr
              key={g.category}
              className={active && active !== g.category ? "is-dim" : ""}
              onPointerEnter={() => setActive(g.category)}
            >
              <td className="spend-ledger-cat">
                <i style={{ background: CATEGORY_COLOR[g.category] }} aria-hidden="true" />
                {categoryLabel(g.category)}
              </td>
              <td className="spend-ledger-vendor">{g.vendors.join(", ")}</td>
              <td className="spend-ledger-amt">{formatCurrency(g.amount, currency)}</td>
              <td className="spend-ledger-pct">{Math.round((g.amount / total) * 100)}%</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
