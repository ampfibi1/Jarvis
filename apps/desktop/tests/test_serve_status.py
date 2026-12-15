"""Phone access is 'on' only when Tailscale Serve really forwards to JARVIS."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import pytest

from jarvis_desktop import connect
from jarvis_desktop.setup_wizard import serve_forwards_to

ON = '{"TCP":{"443":{"HTTPS":true}},"Web":{"pc.tail1.ts.net:443":{"Handlers":{"/":{"Proxy":"http://127.0.0.1:8765"}}}}}'


@pytest.mark.parametrize(
    ("text", "port", "want"),
    [
        (ON, 8765, True),
        (ON, 9000, False),
        ("{}", 8765, False),
        ("", 8765, False),
        ("not json", 8765, False),
        (
            '{"Web":{"pc.tail1.ts.net:8443":{"Handlers":{"/":{"Proxy":"http://127.0.0.1:8765"}}}}}',
            8765,
            False,
        ),
        ('{"Web":{"pc.tail1.ts.net:443":{"Handlers":{"/":{"Path":"C:\\\\"}}}}}', 8765, False),
        (
            '{"Web":{"pc.tail1.ts.net:443":{"Handlers":{"/":{"Proxy":"http://localhost:8765/"}}}}}',
            8765,
            True,
        ),
    ],
)
def test_serve_forwards_to(text: str, port: int, want: bool) -> None:
    assert serve_forwards_to(text, port) is want


def _fake_run(outputs: dict[str, list[tuple[int, str]]]) -> Any:
    def run(argv: list[str], env: Any = None) -> subprocess.CompletedProcess[str]:
        key = " ".join(argv[1:3])
        rc, out = outputs[key].pop(0) if len(outputs[key]) > 1 else outputs[key][0]
        return subprocess.CompletedProcess(argv, rc, out, "")

    return run


def test_enable_serve_already_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("jarvis_desktop.setup_wizard._run", _fake_run({"serve status": [(0, ON)]}))
    assert connect.enable_serve(Path("ts.exe"), 8765).ok


def test_enable_serve_exit_zero_but_not_on_is_a_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _fake_run({"serve status": [(0, "{}")], "serve --bg": [(0, "something odd")]})
    monkeypatch.setattr("jarvis_desktop.setup_wizard._run", fake)
    monkeypatch.setattr("jarvis_desktop.connect._run", fake)
    r = connect.enable_serve(Path("ts.exe"), 8765)
    assert not r.ok
    assert "something odd" in r.message


def test_enable_serve_needs_approval_link(monkeypatch: pytest.MonkeyPatch) -> None:
    out = "Serve is not enabled on your tailnet.\nTo enable, visit:\n  https://login.tailscale.com/f/serve?node=abc\n"
    fake = _fake_run({"serve status": [(0, "{}")], "serve --bg": [(-1, out)]})
    monkeypatch.setattr("jarvis_desktop.setup_wizard._run", fake)
    monkeypatch.setattr("jarvis_desktop.connect._run", fake)
    r = connect.enable_serve(Path("ts.exe"), 8765)
    assert not r.ok
    assert r.link == "https://login.tailscale.com/f/serve?node=abc"


def test_enable_serve_succeeds_when_status_turns_on(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _fake_run({"serve status": [(0, "{}"), (0, ON)], "serve --bg": [(0, "")]})
    monkeypatch.setattr("jarvis_desktop.setup_wizard._run", fake)
    monkeypatch.setattr("jarvis_desktop.connect._run", fake)
    assert connect.enable_serve(Path("ts.exe"), 8765).ok
