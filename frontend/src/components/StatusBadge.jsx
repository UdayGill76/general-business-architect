import { choiceTitle } from "../categories";

const LABELS = {
  drafting: "Drafting",
  needs_clarification: "Needs a bit more info",
  needs_details: "A few details first",
  choosing_vendor: "Choose an option",
  negotiating: "Negotiating",
  awaiting_approval: "Awaiting your approval",
  negotiation_failed: "Could not converge on budget",
  approved: "Approved",
  finalized: "Finalized",
  rejected: "Rejected",
};

export default function StatusBadge({ status, category }) {
  const label = status === "choosing_vendor" && category ? choiceTitle(category) : LABELS[status] || status;
  return <span className={`status-badge status-${status}`}>{label}</span>;
}
