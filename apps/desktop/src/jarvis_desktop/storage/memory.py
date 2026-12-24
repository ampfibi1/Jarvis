"""Things the user asked JARVIS to remember, kept only on this PC."""

from __future__ import annotations

from datetime import UTC, datetime

from jarvis_desktop.storage.database import Database

MAX_MEMORIES = 50


class MemoryFullError(RuntimeError):
    pass


class MemoryStore:
    def __init__(self, db: Database) -> None:
        self._db = db

    def all(self) -> list[dict[str, object]]:
        rows = self._db.execute("SELECT id, fact, created_at FROM memories ORDER BY id")
        return [dict(r) for r in rows]

    def add(self, fact: str) -> int:
        fact = " ".join(fact.split())
        known = self.all()
        for m in known:
            if str(m["fact"]).casefold() == fact.casefold():
                return int(str(m["id"]))
        if len(known) >= MAX_MEMORIES:
            raise MemoryFullError(f"memory is full ({MAX_MEMORIES}); forget something first")
        self._db.execute(
            "INSERT INTO memories(fact, created_at) VALUES (?, ?)",
            (fact, datetime.now(UTC).isoformat()),
        )
        return int(self._db.execute("SELECT MAX(id) AS id FROM memories")[0]["id"])

    def forget(self, memory_id: int) -> bool:
        if not any(m["id"] == memory_id for m in self.all()):
            return False
        self._db.execute("DELETE FROM memories WHERE id = ?", (memory_id,))
        return True
