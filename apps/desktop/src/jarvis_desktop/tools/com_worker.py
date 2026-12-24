"""One background thread for Windows COM (UI Automation, the app list).

COM objects belong to the thread that made them, and a hung program can block
an accessibility call for a long time. So every COM call runs on this thread and
callers wait only up to a timeout; while a call is stuck, new ones are refused.
"""

from __future__ import annotations

import logging
import queue
import threading
from collections.abc import Callable
from concurrent.futures import Future
from typing import Any, TypeVar

log = logging.getLogger(__name__)

T = TypeVar("T")


class ComBusyError(RuntimeError):
    """The previous COM call has not finished yet."""


class ComWorker:
    def __init__(self) -> None:
        self._jobs: queue.Queue[tuple[Callable[[], Any], Future[Any]]] = queue.Queue()
        self._pending: Future[Any] | None = None
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None

    def call(self, fn: Callable[[], T], timeout_s: float) -> T:
        """Run ``fn`` on the COM thread. Raises TimeoutError or ComBusyError."""
        with self._lock:
            if self._pending is not None and not self._pending.done():
                raise ComBusyError("an earlier accessibility call is still running")
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, name="jarvis-com", daemon=True)
                self._thread.start()
            future: Future[T] = Future()
            self._pending = future
            self._jobs.put((fn, future))
        return future.result(timeout=timeout_s)

    def _run(self) -> None:
        while True:
            fn, future = self._jobs.get()
            try:
                future.set_result(fn())
            except BaseException as e:  # handed to the caller, never lost
                future.set_exception(e)
