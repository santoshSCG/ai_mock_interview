"""SQLite implementation. One row per interview; the session is stored as JSON."""

import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from app.models.interview import InterviewSession

_SCHEMA = """
CREATE TABLE IF NOT EXISTS interviews (
    id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    data TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_interviews_created_at ON interviews (created_at);
"""


class SqliteInterviewRepository:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._path = path
        self._lock = threading.Lock()
        with self._connect() as conn:
            conn.executescript(_SCHEMA)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            conn = sqlite3.connect(self._path)
            try:
                with conn:
                    yield conn
            finally:
                conn.close()

    def add(self, session: InterviewSession) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO interviews (id, created_at, data) VALUES (?, ?, ?)",
                (session.id, session.created_at.isoformat(), session.model_dump_json()),
            )

    def get(self, session_id: str) -> InterviewSession | None:
        with self._connect() as conn:
            row = conn.execute("SELECT data FROM interviews WHERE id = ?", (session_id,)).fetchone()
        return InterviewSession.model_validate_json(row[0]) if row else None

    def save(self, session: InterviewSession) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE interviews SET data = ? WHERE id = ?",
                (session.model_dump_json(), session.id),
            )

    def delete(self, session_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM interviews WHERE id = ?", (session_id,))
        return cur.rowcount > 0

    def delete_older_than(self, cutoff: datetime) -> int:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM interviews WHERE created_at < ?", (cutoff.isoformat(),))
        return cur.rowcount
