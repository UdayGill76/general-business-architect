import { formatCurrency } from "../utils";

// Shown inline on a live needs_clarification turn when budget is the (or a) missing
// field — offers a deterministic, catalog-grounded starting estimate (see
// backend/app/agents/logistics.py's estimate_starting_budget) instead of forcing the
// user to state a number they haven't decided on yet. Nothing here becomes the real
// budget until "Use this" is clicked — see App.jsx's handleConfirmBudgetSuggestion,
// which sends it back through the normal clarification-reply path, same as if the
// user had typed the number themselves.
export default function BudgetSuggestion({ plan, onSuggest, onAdjust, onConfirm, busy }) {
  const hasSuggestion = plan.budget_suggestion != null;
  const canOfferSuggestion =
    !hasSuggestion && plan.missing_fields?.includes("budget") && !plan.missing_fields?.includes("guest_count");

  if (!hasSuggestion && !canOfferSuggestion) return null;

  if (!hasSuggestion) {
    return (
      <button type="button" className="suggest-budget-btn" onClick={onSuggest} disabled={busy}>
        Not sure yet — suggest a starting budget for me
      </button>
    );
  }

  const tier = plan.budget_suggestion_tier;
  return (
    <div className="budget-suggestion">
      <div className="budget-suggestion-head">
        <span className="budget-suggestion-amount">{formatCurrency(plan.budget_suggestion)}</span>
        <span className="budget-suggestion-tier">{tier} estimate</span>
      </div>
      <p className="budget-suggestion-hint">
        A typical starting budget for an event like this, based on real vendor pricing — not a guess. Raise or
        lower it, or use it as-is.
      </p>
      <div className="budget-suggestion-actions">
        <button type="button" className="budget-suggestion-btn" onClick={() => onAdjust("lower")} disabled={busy || tier === "budget"}>
          Lower
        </button>
        <button type="button" className="budget-suggestion-btn" onClick={() => onAdjust("raise")} disabled={busy || tier === "premium"}>
          Raise
        </button>
        <button type="button" className="btn-approve" onClick={onConfirm} disabled={busy}>
          Use {formatCurrency(plan.budget_suggestion)}
        </button>
      </div>
    </div>
  );
}
