"""Routines: the steps of a finished task, kept under a name to run again.

They stay on this PC. The idea comes from Opensky's saved workflows
(https://github.com/saadkamal/opensky, MIT); see THIRD_PARTY_NOTICES.md.
"""

from __future__ import annotations

import json
import unicodedata
from datetime import UTC, datetime
from typing import Any

from jarvis_desktop.storage.database import Database

MAX_ROUTINES = 50
MAX_NAME = 60


class RoutineError(ValueError):
    pass


def tidy_name(name: str) -> str:
    """Single spaces and no closing punctuation, as people write and dictate names."""
    name = " ".join(unicodedata.normalize("NFC", name).split())
    name = name.strip(" .!?\"'“”«»。！？।")  # noqa: RUF001 - closing marks of many scripts
    if not 2 <= len(name) <= MAX_NAME or any(unicodedata.category(c) == "Cc" for c in name):
        raise RoutineError(f"a routine needs a name of 2 to {MAX_NAME} characters")
    return name


class RoutineStore:
    def __init__(self, db: Database) -> None:
        self._db = db

    def all(self) -> list[dict[str, Any]]:
        rows = self._db.execute("SELECT id, name, request, steps, created_at FROM routines")
        found = [{**dict(r), "steps": json.loads(r["steps"])} for r in rows]
        return sorted(found, key=lambda r: str(r["name"]).casefold())

    def public(self) -> list[dict[str, Any]]:
        """For phones: what each routine does, without the texts it types."""
        return [
            {
                "routine_id": r["id"],
                "name": r["name"],
                "request": r["request"],
                "steps": [s.get("say") or s["description"] for s in r["steps"]],
            }
            for r in self.all()
        ]

    def get(self, routine_id: int) -> dict[str, Any] | None:
        return next((r for r in self.all() if r["id"] == routine_id), None)

    def find(self, name: str) -> dict[str, Any] | None:
        return next((r for r in self.all() if r["name"].casefold() == name.casefold()), None)

    def save(self, name: str, request: str, steps: list[dict[str, Any]]) -> int:
        """Keep these steps; a routine with the same name is replaced."""
        name = tidy_name(name)
        if not steps:
            raise RoutineError("this task has no steps that can be repeated")
        body = json.dumps(steps, ensure_ascii=False)
        old = self.find(name)
        if old is not None:
            self._db.execute(
                "UPDATE routines SET name = ?, request = ?, steps = ? WHERE id = ?",
                (name, request, body, old["id"]),
            )
            return int(old["id"])
        if len(self.all()) >= MAX_ROUTINES:
            raise RoutineError(f"there are already {MAX_ROUTINES} routines; delete one first")
        self._db.execute(
            "INSERT INTO routines(name, request, steps, created_at) VALUES (?, ?, ?, ?)",
            (name, request, body, datetime.now(UTC).isoformat()),
        )
        return int(self._db.execute("SELECT MAX(id) AS id FROM routines")[0]["id"])

    def delete(self, routine_id: int) -> bool:
        if self.get(routine_id) is None:
            return False
        self._db.execute("DELETE FROM routines WHERE id = ?", (routine_id,))
        return True
