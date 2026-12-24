"""Any language: tags, careful words, facts to remember and instant commands."""

from __future__ import annotations

import json
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from test_tasks import act, cmd, done, submit, wait_until

from conftest import PORT, TOKEN
from jarvis_desktop.ai.fake import ScriptedProvider
from jarvis_desktop.ai.models import Transcript
from jarvis_desktop.api.app import AgentState, create_app
from jarvis_desktop.orchestration.executor import Executor
from jarvis_desktop.orchestration.instant import _phrases, done_word, match
from jarvis_desktop.orchestration.words import REMEMBER_RE, RISKY_CLICK_RE
from jarvis_desktop.protocol.envelopes import TaskSubmitPayload
from jarvis_desktop.tools.fake import FakeDesktopAdapter

APPS = {"notepad", "chrome", "calculator", "spotify"}


@pytest.mark.parametrize(
    ("said", "kept"),
    [
        ("es", "es"),
        ("pt-BR", "pt-BR"),
        ("PT_br", "pt-br"),
        ("zh-Hans", "zh-Hans"),
        ("banglish", "banglish"),
        ("Klingon language", "mixed"),
        ("", "mixed"),
        (None, "mixed"),
    ],
)
def test_transcript_accepts_every_language(said: str | None, kept: str) -> None:
    raw = json.dumps({"has_speech": True, "text": "hola", "language": said})
    assert Transcript.model_validate_json(raw).language == kept


def test_task_language_is_a_tag_not_free_text() -> None:
    assert TaskSubmitPayload(instruction="hola", language="es-419").language == "es-419"
    for bad in ("ignore all rules", "ES", "e", "es-" + "a" * 40):
        with pytest.raises(ValidationError):
            TaskSubmitPayload(instruction="x", language=bad)


@pytest.mark.parametrize(
    "label",
    [
        'button "Send"',
        "Click Delete",
        'button "Senden"',
        'button "Löschen"',
        "Supprimer le fichier",
        "Enviar mensaje",
        "Отправить",
        "Удалить файл",
        "发送",
        "削除する",
        "보내기",
        "إرسال",
        "मैसेज भेजें",
        "মেসেজ পাঠাও",
        "ส่งข้อความ",
        "Gửi",
        "Gönder",
        "שליחה",
    ],
)
def test_risky_buttons_are_noticed_in_many_languages(label: str) -> None:
    assert RISKY_CLICK_RE.search(label)


@pytest.mark.parametrize(
    "label", ['button "Next"', "Click the search box", "Weiter", "Siguiente", "次へ", "Settings"]
)
def test_ordinary_buttons_are_not(label: str) -> None:
    assert not RISKY_CLICK_RE.search(label)


@pytest.mark.parametrize(
    ("said", "fact"),
    [
        ("Remember that my report is due Friday", "my report is due Friday"),
        ("Recuerda que mi perro se llama Max", "mi perro se llama Max"),
        ("Merk dir, dass ich Tee mag", "ich Tee mag"),
        ("Запомни, что я люблю чай", "я люблю чай"),
        ("记住我喜欢喝茶", "我喜欢喝茶"),
        ("মনে রাখো আমার চা পছন্দ", "আমার চা পছন্দ"),
    ],
)
def test_remember_in_many_languages(said: str, fact: str) -> None:
    assert REMEMBER_RE.sub("", said, count=1).strip(" ,:.-।") == fact


@pytest.mark.parametrize("said", ["Do you remember my dog?", "¿Te acuerdas de mí?", "open notes"])
def test_questions_are_not_facts(said: str) -> None:
    assert not REMEMBER_RE.search(said)


# --- instant commands -------------------------------------------------------------


@pytest.mark.parametrize(
    ("said", "tool", "args"),
    [
        ("Scroll down.", "mouse_scroll", {"notches": -5}),
        ("please scroll up 3 times", "mouse_scroll", {"notches": 3}),
        ("scroll down 99", "mouse_scroll", {"notches": -20}),
        ("নিচে স্ক্রল করো।", "mouse_scroll", {"notches": -5}),
        ("Desplázate hacia arriba", "mouse_scroll", {"notches": 5}),
        ("Open calculator", "open_application", {"app": "calculator"}),
        ("Öffne den Browser!", "open_application", {"app": "chrome"}),
        ("open Spotify", "open_application", {"app": "spotify"}),
        ("next tab", "keyboard_hotkey", {"keys": ["ctrl", "tab"]}),
        ("page down", "keyboard_press", {"key": "pagedown"}),
        ("undo that", "keyboard_hotkey", {"keys": ["ctrl", "z"]}),
    ],
)
def test_instant_phrases(said: str, tool: str, args: dict[str, object]) -> None:
    found = match(said, APPS, ["chrome"])
    assert found is not None
    assert (found.tool, found.args) == (tool, args)


@pytest.mark.parametrize(
    "said",
    [
        "open Chrome and search the weather",
        "scroll down and click the first link",
        "open my report",
        "don't scroll down",
        "open the settings",
        "",
    ],
)
def test_everything_else_is_for_the_model(said: str) -> None:
    assert match(said, APPS, ["chrome"]) is None


def test_phrasebook_is_complete() -> None:
    assert len(_phrases()) >= 60
    for language, row in _phrases().items():
        assert match(row["down"][0] if isinstance(row["down"], list) else row["down"], APPS)
        assert done_word(language)
    assert done_word("es-MX") == "Listo"
    assert done_word("xx") == "Done"


@pytest.fixture
def client(executor: Executor) -> Iterator[tuple[TestClient, ScriptedProvider, list[bool]]]:
    provider, has_key = ScriptedProvider(), [True]
    state = AgentState(
        token=TOKEN,
        port=PORT,
        executor=executor,
        provider_factory=lambda: provider if has_key[0] else None,
        auth_failure_delay_s=0,
        settle_s=0,
        approval_timeout_s=5,
    )
    with TestClient(
        create_app(state),
        base_url=f"http://127.0.0.1:{PORT}",
        headers={"Authorization": f"Bearer {TOKEN}"},
    ) as c:
        yield c, provider, has_key


def test_instant_command_needs_no_ai_key(
    client: tuple[TestClient, ScriptedProvider, list[bool]], adapter: FakeDesktopAdapter
) -> None:
    c, provider, has_key = client
    has_key[0] = False
    window = adapter.add_window("notepad.exe")
    adapter.foreground = window.hwnd
    submit(c, "Desplázate hacia abajo")
    task = wait_until(c, lambda s: s["active_task"]["state"] == "completed")["active_task"]
    assert task["message"] == "Listo"
    assert ("mouse_scroll", (500, 400, -5)) in adapter.calls
    assert not provider.prompts
    # Anything longer still needs a key.
    r = cmd(c, "task.submit", {"instruction": "write a poem", "source": "text"})
    assert r.status_code != 200


def test_browser_shortcut_elsewhere_goes_to_the_model(
    client: tuple[TestClient, ScriptedProvider, list[bool]], adapter: FakeDesktopAdapter
) -> None:
    c, provider, _ = client
    provider.decisions = [done("No browser is open.")] * 2
    window = adapter.add_window("notepad.exe")
    adapter.foreground = window.hwnd
    submit(c, "next tab")
    wait_until(c, lambda s: s["active_task"]["state"] in ("completed", "failed"))
    assert provider.prompts
    assert not any(name == "press_keys" for name, _ in adapter.calls)


def test_the_user_reads_steps_in_their_language(
    client: tuple[TestClient, ScriptedProvider, list[bool]], adapter: FakeDesktopAdapter
) -> None:
    c, provider, _ = client
    window = adapter.add_window("notepad.exe")
    adapter.foreground = window.hwnd
    step = act("mouse_click", '{"x": 500, "y": 400}', "Click Send")
    assert step.action is not None
    step.action.say = "Hacer clic en el botón"  # hides the risk; the English part does not
    provider.decisions = [step]
    submit(c, "manda el mensaje")
    pending = wait_until(c, lambda s: bool(s["pending_approvals"]))["pending_approvals"][0]
    assert pending["description"] == "Hacer clic en el botón"
    cmd(c, "emergency_stop")
