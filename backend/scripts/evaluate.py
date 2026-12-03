"""Evaluation harness for the End-Semester report (Phase 4: simulation and validation).

Runs the real planning pipeline (Orchestrator -> Compliance -> Logistics picker ->
Financial) over a grid of scenarios and records, per run, whether a plan was produced,
whether it fits the budget, how many picks and reopens it took and how long each stage
ran. A baseline planner that picks one typical vendor per category without the reserve
check is run on the same scenarios for comparison.

Deterministic and offline: rule-based request parsing (LLM_PROVIDER=mock), no RAG,
no document rendering. Uses the real listed-vendor catalogue.

Run from backend/:  python scripts/evaluate.py [--out ../docs/evaluation]
"""

import argparse
import itertools
import json
import random
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import settings  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="gba-eval-"))
settings.llm_provider = "mock"
settings.vendor_source = "listed"
settings.rag_enabled = False
settings.render_document_pdfs = False
settings.persist_plans = False
settings.ask_event_details = True
settings.output_dir = str(TMP / "output")
settings.plans_db_path = str(TMP / "plans.sqlite3")

from cryptography.fernet import Fernet  # noqa: E402

from app import store  # noqa: E402
from app.agents.logistics import estimate_starting_budget, line_item_for  # noqa: E402
from app.core.financial_validator import validate_budget  # noqa: E402
from app.data.places import resolve_place  # noqa: E402
from app.data.vendor_service import get_candidates  # noqa: E402
from app.models.schemas import PlanStatus, TaskSpec  # noqa: E402
from app.pii.vault import PiiVault, set_vault  # noqa: E402
from app.planning.templates import categories_for, essential_for  # noqa: E402

set_vault(PiiVault(db_path=TMP / "pii.sqlite3", key=Fernet.generate_key(), output_dir=TMP / "output"))

KINDS = {
    "wedding": "Wedding for {g} guests in {c}, budget {b}",
    "conference": "Conference for {g} delegates in {c}, budget {b}",
    "birthday": "Birthday party for {g} guests in {c}, budget {b}",
    "college_fest": "College fest for {g} students in {c}, budget {b}",
    "religious": "Puja ceremony for {g} guests in {c}, budget {b}",
    "concert": "Concert for {g} people in {c}, budget {b}",
    "private_party": "Private party for {g} guests in {c}, budget {b}",
}
CITIES = ["Delhi", "Mumbai", "Bengaluru", "Chandigarh", "Jaipur", "Lucknow", "Patiala", "Amritsar", "Dehradun", "Udaipur"]
GUESTS = [50, 150, 300, 600, 1000]
RATIOS = [0.4, 0.6, 0.8, 1.0, 1.3]


def rupees_text(amount: float) -> str:
    lakh = amount / 100_000
    if lakh >= 1:
        return f"{lakh:.2f} lakh".replace(".00 ", " ")
    return f"{round(amount / 1000)}k"


def walk(state):
    """Picks the first offered option (the best preference match) at every stop."""
    picks = 0
    while state["status"] == PlanStatus.CHOOSING_VENDOR and picks < 25:
        picks += 1
        resumed = store.prepare_choose_vendor(state["request_id"], state["choosing_category"],
                                              state["category_options"][0].vendor.id)
        for state in store.stream_chosen_graph(state["request_id"], resumed):
            pass
    return state, picks


def run_gba(text: str) -> dict:
    t0 = time.perf_counter()
    state = store.create_plan(text)
    t_parse = time.perf_counter() - t0
    if state["status"] == PlanStatus.NEEDS_DETAILS:
        state = store.submit_event_details(state["request_id"], {}, None)
        for state in store.stream_chosen_graph(state["request_id"], state):
            pass
    t_first = time.perf_counter() - t0
    state, picks = walk(state)
    elapsed = time.perf_counter() - t0
    status = state["status"].value
    proposal = state.get("proposal")
    spec = state.get("task_spec")
    reopens = sum(1 for h in state.get("history", []) if "reopening" in h.message)
    skips = len(state.get("skipped_categories", []))
    total = proposal.total_cost if proposal else 0.0
    mandatory = sum(li.subtotal for li in proposal.line_items if not li.negotiable) if proposal else 0.0
    return {
        "status": status,
        "within_budget": bool(proposal and status == "awaiting_approval" and total <= spec.budget + 0.01),
        "total": total,
        "mandatory": mandatory,
        "utilisation": (total / spec.budget) if spec and spec.budget else None,
        "picks": picks,
        "reopens": reopens,
        "skips": skips,
        "seconds": elapsed,
        "seconds_parse": t_parse,
        "seconds_first_offer": t_first,
        "parsed": {"guests": spec.guest_count if spec else None, "budget": spec.budget if spec else None,
                   "city": spec.city if spec else None, "kind": spec.event_kind if spec else None},
        "failure": state.get("failure_reason"),
    }


def run_baseline(kind: str, guests: int, city: str, budget: float, rng: random.Random) -> dict:
    """A one-shot planner with no negotiation: for every category it takes a typical
    listed vendor (a random one from the middle half of the price list), the way a
    person or a single prompt would, then checks the total once."""
    spec = TaskSpec(raw_request="", guest_count=guests, budget=budget, city=city, event_kind=kind)
    items, covered = [], False
    for category in categories_for(kind):
        if category.value == "catering" and covered:
            continue
        cands = get_candidates(category, spec)
        if not cands:
            continue
        lo, hi = len(cands) // 4, max(len(cands) // 4 + 1, (3 * len(cands)) // 4)
        v = cands[rng.randrange(lo, hi)]
        items.append(line_item_for(v, spec))
        covered = covered or v.includes_catering
    result = validate_budget(items, budget)
    return {"within_budget": result.within_budget, "total": result.total_cost}


def summarise(rows: list[dict]) -> dict:
    def rate(rs, key):
        return round(100 * sum(1 for r in rs if r[key]) / len(rs), 1) if rs else None

    out = {"runs": len(rows)}
    produced = [r for r in rows if r["gba"]["status"] == "awaiting_approval"]
    out["plans_produced_pct"] = round(100 * len(produced) / len(rows), 1)
    out["produced_within_budget_pct"] = round(100 * sum(1 for r in produced if r["gba"]["within_budget"]) / max(1, len(produced)), 1)
    out["failed_safely_pct"] = round(100 * sum(1 for r in rows if r["gba"]["status"] == "negotiation_failed") / len(rows), 1)
    out["over_budget_returned_pct"] = round(100 * sum(1 for r in produced if not r["gba"]["within_budget"]) / max(1, len(rows)), 1)
    out["baseline_within_budget_pct"] = round(100 * sum(1 for r in rows if r["baseline"]["within_budget"]) / len(rows), 1)
    secs = [r["gba"]["seconds"] for r in rows]
    out["seconds_median"] = round(statistics.median(secs), 3)
    out["seconds_p95"] = round(sorted(secs)[int(0.95 * (len(secs) - 1))], 3)
    out["first_offer_median"] = round(statistics.median(r["gba"]["seconds_first_offer"] for r in rows), 3)
    out["picks_mean"] = round(statistics.mean(r["gba"]["picks"] for r in produced), 2) if produced else None
    out["reopens_total"] = sum(r["gba"]["reopens"] for r in rows)
    out["runs_with_reopen"] = sum(1 for r in rows if r["gba"]["reopens"])
    out["utilisation_median"] = round(statistics.median(r["gba"]["utilisation"] for r in produced), 3) if produced else None
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT.parent / "docs" / "evaluation"))
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(117)

    rows = []
    grid = list(itertools.product(KINDS, CITIES, GUESTS, RATIOS))
    t_all = time.perf_counter()
    for i, (kind, city, guests, ratio) in enumerate(grid):
        estimate = estimate_starting_budget(guests, city, "mid", kind)
        budget = max(25_000, round(estimate * ratio / 5_000) * 5_000)
        text = KINDS[kind].format(g=guests, c=city, b=rupees_text(budget))
        try:
            gba = run_gba(text)
        except Exception as exc:  # recorded, never hidden
            gba = {"status": "error", "error": repr(exc), "within_budget": False, "seconds": 0, "seconds_first_offer": 0,
                   "picks": 0, "reopens": 0, "skips": 0, "utilisation": None, "parsed": {}}
        base = run_baseline(kind, guests, city, budget, rng)
        rows.append({"kind": kind, "city": city, "tier": resolve_place(city).tier, "guests": guests, "ratio": ratio,
                     "budget": budget, "estimate": estimate, "text": text, "gba": gba, "baseline": base})
        if i % 50 == 0:
            print(f"{i}/{len(grid)}  {time.perf_counter() - t_all:.0f}s", flush=True)

    (out / "runs.json").write_text(json.dumps(rows, indent=1, default=str), encoding="utf-8")
    summary = {"overall": summarise(rows)}
    for ratio in RATIOS:
        summary[f"ratio_{ratio}"] = summarise([r for r in rows if r["ratio"] == ratio])
    for kind in KINDS:
        summary[f"kind_{kind}"] = summarise([r for r in rows if r["kind"] == kind])
    for tier in (1, 2, 3):
        rs = [r for r in rows if r["tier"] == tier]
        if rs:
            summary[f"tier_{tier}"] = summarise(rs)
    for g in GUESTS:
        summary[f"guests_{g}"] = summarise([r for r in rows if r["guests"] == g])
    parse_ok = sum(1 for r in rows if r["gba"].get("parsed", {}).get("guests") == r["guests"]
                   and abs((r["gba"]["parsed"].get("budget") or 0) - r["budget"]) <= 0.01 * r["budget"]
                   and (r["gba"]["parsed"].get("kind") == r["kind"]))
    summary["parse_exact_pct"] = round(100 * parse_ok / len(rows), 1)
    summary["errors"] = sum(1 for r in rows if r["gba"]["status"] == "error")
    summary["wall_seconds"] = round(time.perf_counter() - t_all, 1)
    (out / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    print(json.dumps(summary["overall"], indent=1))
    print("parse_exact_pct", summary["parse_exact_pct"], "errors", summary["errors"])


if __name__ == "__main__":
    main()
