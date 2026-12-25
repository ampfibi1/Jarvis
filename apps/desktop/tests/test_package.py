"""Starting programs from the Microsoft Store version."""

import sys
import time
from pathlib import Path

import pytest

from jarvis_desktop.tools import package

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="needs Windows")


def written(path: Path) -> str:
    for _ in range(100):
        if path.exists() and (text := path.read_text(encoding="utf8")).endswith("."):
            return text
        time.sleep(0.1)
    raise AssertionError("the program did not run")


@pytest.mark.parametrize("start", [package.start, package.start_outside])
def test_a_program_gets_exactly_its_arguments_and_folder(start, tmp_path: Path) -> None:
    out = tmp_path / "with space.txt"
    code = (
        "import os,sys;open(sys.argv[1],'w').write(f'{sys.argv[2]}|{os.getcwd()}|{os.getpid()}.')"
    )
    # sys._base_executable: the program in a venv only starts another one
    url = 'https://example.com/?a=1&b="2" 3'
    exe = getattr(sys, "_base_executable", sys.executable)
    pid = start([exe, "-c", code, str(out), url], cwd=tmp_path, flags=0x08000000)
    assert written(out) == f"{url}|{tmp_path}|{pid}."


def test_a_missing_program_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        package.start_outside([str(tmp_path / "none.exe")])


def test_here_jarvis_is_not_a_store_app() -> None:
    assert not package.is_packaged()


def test_pages_open_outside_the_package(monkeypatch) -> None:
    opened: list[object] = []
    monkeypatch.setattr(package, "start", lambda argv: opened.append(argv))
    monkeypatch.setattr(package.webbrowser, "open", opened.append)
    package.open_page("https://example.com/a?b=1")
    monkeypatch.setattr(package, "family_name", lambda: "JARVIS_x")
    package.open_page("https://example.com/a?b=1")
    assert opened[0] == "https://example.com/a?b=1"
    assert opened[1][0].lower().endswith(r"\explorer.exe")  # type: ignore[index]
    assert opened[1][1:] == ["https://example.com/a?b=1"]  # type: ignore[index]
