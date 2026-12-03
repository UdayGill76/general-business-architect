"""DAG wiring for the Orchestrator-Agent Negotiation Workflow, via LangGraph
(design requirement: orchestration is DAG-based via LangGraph).

Two compiled graphs, both driving the same interactive category-by-category picker
(app.agents.logistics.offer_next_category — see its docstring for the termination
guarantee that lets it self-loop safely):

- creation_graph: orchestrator -> offer_category (self-loop, pausing once per
  category for the human to choose) -> END. Used for a brand new request.
  Financial's final check is called directly from inside offer_next_category once
  every category is settled, not wired as a separate graph node here — see that
  function's docstring for why.
- choose_graph: the same offer_category self-loop, entry point skips straight to it
  (no re-parsing) — used whenever the human picks, skips, or rerolls a category, and
  by store.py's prepare_change_category/prepare_revise_message to reopen one or more
  categories after approval without going back through Orchestrator (the task_spec
  is already known, only the affected categories' line items get cleared first).
"""

from langgraph.graph import END, StateGraph

from app.agents.compliance import compliance_node
from app.agents.logistics import offer_next_category
from app.agents.orchestrator import orchestrator_node
from app.models.schemas import PlanStatus
from app.models.state import GBAState


def _route_after_orchestrator(state: GBAState) -> str:
    if state["status"] == PlanStatus.NEEDS_CLARIFICATION:
        return "done"
    return "continue"


def _route_after_offer_category(state: GBAState) -> str:
    # CHOOSING_VENDOR: paused, waiting on the human to pick or skip. AWAITING_APPROVAL
    # / NEGOTIATION_FAILED: Financial already ran (offer_next_category calls it
    # directly once nothing remains — see its docstring), so we're done either way.
    # Anything else (still NEGOTIATING) means a skip or a reopen just happened
    # server-side and there's more to offer, so loop back for the next category.
    if state["status"] == PlanStatus.CHOOSING_VENDOR:
        return "wait_for_user"
    if state["status"] in (PlanStatus.AWAITING_APPROVAL, PlanStatus.NEGOTIATION_FAILED):
        return "done"
    return "continue"


def _route_after_compliance(state: GBAState) -> str:
    if state["status"] in (PlanStatus.NEGOTIATION_FAILED, PlanStatus.NEEDS_DETAILS):
        return "done"
    return "continue"


def _build_offer_graph(include_orchestrator: bool):
    graph = StateGraph(GBAState)
    graph.add_node("compliance", compliance_node)
    graph.add_node("offer_category", offer_next_category)
    graph.add_conditional_edges(
        "compliance", _route_after_compliance, {"done": END, "continue": "offer_category"}
    )

    if include_orchestrator:
        graph.add_node("orchestrator", orchestrator_node)
        graph.set_entry_point("orchestrator")
        graph.add_conditional_edges(
            "orchestrator", _route_after_orchestrator, {"done": END, "continue": "compliance"}
        )
    else:
        graph.set_entry_point("compliance")

    graph.add_conditional_edges(
        "offer_category",
        _route_after_offer_category,
        {"wait_for_user": END, "done": END, "continue": "offer_category"},
    )
    return graph.compile()


creation_graph = _build_offer_graph(include_orchestrator=True)
choose_graph = _build_offer_graph(include_orchestrator=False)
