"""SQLite persistence for paired devices and task history (stdlib sqlite3)."""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS devices (
    device_id   TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    secret_hash TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    last_seen   TEXT,
    revoked_at  TEXT
);
CREATE TABLE IF NOT EXISTS tasks (
    task_id     TEXT PRIMARY KEY,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL,
    state       TEXT NOT NULL,
    body        TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS memories (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    fact        TEXT NOT NULL,
    created_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS routines (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL,
    request     TEXT NOT NULL,
    steps       TEXT NOT NULL,
    created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS tasks_created ON tasks(created_at);
"""


class Database:
    def __init__(self, path: Path | None) -> None:
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(
            str(path) if path else ":memory:", check_same_thread=False, isolation_level=None
        )
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        with self._lock:
            self._conn.executescript(SCHEMA)

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> list[sqlite3.Row]:
        with self._lock:
            return list(self._conn.execute(sql, params).fetchall())

    def try_execute(self, sql: str, params: tuple[Any, ...] = ()) -> None:
        """For what is only good to have. With a full disk, or while another program has the
        file open, JARVIS goes on without it: above all STOP must work."""
        try:
            self.execute(sql, params)
        except sqlite3.Error as e:
            log.warning("not saved", extra={"fields": {"error": str(e)}})

    # --- tasks ---------------------------------------------------------------
    def save_task(self, task: dict[str, Any]) -> None:
        self.try_execute(
            "INSERT INTO tasks(task_id, created_at, updated_at, state, body) VALUES (?,?,?,?,?) "
            "ON CONFLICT(task_id) DO UPDATE SET updated_at=excluded.updated_at, "
            "state=excluded.state, body=excluded.body",
            (
                task["task_id"],
                task["created_at"],
                task["updated_at"],
                task["state"],
                json.dumps(task, ensure_ascii=False),
            ),
        )

    def recent_tasks(self, limit: int = 20) -> list[dict[str, Any]]:
        rows = self.execute("SELECT body FROM tasks ORDER BY created_at DESC LIMIT ?", (limit,))
        return [json.loads(r["body"]) for r in rows]

    def close(self) -> None:
        with self._lock:
            self._conn.close()
