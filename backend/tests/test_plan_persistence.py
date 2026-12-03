import sqlite3

from app import plan_persistence, store
from app.config import settings
from app.pii.vault import resolve_path
from app.models.schemas import PlanStatus


def _finished_plan():
    state = store.create_plan("Wedding in Patiala for 200 guests, budget 15 lakh")
    for _ in range(10):
        if state["status"] != PlanStatus.CHOOSING_VENDOR:
            break
        option = state["category_options"][0].vendor
        state = store.prepare_choose_vendor(state["request_id"], state["choosing_category"], option.id)
        for state in store.stream_chosen_graph(state["request_id"], state):
            pass
    return state


def test_plans_survive_a_restart():
    state = _finished_plan()
    request_id = state["request_id"]
    restored = plan_persistence.load_all()[request_id]
    assert restored["status"] == state["status"]
    assert restored["task_spec"] == state["task_spec"]
    assert restored["proposal"] == state["proposal"]
    assert [h.message for h in restored["history"]] == [h.message for h in state["history"]]


def test_saved_plans_are_encrypted_on_disk():
    state = store.create_plan("Wedding in Patiala for 200 guests, budget 15 lakh")
    with sqlite3.connect(resolve_path(settings.plans_db_path)) as conn:
        (blob,) = conn.execute("SELECT blob FROM plans WHERE request_id = ?", (state["request_id"],)).fetchone()
    assert b"Patiala" not in blob and b"wedding" not in blob.lower()


def test_store_reloads_saved_plans_into_memory():
    request_id = _finished_plan()["request_id"]
    store._PLANS.clear()
    assert store.load_saved_plans() >= 1
    assert store.get_plan(request_id)["request_id"] == request_id
