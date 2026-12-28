"""When the English listener of this PC is fetched, loaded and let go.

Nobody ever waits for it. While its file is on the way, or the engine is loading, or if
either fails, the words go the usual way through the online service.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from pathlib import Path

from jarvis_desktop.voice import listener_file
from jarvis_desktop.voice.listener import Engine, Listener, Sentence, Vosk

log = logging.getLogger(__name__)

GETTING = "Getting the English listener (41 MB). Until then your words are written down online."
REST_AFTER_S = 300.0  # it takes about 120 MB of memory

Cancel = Callable[[], None]


def _later(seconds: float, ring: Callable[[], None]) -> Cancel:
    timer = threading.Timer(seconds, ring)
    timer.daemon = True
    timer.start()
    return timer.cancel


class PcListener:
    def __init__(
        self,
        data_dir: Path,
        language: Callable[[], str],
        book: Callable[[], dict[str, str]],
        folder: Callable[[Path], Path | None] = listener_file.folder,
        fetch: Callable[[Path], Path] = listener_file.fetch,
        load: Callable[[Path], Engine] = Vosk,
        later: Callable[[float, Callable[[], None]], Cancel] = _later,
    ) -> None:
        self._data_dir, self._language, self._book = data_dir, language, book
        self._folder, self._fetch, self._load, self._later = folder, fetch, load, later
        self._listener = Listener(self._engine, book)
        self._lock = threading.Lock()
        self._fetching = False
        self._cancel: Cancel | None = None

    @property
    def note(self) -> str | None:
        return GETTING if self._fetching and self._wanted() else None

    def begin(self) -> None:
        """A conversation begins."""
        with self._lock:
            if self._cancel is not None:
                self._cancel()
                self._cancel = None
            if not self._wanted():
                return
            if self._folder(self._data_dir) is None:
                if not self._fetching:
                    self._fetching = True
                    threading.Thread(target=self._get, name="jarvis-listener", daemon=True).start()
                return
        self._listener.wake()

    def sentence(self) -> Sentence | None:
        if not self._wanted() or self._folder(self._data_dir) is None:
            return None
        return self._listener.sentence()

    def end(self) -> None:
        """The conversation is over: give the memory back if no other begins soon."""
        with self._lock:
            if self._cancel is not None:
                self._cancel()
            self._cancel = self._later(REST_AFTER_S, self._listener.rest)

    def _wanted(self) -> bool:
        return self._language().split("-")[0] in ("", "en")

    def _engine(self) -> Engine:
        folder = self._folder(self._data_dir)
        if folder is None:
            raise FileNotFoundError
        return self._load(folder)

    def _get(self) -> None:
        try:
            self._fetch(self._data_dir)
        except Exception as e:  # no internet, no room: the next conversation tries again
            log.warning("the listener was not fetched: %s", type(e).__name__)
        else:
            with self._lock:
                talking = self._cancel is None
            if talking:  # else the next conversation loads it
                self._listener.wake()
        finally:
            self._fetching = False
