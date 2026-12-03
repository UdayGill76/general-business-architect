"""Keeps plans across backend restarts. The in-memory dict in store.py stays the
working copy; every write to it is also saved here, and saved plans are loaded back
on startup. Plans can hold guest names, so each one is stored encrypted with the
same Fernet key as the PII vault (app/pii/vault.py), never as readable JSON.
"""

import logging
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from pydantic import TypeAdapter

from app.config import settings
from app.models.state import GBAState
from app.pii.vault import get_vault, resolve_path

logger = logging.getLogger(__name__)
_ADAPTER = TypeAdapter(GBAState)


def _db_path() -> Path:
    path = resolve_path(settings.plans_db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(_db_path())
    conn.execute("CREATE TABLE IF NOT EXISTS plans (request_id TEXT PRIMARY KEY, updated_at TEXT, blob BLOB)")
    return conn


def save(request_id: str, state: GBAState) -> None:
    if not settings.persist_plans:
        return
    try:
        blob = get_vault().fernet.encrypt(_ADAPTER.dump_json(state))
        with _connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO plans VALUES (?, ?, ?)",
                (request_id, datetime.now(timezone.utc).isoformat(), blob),
            )
    except Exception:
        logger.exception("Could not save plan %s; it stays in memory only.", request_id)


def delete(request_id: str) -> None:
    if not settings.persist_plans:
        return
    with _connect() as conn:
        conn.execute("DELETE FROM plans WHERE request_id = ?", (request_id,))


def load_all() -> dict[str, GBAState]:
    if not settings.persist_plans or not _db_path().exists():
        return {}
    plans: dict[str, GBAState] = {}
    fernet = get_vault().fernet
    with _connect() as conn:
        rows = conn.execute("SELECT request_id, blob FROM plans ORDER BY updated_at").fetchall()
    for request_id, blob in rows:
        try:
            plans[request_id] = _ADAPTER.validate_json(fernet.decrypt(blob))
        except Exception:
            logger.warning("Skipping saved plan %s: it no longer matches the current plan format.", request_id)
    return plans


class PersistentPlans(dict):
    """A dict whose writes are also saved to disk."""

    def __setitem__(self, request_id: str, state: GBAState) -> None:
        super().__setitem__(request_id, state)
        save(request_id, state)

    def __delitem__(self, request_id: str) -> None:
        super().__delitem__(request_id)
        delete(request_id)

    def load(self) -> int:
        saved = load_all()
        for request_id, state in saved.items():
            super().__setitem__(request_id, state)
        return len(saved)
