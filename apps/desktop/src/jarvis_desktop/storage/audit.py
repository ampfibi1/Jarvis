"""Append-only local audit trail (JSON lines, size-rotated).

Records *what* happened, never sensitive payloads: typed text is reduced to
its length, window titles are truncated, screenshots are never stored.
"""

from __future__ import annotations

import json
import logging
import logging.handlers
import os
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from jarvis_desktop.config import make_folder

TITLE_MAX = 40


# Validated argument keys whose values are safe to record verbatim.
SAFE_ARG_KEYS = frozenset(
    {
        "x",
        "y",
        "button",
        "count",
        "notches",
        "monitor",
        "app",
        "key",
        "keys",
        "expected_process",
        "element",
        "elements",
        "replace",
        "memory_id",
        "width",
        "height",
        "start",
    }
)


def redact_args(tool: str, args: dict[str, Any], verbose: bool = False) -> dict[str, Any]:
    """Redact everything except known-safe keys. Text becomes its length only."""
    out: dict[str, Any] = {}
    for key, value in args.items():
        if key in SAFE_ARG_KEYS or (verbose and key == "text"):
            out[key] = value
        elif isinstance(value, str):
            out[key] = {"redacted": True, "len": len(value)}
        else:
            out[key] = {"redacted": True}
    return out


def truncate_title(title: str | None) -> str | None:
    if title is None:
        return None
    return title if len(title) <= TITLE_MAX else title[: TITLE_MAX - 1] + "…"


class _Rotating(logging.handlers.RotatingFileHandler):
    """Goes on in the same file while another program has it open. Windows refuses to
    rename it then: the entry would be lost, and one of the old files with each try."""

    def doRollover(self) -> None:
        if self.stream:
            self.stream.close()
            self.stream = None  # the next entry opens it
        try:
            os.rename(self.baseFilename, self.baseFilename)  # changes nothing, only asks
        except OSError:
            return
        super().doRollover()


class AuditLog:
    def __init__(self, path: Path | None, verbose: bool = False) -> None:
        self.verbose = verbose
        self._lock = threading.Lock()
        self._logger = logging.getLogger(f"jarvis.audit.{id(self)}")
        self._logger.propagate = False
        self._logger.setLevel(logging.INFO)
        self.path = path
        self._handler: logging.Handler | None = None
        if path is not None:
            make_folder(path.parent)
            self._handler = _Rotating(path, maxBytes=5_000_000, backupCount=5, encoding="utf-8")
            self._handler.setFormatter(logging.Formatter("%(message)s"))
            self._logger.addHandler(self._handler)
        self.records: list[dict[str, Any]] = []  # in-memory tail for tests/status
        self._max_mem = 200

    def write(self, event: str, **fields: Any) -> None:
        record = {"ts": datetime.now(UTC).isoformat(), "event": event, **fields}
        with self._lock:
            self.records.append(record)
            if len(self.records) > self._max_mem:
                del self.records[: len(self.records) - self._max_mem]
            self._logger.info(json.dumps(record, ensure_ascii=False, default=str))

    def close(self) -> None:
        if self._handler is not None:
            self._logger.removeHandler(self._handler)
            self._handler.close()
