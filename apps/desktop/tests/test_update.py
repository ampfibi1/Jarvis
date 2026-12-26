"""New versions: found, checked and started only as they should be. Nothing is downloaded."""

from __future__ import annotations

import hashlib
import subprocess
import tempfile
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from jarvis_desktop import update
from jarvis_desktop.update import Update, UpdateError, Updates, compare

SETUP = b"MZ the installer"
SUM = hashlib.sha256(SETUP).hexdigest()


@pytest.fixture(autouse=True)
def _temp(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    monkeypatch.setattr("jarvis_desktop.proxy.usable", lambda: False)


def github(sums: str = f"{SUM}  JARVIS-Setup.exe\n", setup: bytes = SETUP, cdn: str = "") -> Any:
    cdn = cdn or "https://release-assets.githubusercontent.com/x"

    def answer(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/releases/latest"):
            return httpx.Response(302, headers={"location": f"{update.RELEASES}/tag/v9.1.0"})
        if url.endswith(update.SUMS):
            return httpx.Response(200, text=sums)
        if url.endswith(update.SETUP):
            return httpx.Response(302, headers={"location": cdn})
        return httpx.Response(200, content=setup)

    return httpx.MockTransport(answer)


@pytest.mark.parametrize(
    ("there", "here", "what"),
    [
        ("v0.14.1", "0.14.0", Update("0.14.1", small=True)),
        ("v0.15.0", "0.14.9", Update("0.15.0", small=False)),
        ("v1.0.0", "0.14.0", Update("1.0.0", small=False)),
        ("v0.14.10", "0.14.9", Update("0.14.10", small=True)),
        ("v0.14.0", "0.14.0", None),
        ("v0.13.9", "0.14.0", None),
        ("../evil", "0.14.0", None),
        ("", "0.14.0", None),
    ],
)
def test_what_a_version_means(there: str, here: str, what: Update | None) -> None:
    assert compare(there, here) == what


def test_the_newest_version_is_found() -> None:
    assert update.look(github()) == Update("9.1.0", small=False)


def test_an_installer_with_the_right_checksum_is_kept(tmp_path: Path) -> None:
    old = tmp_path / f"{update.FOLDER}old"
    old.mkdir()
    setup = update.download(Update("9.1.0", False), github())
    assert setup.read_bytes() == SETUP and setup.name == "JARVIS-Setup.exe"
    assert not old.exists()


@pytest.mark.parametrize(
    "web",
    [
        github(setup=b"MZ something else"),
        github(sums=""),
        github(sums=f"{SUM}  Other-JARVIS-Setup.exe\n"),
        github(cdn="https://evil.example/x"),
        github(cdn="http://release-assets.githubusercontent.com/x"),
        github(cdn="https://githubusercontent.com.evil.example/x"),
    ],
)
def test_anything_else_is_thrown_away(web: Any, tmp_path: Path) -> None:
    with pytest.raises(UpdateError):
        update.download(Update("9.1.0", False), web)
    assert not list(tmp_path.glob(f"{update.FOLDER}*"))


def test_without_internet_it_says_so() -> None:
    def fail(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no", request=request)

    with pytest.raises(UpdateError, match="internet"):
        update.download(Update("9.1.0", False), httpx.MockTransport(fail))


@pytest.mark.parametrize(("by_itself", "unseen"), [(True, True), (False, False)])
def test_setup_runs_quietly_and_is_seen_only_after_a_click(by_itself: bool, unseen: bool) -> None:
    calls: list[list[str]] = []

    def run(argv: list[str]) -> Any:
        calls.append(argv)
        return SimpleNamespace(wait=lambda timeout: 1)

    with pytest.raises(UpdateError):  # JARVIS still runs: it did not work
        update.install(Path("Setup.exe"), by_itself, run)
    assert calls[0][0] == "Setup.exe" and "/SUPPRESSMSGBOXES" in calls[0]
    assert ("/UNSEEN=yes" in calls[0]) is unseen and ("/VERYSILENT" in calls[0]) is unseen


def test_an_installer_that_windows_refuses_is_no_crash() -> None:
    def run(_argv: list[str]) -> subprocess.Popen[bytes]:
        raise PermissionError("blocked")

    with pytest.raises(UpdateError, match="Windows"):
        update.install(Path("Setup.exe"), True, run)


def test_a_version_installs_itself_only_once(tmp_path: Path) -> None:
    assert not update.was_tried(tmp_path, "0.14.1")
    update.remember(tmp_path, "0.14.1")
    assert update.was_tried(tmp_path, "0.14.1") and not update.was_tried(tmp_path, "0.14.2")


def test_from_the_source_there_is_nothing_to_replace() -> None:
    assert update.kind() == "source"


class Clock:
    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.now = 1000.0
        monkeypatch.setattr(update, "time", SimpleNamespace(monotonic=lambda: self.now))


@pytest.fixture
def watched(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    """Updates that found a small one, with what would have been installed."""
    clock, done, wish = Clock(monkeypatch), [], [True]
    monkeypatch.setattr(update, "look", lambda: Update("0.14.1", small=True))
    monkeypatch.setattr(update, "download", lambda found: Path(found.version))
    monkeypatch.setattr(update, "install", lambda setup, alone: done.append((str(setup), alone)))
    made = Updates(tmp_path, lambda: wish[0], "installed")
    return SimpleNamespace(it=made, clock=clock, done=done, wish=wish)


def test_a_small_one_installs_itself_when_nobody_uses_jarvis(watched: Any) -> None:
    watched.it.step()
    assert watched.it.found is None  # not right at the start
    watched.clock.now += update.FIRST_LOOK
    watched.it.step()
    assert watched.it.found is not None and not watched.done  # JARVIS was just used
    watched.clock.now += update.QUIET
    watched.it.used()
    watched.it.step()
    assert not watched.done
    watched.clock.now += update.QUIET
    watched.it.step()
    assert watched.done == [("0.14.1", True)]
    watched.it.step()  # it is still here: that did not work, and is not tried for ever
    assert len(watched.done) == 1


def test_somebody_who_comes_during_the_download_is_not_interrupted(
    watched: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def slow(_found: Update) -> Path:
        watched.it.used()
        return Path("x")

    monkeypatch.setattr(update, "download", slow)
    watched.clock.now += 1000
    watched.it.step()
    assert not watched.done and not update.was_tried(tmp_path, "0.14.1")


def test_it_waits_for_the_button_when_it_should(
    watched: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    watched.wish[0] = False  # switched off in the settings
    watched.clock.now += 1000
    watched.it.step()
    assert not watched.done
    watched.wish[0] = True
    watched.it.how = "portable"
    watched.it.step()
    assert not watched.done
    watched.it.how = "installed"
    watched.it.found = Update("0.15.0", small=False)
    watched.it.step()
    assert not watched.done
    watched.it.install()  # the button
    assert watched.done == [("0.15.0", False)]


def test_without_an_answer_it_asks_again_later(
    watched: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked = []

    def nothing() -> None:
        asked.append(1)
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(update, "look", nothing)
    watched.clock.now += update.FIRST_LOOK
    watched.it.step()
    watched.it.step()
    watched.clock.now += 600
    watched.it.step()
    assert len(asked) == 2 and watched.it.found is None
