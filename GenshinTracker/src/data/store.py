"""SQLite status store for map markers."""

from __future__ import annotations

import sqlite3
import time
from pathlib import Path

STATUSES = ("unknown", "looted", "empty")


class Store:
    """Persists marker statuses in a SQLite database."""

    def __init__(self, db_path: Path | str):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.db_path)
        with self._conn:
            self._conn.execute(
                "CREATE TABLE IF NOT EXISTS marks ("
                "id INTEGER PRIMARY KEY, "
                "status TEXT NOT NULL, "
                "updated_at REAL NOT NULL"
                ")"
            )

    def get_status(self, mark_id: int) -> str:
        row = self._conn.execute(
            "SELECT status FROM marks WHERE id = ?", (mark_id,)
        ).fetchone()
        return row[0] if row else "unknown"

    def set_status(self, mark_id: int, status: str) -> None:
        if status not in STATUSES:
            raise ValueError(f"invalid status: {status!r}")
        with self._conn:
            self._conn.execute(
                "INSERT INTO marks (id, status, updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET status = excluded.status, "
                "updated_at = excluded.updated_at",
                (mark_id, status, time.time()),
            )

    def all_statuses(self) -> dict[int, str]:
        rows = self._conn.execute(
            "SELECT id, status FROM marks WHERE status != 'unknown'"
        ).fetchall()
        return {row[0]: row[1] for row in rows}

    def close(self) -> None:
        self._conn.close()
