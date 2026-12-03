import { CATEGORY_COLOR, categoryLabel } from "../categories";
import { formatCurrency } from "../utils";

// One horizontal stacked bar measured against the *budget*, not against the total:
// each category is a segment sized by its share of the budget, and whatever is left
// shows as a hatched remainder — so the bar answers "how much of my budget does this
// plan use, and on what?" at a glance. (A spending-visuals study found stacked bars
// give the clearest read of over/under-spend; a donut can't show the headroom at all.)
//
// Mark spec per the dataviz method: ≤24px thick, 2px surface gaps between segments,
// rounded outer ends only. Identity is never color-alone — every segment has a hover
// tooltip, and the ledger that accompanies the bar is the table view.
export default function SpendBar({ groups, total, budget, currency, size = "lg", active, onActive }) {
  const over = budget > 0 && total > budget;
  const scale = Math.max(budget || 0, total) || 1;
  const remaining = Math.max(0, (budget || 0) - total);

  return (
    <div className={`spend-bar spend-bar--${size} ${over ? "is-over" : ""}`} onPointerLeave={() => onActive?.(null)}>
      <div className="spend-bar-track" role="list" aria-label="Spend by category">
        {groups.map((g) => {
          const pctOfSpend = total > 0 ? (g.amount / total) * 100 : 0;
          const isDim = active && active !== g.category;
          return (
            <div
              key={g.category}
              role="listitem"
              tabIndex={size === "lg" ? 0 : -1}
              className={`spend-seg ${isDim ? "is-dim" : ""} ${active === g.category ? "is-active" : ""}`}
              style={{ flexBasis: `${(g.amount / scale) * 100}%`, "--seg": CATEGORY_COLOR[g.category] || "var(--text-faint)" }}
              aria-label={`${categoryLabel(g.category)}: ${formatCurrency(g.amount, currency)}, ${Math.round(pctOfSpend)}% of spend`}
              onPointerEnter={() => onActive?.(g.category)}
              onFocus={() => onActive?.(g.category)}
              onBlur={() => onActive?.(null)}
            >
              {size === "lg" && (
                <span className="spend-tip" role="tooltip">
                  <span className="spend-tip-title">
                    <i style={{ background: CATEGORY_COLOR[g.category] }} />
                    {categoryLabel(g.category)}
                  </span>
                  <span className="spend-tip-vendor">{g.vendors.join(", ")}</span>
                  <span className="spend-tip-value">
                    {formatCurrency(g.amount, currency)}
                    <em>{Math.round(pctOfSpend)}% of spend</em>
                  </span>
                </span>
              )}
            </div>
          );
        })}
        {remaining > 0 && (
          <div
            className="spend-seg spend-seg--remaining"
            style={{ flexBasis: `${(remaining / scale) * 100}%` }}
            aria-label={`Unspent: ${formatCurrency(remaining, currency)}`}
            role="listitem"
          />
        )}
      </div>
      {over && <span className="spend-bar-limit" style={{ left: `${(budget / scale) * 100}%` }} aria-hidden="true" />}
    </div>
  );
}
