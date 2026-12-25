"""SQLite persistence for paired devices and task history (stdlib sqlite3)."""

from __future__ import annotations

import contextlib
import json
import logging
import os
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


def _open(name: str, wait_s: float) -> sqlite3.Connection:
    conn = sqlite3.connect(name, timeout=wait_s, check_same_thread=False, isolation_level=None)
    try:
        conn.row_factory = sqlite3.Row
        conn.executescript(SCHEMA)
        found = conn.execute("PRAGMA quick_check(1)").fetchone()[0]
        if found != "ok":
            raise sqlite3.DatabaseError(found)
    except BaseException:
        conn.close()
        raise
    return conn


class Database:
    def __init__(self, path: Path | None, wait_s: float = 5.0) -> None:
        self._lock = threading.Lock()
        if path is None:
            self._conn = _open(":memory:", wait_s)
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            self._conn = _open(str(path), wait_s)
        except sqlite3.OperationalError:  # locked, or a full disk: the file itself is good
            raise
        except sqlite3.DatabaseError as e:
            # Damaged, by a power cut or a bad disk. JARVIS must still start: phones have to
            # be paired again, and the old file stays next to the new one.
            log.warning("the database is damaged, starting a new one: %s", e)
            os.replace(path, path.with_name(path.name + ".damaged"))
            for rest in ("-journal", "-wal", "-shm"):  # would be taken for the new one's
                with contextlib.suppress(FileNotFoundError):
                    path.with_name(path.name + rest).unlink()
            self._conn = _open(str(path), wait_s)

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
