import os
import shutil
import sqlite3
from contextlib import closing
from datetime import date, datetime, timezone
from pathlib import Path

from cryptography.fernet import Fernet

from app.config import settings

BACKEND_ROOT = Path(__file__).resolve().parents[2]


def resolve_path(path: str) -> Path:
    candidate = Path(path)
    return candidate if candidate.is_absolute() else BACKEND_ROOT / candidate


def _load_key() -> bytes:
    if settings.pii_key:
        return settings.pii_key.encode()
    key_file = resolve_path(settings.pii_key_file)
    if key_file.exists():
        return key_file.read_bytes().strip()
    key_file.parent.mkdir(parents=True, exist_ok=True)
    key = Fernet.generate_key()
    key_file.write_bytes(key)
    try:
        os.chmod(key_file, 0o600)
    except OSError:
        pass
    return key


class PiiVault:
    def __init__(self, db_path: Path | None = None, key: bytes | None = None, output_dir: Path | None = None):
        self.db_path = db_path or resolve_path(settings.pii_db_path)
        self.output_dir = output_dir or resolve_path(settings.output_dir)
        self.fernet = Fernet(key or _load_key())
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as conn, conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS entries (request_id TEXT, path TEXT, ciphertext BLOB, updated_at TEXT, "
                "PRIMARY KEY (request_id, path))"
            )
            conn.execute("CREATE TABLE IF NOT EXISTS retention (request_id TEXT PRIMARY KEY, delete_after TEXT)")

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.db_path)

    def put(self, request_id: str, values: dict[str, str]) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with closing(self._connect()) as conn, conn:
            for path, value in values.items():
                if value:
                    conn.execute(
                        "INSERT OR REPLACE INTO entries VALUES (?, ?, ?, ?)",
                        (request_id, path, self.fernet.encrypt(value.encode()), now),
                    )
                else:
                    conn.execute("DELETE FROM entries WHERE request_id = ? AND path = ?", (request_id, path))

    def get_all(self, request_id: str) -> dict[str, str]:
        with closing(self._connect()) as conn:
            rows = conn.execute("SELECT path, ciphertext FROM entries WHERE request_id = ?", (request_id,)).fetchall()
        return {path: self.fernet.decrypt(blob).decode() for path, blob in rows}

    def raw_rows(self, request_id: str) -> list[tuple[str, bytes]]:
        with closing(self._connect()) as conn:
            return conn.execute("SELECT path, ciphertext FROM entries WHERE request_id = ?", (request_id,)).fetchall()

    def set_retention(self, request_id: str, delete_after: date) -> None:
        with closing(self._connect()) as conn, conn:
            conn.execute("INSERT OR REPLACE INTO retention VALUES (?, ?)", (request_id, delete_after.isoformat()))

    def retention(self, request_id: str) -> str | None:
        with closing(self._connect()) as conn:
            row = conn.execute("SELECT delete_after FROM retention WHERE request_id = ?", (request_id,)).fetchone()
        return row[0] if row else None

    def delete(self, request_id: str) -> None:
        with closing(self._connect()) as conn, conn:
            conn.execute("DELETE FROM entries WHERE request_id = ?", (request_id,))
            conn.execute("DELETE FROM retention WHERE request_id = ?", (request_id,))
        shutil.rmtree(self.output_dir / request_id, ignore_errors=True)

    def purge_expired(self, today: date | None = None) -> list[str]:
        today = today or date.today()
        with closing(self._connect()) as conn:
            expired = [r[0] for r in conn.execute(
                "SELECT request_id FROM retention WHERE delete_after < ?", (today.isoformat(),)
            ).fetchall()]
        for request_id in expired:
            self.delete(request_id)
        return expired


_vault: PiiVault | None = None


def get_vault() -> PiiVault:
    global _vault
    if _vault is None:
        _vault = PiiVault()
    return _vault


def set_vault(vault: PiiVault | None) -> None:
    global _vault
    _vault = vault
