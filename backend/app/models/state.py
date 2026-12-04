from typing import Optional, TypedDict

from app.models.schemas import (
    CardState,
    CategoryOption,
    ComplianceReport,
    GiftPlan,
    HistoryEvent,
    Household,
    PlanStatus,
    Proposal,
    TaskSpec,
)


class GBAState(TypedDict, total=False):
    """The shared state object the Orchestrator owns and every agent reads/writes,
    per the Orchestrator-Agent Negotiation Workflow. This is also the LangGraph
    graph state — every node returns a partial update to this dict.
    """

    request_id: str
    raw_request: str  # only used to seed the graph before task_spec exists
    task_spec: TaskSpec
    tried_vendor_ids: dict[str, list[str]]  # category -> vendor ids already offered/tried
    proposal: Proposal
    negotiation_round: int
    max_negotiation_rounds: int
    status: PlanStatus
    clarifying_question: Optional[str]
    missing_fields: list[str]  # required fields Orchestrator still needs — lets the
    # frontend decide whether "suggest a budget for me" is offerable (budget missing,
    # guest_count already known) without re-deriving it itself
    budget_suggestion: Optional[float]  # a computed starting-budget estimate, shown
    # for confirmation before it becomes the real budget — see logistics.py's
    # estimate_starting_budget and store.py's suggest_budget/adjust_budget_suggestion
    budget_suggestion_tier: Optional[str]  # "budget" | "mid" | "premium" — which
    # catalog price tier the current suggestion was computed from
    used_mock_llm: bool  # last Orchestrator parse ran on rule-based fallback, not a real LLM
    failure_reason: Optional[str]
    choosing_category: Optional[str]  # which category is currently awaiting a pick
    category_options: Optional[list[CategoryOption]]  # this category's offered choices
    skipped_categories: list[str]  # optional categories the user (or auto-skip) dropped
    standing_picks: dict[str, str]  # category -> vendor id to reuse at later functions ("use for every function")
    interaction_count: int  # picks + skips + reopens so far, bounded — see logistics.py
    price_bias: Optional[str]  # "cheaper" | "pricier" | None — one-shot steer for the
    # very next offer_next_category call, from a "show me cheaper options" request;
    # always cleared by offer_next_category itself once consumed, see its docstring
    financial_feedback: Optional[str]
    costliest_category: Optional[str]
    overage: float
    final_document: Optional[str]
    compliance_report: Optional[ComplianceReport]
    guests: list[Household]
    gift_plan: Optional[GiftPlan]
    documents_dir: Optional[str]
    details_confirmed: bool
    previous_task_spec: Optional[TaskSpec]  # set by store.prepare_retry_after_failure so the
    # Orchestrator's re-read keeps event-detail answers already given
    card: Optional[CardState]
    history: list[HistoryEvent]
