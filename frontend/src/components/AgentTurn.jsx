import { memo } from "react";
import { agentTrail, AGENT_MAP, restingAgent } from "../agents";
import AgentTrace from "./AgentTrace";
import BudgetChart from "./BudgetChart";
import BudgetSuggestion from "./BudgetSuggestion";
import CategoryChoice from "./CategoryChoice";
import { lineItemStop } from "../categories";
import FailureReason from "./FailureReason";
import FinalDocument from "./FinalDocument";
import PipelineStrip from "./PipelineStrip";
import ProposalCard from "./ProposalCard";
import GlowingEffect from "./aceternity/GlowingEffect";
import StatusBadge from "./StatusBadge";
import PlanWorkspace from "./workspace/PlanWorkspace";
import EventDetailsCard from "./workspace/EventDetailsCard";

const WORKSPACE_STATUSES = ["finalized"];

const FALLBACK_FAILURE_REASON =
  "Financial and Logistics couldn't converge within the negotiation limit. Try again with a larger budget, fewer guests, or a different city.";

export default memo(AgentTurn);

function AgentTurn({
  plan,
  onApprove,
  approving,
  onChooseVendor,
  onSkipCategory,
  onReportClosed,
  choosing,
  onSuggestBudget,
  onAdjustBudget,
  onConfirmBudget,
  budgetBusy,
  onChangeCategory,
  onPlanUpdate,
  onSubmitDetails,
  isLatest = true,
}) {
  const trail = agentTrail(plan.history);
  const failed = plan.status === "negotiation_failed";
  const choosingVendor = plan.status === "choosing_vendor";
  const negotiated = plan.negotiation_round > 1; // more than one round means Financial actually rejected something
  const cardAccent = failed ? "var(--danger)" : AGENT_MAP[restingAgent(plan.status)].color;

  return (
    <div className="message-row assistant">
      {/* A solid white panel, no backdrop filter, so scrolling a long thread costs
          nothing extra. The latest card carries Aceternity's GlowingEffect, a light that
          follows the cursor around its rim in the card's line colour; past cards skip
          it so a long thread does not run one pointer listener per card. */}
      <div
        className={`agent-turn ${failed ? "agent-turn--failed" : ""} ${isLatest ? "" : "agent-turn--past"} ${
          isLatest && plan.status === "awaiting_approval" ? "agent-turn--gate" : ""
        }`}
        style={{ "--card-accent": cardAccent }}
      >
        {isLatest && <GlowingEffect />}
        <div className="agent-turn-header">
          <PipelineStrip reached={trail} failed={failed} size="sm" />
          <div className="agent-turn-header-badges">
            {plan.used_mock_llm && (
              <span
                className="mock-llm-badge"
                title="The AI model wasn't available for this request, so it was parsed with rule-based matching instead — details may be less precise than usual."
              >
                Rule-based parsing
              </span>
            )}
            <StatusBadge status={plan.status} category={plan.choosing_category} />
          </div>
        </div>

        {plan.status === "finalized" ? (
          <>
            <FinalDocument markdown={plan.final_document} />
            <BudgetChart proposal={plan.proposal} currency={plan.task_spec?.currency} />
          </>
        ) : plan.status === "needs_clarification" ? (
          <>
            <p className="assistant-note">{plan.clarifying_question}</p>
            {isLatest && (
              <BudgetSuggestion
                plan={plan}
                onSuggest={onSuggestBudget}
                onAdjust={onAdjustBudget}
                onConfirm={onConfirmBudget}
                busy={budgetBusy}
              />
            )}
          </>
        ) : plan.status === "needs_details" ? (
          <EventDetailsCard plan={plan} onSubmit={onSubmitDetails} busy={choosing} active={isLatest} />
        ) : failed ? (
          <FailureReason text={plan.failure_reason || FALLBACK_FAILURE_REASON} />
        ) : (
          <ProposalCard
            taskSpec={plan.task_spec}
            proposal={plan.proposal}
            partial={choosingVendor}
            collapsed={choosingVendor && isLatest && Boolean(plan.category_options?.length)}
            onChangeCategory={isLatest && plan.status === "awaiting_approval" ? onChangeCategory : undefined}
            onApprove={isLatest && plan.status === "awaiting_approval" ? onApprove : undefined}
            approving={approving}
          />
        )}

        {/* Same isLatest gate as the approve banner below — a superseded
            choosing_vendor turn (the plan has since moved past it) can't be
            clicked into again. */}
        {isLatest && choosingVendor && plan.category_options && (
          <CategoryChoice
            category={plan.choosing_category}
            options={plan.category_options}
            onChoose={onChooseVendor}
            onSkip={onSkipCategory}
            onReportClosed={onReportClosed}
            choosing={choosing}
            essentialCategories={plan.essential_categories}
            plannedCategories={plan.planned_categories}
            guestsHere={plan.choosing_guests}
            days={plan.choosing_days || 1}
            chosen={Object.fromEntries(
              (plan.proposal?.line_items || [])
                .filter((li) => li.kind === "vendor" && li.category)
                .map((li) => [lineItemStop(li), li.vendor_name])
            )}
            taskSpec={plan.task_spec}
            proposal={plan.proposal}
          />
        )}


        {/* Approve lives in the ticket stub above, and only on the latest turn: a superseded
            awaiting_approval card can not be approved after the fact. */}
        {isLatest && plan.task_spec && WORKSPACE_STATUSES.includes(plan.status) && onPlanUpdate && (
          <PlanWorkspace plan={plan} onPlanUpdate={onPlanUpdate} busy={choosing} />
        )}

        <AgentTrace
          history={plan.history}
          round={plan.negotiation_round}
          maxRounds={plan.max_negotiation_rounds}
          defaultOpen={negotiated}
        />
      </div>
    </div>
  );
}
