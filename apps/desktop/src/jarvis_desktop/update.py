"""New versions of JARVIS for this PC.

A small one (0.14.1 after 0.14.0) installs itself while nobody uses JARVIS. A big one waits
for the Update button. Both come from this project's releases on GitHub, over HTTPS, and
start only when they match the checksum published there, as with scripts/windows/install.ps1.
The Microsoft Store updates its own version; this file does nothing there.
"""

from __future__ import annotations

import hashlib
import logging
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

import httpx

from jarvis_desktop import __version__, proxy
from jarvis_desktop.tools import package

log = logging.getLogger(__name__)

RELEASES = "https://github.com/ampfibi1/Jarvis/releases"
SETUP, SUMS = "JARVIS-Setup.exe", "SHA256SUMS.txt"
HOSTS = ("github.com", ".githubusercontent.com")  # where GitHub keeps the files
LARGEST = 400_000_000
FOLDER = "jarvis-update-"
FIRST_LOOK, NEXT_LOOK = 30, 6 * 3600  # seconds after the start, and after the last look
QUIET = 120  # so many seconds without anybody using JARVIS before it installs a small one
TRIED = "update-tried.txt"  # in the data folder: the version that was to install itself

Version = tuple[int, int, int]
Kind = Literal["installed", "portable", "store", "source"]


class UpdateError(Exception):
    """The message is for the user."""


@dataclass(frozen=True)
class Update:
    version: str
    small: bool  # nothing to decide or to learn: it may install itself


def parse(text: str) -> Version | None:
    found = re.fullmatch(r"v?(\d{1,4})\.(\d{1,4})\.(\d{1,4})", text)
    return (int(found[1]), int(found[2]), int(found[3])) if found else None


def compare(newest: str, mine: str = __version__) -> Update | None:
    """What the newest version means for this one; None: nothing to do."""
    there, here = parse(newest), parse(mine)
    if there is None or here is None or there <= here:
        return None
    return Update(".".join(map(str, there)), small=there[:2] == here[:2])


def kind() -> Kind:
    """How JARVIS came to this PC. Only an installed one can replace itself."""
    if package.is_packaged():
        return "store"
    if not getattr(sys, "frozen", False):
        return "source"
    return "installed" if (Path(sys.executable).parent / "unins000.exe").exists() else "portable"


def _ours(url: httpx.URL) -> bool:
    host = url.host
    return url.scheme == "https" and (host == HOSTS[0] or host.endswith(HOSTS[1]))


def _check_address(request: httpx.Request) -> None:
    """Also for every address that GitHub sends us on to."""
    if not _ours(request.url):
        raise UpdateError("The update is not where it should be. Nothing was installed.")


def _web(transport: httpx.BaseTransport | None) -> httpx.Client:
    return httpx.Client(
        transport=transport,
        timeout=30,
        trust_env=proxy.usable(),
        event_hooks={"request": [_check_address]},
    )


def look(transport: httpx.BaseTransport | None = None) -> Update | None:
    """Ask GitHub for the newest version. It learns nothing but that somebody asks."""
    with _web(transport) as web:
        answer = web.head(f"{RELEASES}/latest")  # it answers with the address of the newest
    name = urlsplit(answer.headers.get("location", "")).path.rpartition("/tag/")[2]
    return compare(name)


def tidy(folder: Path | None = None) -> None:
    """Remove the installers of earlier updates."""
    for old in (folder or Path(tempfile.gettempdir())).glob(f"{FOLDER}*"):
        shutil.rmtree(old, ignore_errors=True)


def download(update: Update, transport: httpx.BaseTransport | None = None) -> Path:
    """The installer, compared with its checksum. Takes as long as the internet needs."""
    tidy()
    folder = Path(tempfile.mkdtemp(prefix=FOLDER))
    setup = folder / SETUP
    base = f"{RELEASES}/download/v{update.version}"
    try:
        with _web(transport) as web:
            sums = web.get(f"{base}/{SUMS}", follow_redirects=True).raise_for_status().text
            wanted = re.findall(rf"^([0-9a-f]{{64}}) [ *]{re.escape(SETUP)}\s*$", sums, re.M)
            if len(wanted) != 1:
                raise UpdateError("The update has no checksum. Nothing was installed.")
            digest, size = hashlib.sha256(), 0
            with web.stream("GET", f"{base}/{SETUP}", follow_redirects=True) as answer:
                answer.raise_for_status()
                with setup.open("wb") as out:
                    for part in answer.iter_bytes(1 << 18):
                        size += len(part)
                        if size > LARGEST:
                            raise UpdateError("The update is too large. Nothing was installed.")
                        digest.update(part)
                        out.write(part)
        if digest.hexdigest() != wanted[0]:
            raise UpdateError("The update does not match its checksum. Nothing was installed.")
    except (httpx.HTTPError, OSError) as e:
        shutil.rmtree(folder, ignore_errors=True)
        log.warning("no update: %s", type(e).__name__)
        raise UpdateError(
            "The update could not be downloaded. Check the internet connection."
        ) from e
    except UpdateError:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    return setup


def install(
    setup: Path, by_itself: bool, run: Callable[..., subprocess.Popen[bytes]] = subprocess.Popen
) -> None:
    """Setup closes JARVIS, replaces it and opens it again, so this normally never returns.

    Raises UpdateError when Setup ends and JARVIS is still here."""
    how = ["/VERYSILENT", "/UNSEEN=yes"] if by_itself else ["/SILENT"]
    try:
        code = run([str(setup), *how, "/SUPPRESSMSGBOXES", "/NORESTART"]).wait(timeout=600)
    except (OSError, subprocess.TimeoutExpired) as e:
        log.warning("the installer did not run: %r", e)
        raise UpdateError("Windows did not run the installer.") from e
    log.warning("the installer ended with code %s and JARVIS still runs", code)
    raise UpdateError("The update was not installed.")


def was_tried(data_dir: Path, version: str) -> bool:
    """It was to install itself already and is not here: from now on the user decides."""
    try:
        return (data_dir / TRIED).read_text(encoding="utf-8").strip() == version
    except (OSError, ValueError):
        return False


def remember(data_dir: Path, version: str) -> None:
    (data_dir / TRIED).write_text(version, encoding="utf-8")


class Updates:
    """Looks now and then, and installs. The window asks what to show."""

    def __init__(self, data_dir: Path, by_itself: Callable[[], bool], how: Kind) -> None:
        self.found: Update | None = None
        self.busy = False
        self.how = how
        self._data_dir, self._by_itself = data_dir, by_itself
        self._lock = threading.Lock()
        self._next_look = time.monotonic() + FIRST_LOOK
        self._used = time.monotonic()

    def used(self) -> None:
        """Somebody uses JARVIS now: the window is open, a phone is here, a task runs."""
        self._used = time.monotonic()

    def _quiet(self) -> bool:
        return time.monotonic() - self._used >= QUIET

    def watch(self) -> None:
        """Runs in a thread of its own as long as JARVIS does."""
        while True:
            time.sleep(15)
            try:
                self.step()
            except Exception:
                log.exception("the look for updates failed")

    def step(self) -> None:
        if time.monotonic() >= self._next_look:
            self._next_look = time.monotonic() + NEXT_LOOK
            try:
                self.found = look()
            except (httpx.HTTPError, UpdateError) as e:
                log.info("no answer about updates: %s", type(e).__name__)
                self._next_look = time.monotonic() + 600
        found = self.found
        if found is None or not found.small or self.how != "installed":
            return
        if not self._by_itself() or not self._quiet() or was_tried(self._data_dir, found.version):
            return
        try:
            self.install(by_itself=True)
        except UpdateError as e:
            log.warning("a small update did not install itself: %s", e)

    def install(self, by_itself: bool = False) -> None:
        """Download and install what was found. Blocks; raises UpdateError."""
        found = self.found
        if found is None or not self._lock.acquire(blocking=False):
            return
        try:
            self.busy = not by_itself
            setup = download(found)
            if by_itself:
                if not self._quiet():
                    return  # somebody came back during the download: another time
                remember(self._data_dir, found.version)
            install(setup, by_itself)
        except OSError as e:  # the disk is full
            raise UpdateError("The update was not installed.") from e
        finally:
            self.busy = False
            self._lock.release()
