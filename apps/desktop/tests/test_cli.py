"""The command line, against a real agent with a fake desktop."""

# ruff: noqa: F811 - the imported fixture is used as an argument
from __future__ import annotations

import asyncio
import json
import os
import socket
import sys
import threading
import time
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from test_controller import agent  # noqa: F401  (fixture)

from jarvis_desktop import gui, main
from jarvis_desktop.client import AgentClient
from jarvis_desktop.config import Settings
from jarvis_desktop.link import channel
from jarvis_desktop.runtime import PortTakenError, Runtime, address_family, build_adapter
from jarvis_desktop.security import scope


@pytest.fixture(autouse=True)
def quiet(monkeypatch: pytest.MonkeyPatch) -> None:
    """The log would keep the output of one test, which is closed after it."""
    monkeypatch.setattr(main, "configure_logging", lambda _level: None)


def run(capsys: pytest.CaptureFixture[str], *args: str) -> tuple[int, str, str]:
    code = main.main(list(args))
    said = capsys.readouterr()
    return code, said.out, said.err


def test_commands_answer(agent, capsys, tmp_path) -> None:
    code, out, _ = run(capsys, "status")
    assert code == 0 and json.loads(out)["payload"]["state"] == "ready"
    for asked in ("tools", "devices", "tasks", "memories", "routines", "approvals"):
        assert run(capsys, asked)[0] == 0, asked
    for wrong in (["devices", "revoke"], ["memories", "forget"], ["routines", "run"]):
        assert run(capsys, *wrong)[0] == 2, wrong
    assert run(capsys, "invoke", "list_windows", "--args", "no")[0] == 2
    assert run(capsys, "approve", "x")[0] == 1

    picture = tmp_path / "shot.png"
    assert run(capsys, "screenshot", "--out", str(picture))[0] == 0
    assert picture.read_bytes().startswith(b"\x89PNG")
    code, _, err = run(capsys, "screenshot", "--out", str(tmp_path / "nowhere" / "shot.png"))
    assert code == 1 and "could not save" in err

    assert run(capsys, "stop")[0] == 0
    assert run(capsys, "invoke", "list_windows")[0] == 1
    assert run(capsys, "resume")[0] == 0


def test_a_command_says_when_jarvis_is_not_there(monkeypatch, capsys, tmp_path) -> None:
    """After a crash the token file is still there."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    monkeypatch.setenv("JARVIS_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("JARVIS_PORT", str(port))
    assert run(capsys, "status")[0] == 2
    (tmp_path / "session.token").write_text("old")
    for asked in (["status"], ["task", "open notepad"], ["pair"]):
        code, _, err = run(capsys, *asked)
        assert code == 2 and "not running" in err


@pytest.fixture
def stranger() -> Any:
    """Another program on the port, which does not speak HTTP."""
    with socket.create_server(("127.0.0.1", 0)) as server:

        def answer() -> None:
            while True:
                try:
                    c, _ = server.accept()
                except OSError:
                    return
                with c:
                    c.recv(1000)
                    c.sendall(b"220 mail.example ready\r\n")

        threading.Thread(target=answer, daemon=True).start()
        yield server.getsockname()[1]


def test_another_program_on_the_port(stranger: int, tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path, port=stranger)
    assert gui._port_owner(settings) == "other"
    with pytest.raises(OSError, match="not JARVIS"):
        AgentClient(settings, token="t").status()


def test_a_second_start_leaves_the_first_alone(agent, capsys) -> None:
    """It once took the token file away, so that no command reached JARVIS any more."""
    c, runtime = agent
    token = runtime.token_path.read_text()
    with pytest.raises(PortTakenError):
        Runtime(c.settings, use_fake=True)
    assert runtime.token_path.read_text() == token
    code, _, err = run(capsys, "serve", "--fake")
    assert code == 2 and "already running" in err
    assert run(capsys, "status")[0] == 0


def _followed(monkeypatch: pytest.MonkeyPatch, statuses: list[dict[str, Any]], tasks: Any) -> int:
    monkeypatch.setattr("time.sleep", lambda _s: None)
    left = iter(statuses)

    def request(_method: str, path: str) -> tuple[int, Any]:
        return 200, {"tasks": tasks} if path.startswith("/v1/tasks") else {"payload": next(left)}

    client = SimpleNamespace(
        command=lambda *_a: (200, {"payload": {"task": {"task_id": "t"}}}), request=request
    )
    return main._run_task(client, "do it")


def _task(state: str, **more: Any) -> dict[str, Any]:
    return {"task_id": "t", "state": state, "steps": [], "message": None, **more}


def test_following_shows_every_question(monkeypatch, capsys) -> None:
    def asks(n: int) -> dict[str, Any]:
        a = {"approval_id": f"id-{n}", "task_id": "t", "description": f"Remember {n}"}
        return {"active_task": _task("awaiting_approval"), "pending_approvals": [a]}

    # The second one came within the same second as the first OK.
    done = {"active_task": _task("completed", message="All done")}
    assert _followed(monkeypatch, [asks(1), asks(1), asks(2), done], []) == 0
    out = capsys.readouterr().out
    assert out.count("APPROVAL NEEDED") == 2 and "approve id-2" in out

    def wonders(question: str) -> dict[str, Any]:
        return {"active_task": _task("needs_user_input", question=question)}

    failed = {"active_task": _task("failed")}
    assert _followed(monkeypatch, [wonders("Which?"), wonders("When?"), failed], []) == 1
    out = capsys.readouterr().out
    assert "Which?" in out and "When?" in out


def test_following_tells_the_end_when_another_task_came(monkeypatch, capsys) -> None:
    other = {"active_task": {**_task("planning"), "task_id": "other"}}
    ended = [_task("failed", message="No such file")]
    assert _followed(monkeypatch, [other], ended) == 1
    assert "No such file" in capsys.readouterr().out


@pytest.mark.parametrize(
    "answers",
    [["nobody", "silent", "ours"], ["silent", "silent", "silent", "ours"]],
)
def test_opening_the_window_twice_in_a_row(monkeypatch, tmp_path, answers: list[str]) -> None:
    """The second one waits until the first has started, and then shows its window."""
    asked = iter(answers)
    calls: list[str] = []
    with socket.create_server(("127.0.0.1", 0)) as first:
        monkeypatch.setenv("JARVIS_DATA_DIR", str(tmp_path))
        monkeypatch.setenv("JARVIS_PORT", str(first.getsockname()[1]))
        monkeypatch.setattr(gui, "_port_owner", lambda _s: next(asked, answers[-1]))
        monkeypatch.setattr(gui, "_redirect_stdio", lambda _d: None)
        monkeypatch.setattr(gui, "configure_logging", lambda _l: None)
        monkeypatch.setattr(gui.time, "sleep", lambda _s: None)
        monkeypatch.setattr(gui.sys, "platform", "win32")
        show = SimpleNamespace(send=lambda _port: calls.append("show") or True)
        monkeypatch.setattr(gui, "ShowRequest", show)
        monkeypatch.setattr(gui.tk, "Tk", lambda: SimpleNamespace(withdraw=lambda: None))
        monkeypatch.setattr(gui.messagebox, "showerror", lambda *_a: calls.append("problem"))
        monkeypatch.setattr("jarvis_desktop.tools.win32.set_dpi_awareness", lambda: "test")
        monkeypatch.setattr("jarvis_desktop.tools.win32.is_process_elevated", lambda: False)
        assert gui.main([]) == 0
    assert calls == ["show"]
    assert not (tmp_path / "session.token").exists()
    assert not (tmp_path / "settings.env").exists()


@pytest.mark.parametrize("owner", ["other", "silent", "nobody"])
def test_another_program_has_the_port(monkeypatch, tmp_path, owner: str) -> None:
    """JARVIS once never started then. "nobody": Windows itself keeps the port back."""
    monkeypatch.setattr(gui, "_port_owner", lambda _s: owner)
    monkeypatch.setattr(gui.time, "sleep", lambda _s: None)
    monkeypatch.setattr("jarvis_desktop.tools.win32.set_dpi_awareness", lambda: "test")
    monkeypatch.setattr("jarvis_desktop.tools.win32.is_process_elevated", lambda: False)
    monkeypatch.setattr("jarvis_desktop.security.secrets.get_api_keys", dict)
    fake = partial(build_adapter, True)
    monkeypatch.setattr("jarvis_desktop.runtime.build_adapter", lambda _f, *a: fake(*a))
    with socket.create_server(("127.0.0.1", 0)) as other:
        taken = other.getsockname()[1]
        runtime = gui._start(Settings(data_dir=tmp_path, port=taken, direct=False))
    try:
        assert runtime.settings.port != taken
        env = {"JARVIS_DATA_DIR": str(tmp_path)}
        assert Settings.from_env(env).port == runtime.settings.port  # kept for the next time
    finally:
        runtime._socket.close()


def test_jarvis_of_somebody_else_at_this_pc_is_not_ours(agent, tmp_path) -> None:
    c, _runtime = agent
    assert gui._port_owner(c.settings) == "ours"
    theirs = Settings(data_dir=tmp_path / "me", port=c.settings.port)
    assert gui._port_owner(theirs) == "other"  # never started here: no token
    theirs.data_dir.mkdir()
    (theirs.data_dir / "session.token").write_text("old")
    assert gui._port_owner(theirs) == "other"


@pytest.mark.parametrize("host", ["127.0.0.2", "::1"])
def test_every_address_of_this_pc_works(monkeypatch, capsys, tmp_path, host: str) -> None:
    """JARVIS_BIND_HOST allows these; the parts of JARVIS must use it too."""
    try:
        with socket.create_server((host, 0), family=address_family(host)) as s:
            port = s.getsockname()[1]
    except OSError:
        pytest.skip("this PC does not have the address")
    monkeypatch.setenv("JARVIS_BIND_HOST", host)
    monkeypatch.setenv("JARVIS_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("JARVIS_PORT", str(port))
    monkeypatch.setenv("JARVIS_DIRECT", "false")
    monkeypatch.setattr("jarvis_desktop.security.secrets.get_api_keys", dict)
    settings = Settings.from_env()
    runtime = Runtime(settings, use_fake=True)
    thread = threading.Thread(target=runtime.run, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 10
        while not gui._already_running(settings):
            assert time.monotonic() < deadline, "the window does not find JARVIS"
            time.sleep(0.05)
        assert run(capsys, "status")[0] == 0
        # What a phone asks comes through the link.
        answer = asyncio.run(channel._http(runtime.link.api, "GET", "/v1/healthz", {}, b""))
        assert channel.unpack(answer)[0]["status"] == 200
        page = f"http://{settings.address}"
        assert scope._site(page)[0] in runtime.state.tasks.own_pages
    finally:
        runtime.request_exit()
        thread.join(timeout=10)


def test_an_id_from_the_command_line_is_only_an_id(agent, capsys) -> None:
    for wrong in ("a b", "ü", "x/../y", "a?b", "a\nb"):
        code, out, err = run(capsys, "devices", "revoke", wrong)
        assert code == 1 and not err, wrong
        assert "not JARVIS" not in out


def _start_window_again(monkeypatch, tmp_path, *args: str, found: list[bool]) -> tuple[int, list]:
    said: list[str] = []
    answers = iter(found)
    monkeypatch.setenv("JARVIS_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(gui, "_port_owner", lambda _s: "ours")
    monkeypatch.setattr(gui, "_redirect_stdio", lambda _d: None)
    monkeypatch.setattr(gui, "configure_logging", lambda _l: None)
    monkeypatch.setattr(gui.time, "sleep", lambda _s: None)
    monkeypatch.setattr(gui.sys, "platform", "win32")
    show = SimpleNamespace(send=lambda _port: next(answers, found[-1]))
    monkeypatch.setattr(gui, "ShowRequest", show)
    monkeypatch.setattr(gui.tk, "Tk", lambda: SimpleNamespace(withdraw=lambda: None))
    monkeypatch.setattr(gui.messagebox, "showinfo", lambda _t, text: said.append(text))
    return gui.main(list(args)), said


def test_opening_jarvis_while_another_windows_user_has_it_open(monkeypatch, tmp_path) -> None:
    """Nothing at all happened: the running one cannot show its window to this user."""
    code, said = _start_window_again(monkeypatch, tmp_path, found=[False])
    assert code == 0 and "account or without its window" in said[0]
    # Not at every sign-in, where nobody asked for it.
    assert _start_window_again(monkeypatch, tmp_path, "--minimized", found=[False]) == (0, [])
    # The first one is still building its window.
    assert _start_window_again(monkeypatch, tmp_path, found=[False, False, True]) == (0, [])


@pytest.mark.skipif(sys.platform != "win32", reason="Windows events")
def test_the_running_window_is_asked_to_show_itself() -> None:
    port = 100_000 + os.getpid()
    assert not gui.ShowRequest.send(port)
    running = gui.ShowRequest(port)
    assert not running.asked()
    assert gui.ShowRequest.send(port)
    assert running.asked() and not running.asked()


def test_the_log_of_the_window_does_not_grow_for_ever(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(gui, "LOG_MAX", 100)
    log = tmp_path / "logs" / "jarvis-window.log"
    log.parent.mkdir()
    for size, left in ((50, 50), (500, 0)):
        log.write_bytes(b"x" * size)
        monkeypatch.setattr(sys, "stdout", None)
        monkeypatch.setattr(sys, "stderr", None)
        gui._redirect_stdio(tmp_path)
        stream = sys.stderr
        monkeypatch.undo()
        monkeypatch.setattr(gui, "LOG_MAX", 100)
        assert stream is not None
        stream.close()
        assert log.stat().st_size == left
    assert (log.parent / "jarvis-window.old.log").stat().st_size == 500
