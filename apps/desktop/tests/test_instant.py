"""Opening sites and apps by the names people say, on any PC, without the AI."""

from __future__ import annotations

import asyncio
import re
import time
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from test_tasks import cmd, wait_until

from conftest import PORT, TOKEN
from jarvis_desktop.api.app import AgentState, create_app
from jarvis_desktop.orchestration.executor import Executor
from jarvis_desktop.orchestration.instant import Instant, match, names
from jarvis_desktop.orchestration.simple import DECOYS, spoken
from jarvis_desktop.orchestration.sites import all_sites
from jarvis_desktop.security.catalog import build_catalog
from jarvis_desktop.tools.fake import FakeDesktopAdapter
from jarvis_desktop.tools.registry import ToolContext, ToolError
from jarvis_desktop.tools.schemas import OpenUrlArgs

APPS = {"notepad", "whatsapp", "facebook"}


def opened(found: Instant | None) -> tuple[str, str]:
    assert found is not None
    return found.tool, next(iter(found.args.values()))


# --- sites ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "said",
    [
        "open facebook",
        "Open Facebook.",
        "please open facebook",
        "hey jarvis, open up facebook please",
        "go to facebook",
        "open facebook.com",
        "open the facebook website",
        "facebook kholo",
        "facebook ta kholo",
        "ফেসবুক খোলো",
        "ফেসবুকটা খোলো।",
        "abre facebook",
        "फेसबुक खोलो",
        "افتح فيسبوك",
    ],
)
def test_a_site_opens_in_every_language(said: str) -> None:
    assert opened(match(said, APPS)) == ("open_website", "facebook")


def test_a_program_wins_where_people_use_the_program() -> None:
    assert opened(match("open whatsapp", APPS)) == ("open_application", "whatsapp")
    assert opened(match("open what's app", APPS)) == ("open_application", "whatsapp")
    assert opened(match("হোয়াটসঅ্যাপ খোলো", APPS)) == ("open_application", "whatsapp")
    assert opened(match("open whatsapp", set())) == ("open_website", "whatsapp")
    assert opened(match("open whatsapp in the browser", APPS)) == ("open_website", "whatsapp")
    assert opened(match("open netflix", {"netflix"})) == ("open_application", "netflix")


@pytest.mark.parametrize(
    "said",
    [
        "open facebook and write to sam",
        "don't open facebook",
        "open my facebook messages",
        "facebook",
        "open",
        "kholo",
        "should i open facebook",
        "open facebook marketplace",
        "start",
        "go to",
    ],
)
def test_anything_longer_is_for_the_ai(said: str) -> None:
    assert match(said, APPS) is None


def test_done_is_said_in_the_language_of_the_command() -> None:
    languages = {s: match(s, APPS) for s in ("open facebook", "abre facebook", "ফেসবুক খোলো")}
    assert [f.language for f in languages.values() if f] == ["en", "es", "bn"]


def test_every_site_is_safe() -> None:
    said = []
    for site_id, site in all_sites().items():
        OpenUrlArgs(app="edge", url=site.url)  # https, no login data
        assert "?" not in site.url
        assert site.say, site_id
        said += site.say
    assert len(said) == len(set(said))
    assert len(all_sites()) >= 45


# --- apps, on anybody's PC --------------------------------------------------------

HERE = {
    "file-explorer",
    "files",
    "word",
    "chatgpt",
    "visual-studio-code",
    "microsoft-teams",
    "github-desktop",
    "sticky-notes",
    "sticky-notes-new",
    "vivaldi",
    "edge",
}


@pytest.mark.parametrize(
    ("said", "app"),
    [
        ("open my file", "file-explorer"),
        ("open files", "file-explorer"),
        ("open my files", "file-explorer"),
        ("open the folder", "file-explorer"),
        ("open file explorer", "file-explorer"),
        ("open the files app", "files"),
        ("open microsoft word", "word"),
        ("open ms word", "word"),
        ("open my chatgpt", "chatgpt"),
        ("open chat gpt software", "chatgpt"),
        ("open vs code", "visual-studio-code"),
        ("open teams", "microsoft-teams"),
        ("open github desktop", "github-desktop"),
        ("file kholo", "file-explorer"),
        ("amar file kholo", "file-explorer"),
        ("open sticky notes", "sticky-notes"),
    ],
)
def test_people_do_not_say_the_exact_name(said: str, app: str) -> None:
    assert opened(match(said, HERE)) == ("open_application", app)


@pytest.mark.parametrize(
    ("manager", "said"),
    [("finder", "open my files"), ("files", "open file manager"), ("dolphin", "open folder")],
)
def test_files_open_on_mac_and_linux(manager: str, said: str) -> None:
    assert opened(match(said, {manager, "firefox"})) == ("open_application", manager)


@pytest.mark.parametrize(
    "said",
    ["open my report", "open my file from yesterday", "open the word file about taxes", "open it"],
)
def test_a_document_is_for_the_ai(said: str) -> None:
    assert match(said, HERE) is None


def test_a_name_for_two_apps_is_for_the_ai() -> None:
    assert match("open video player", {"media-player", "vlc-media-player"}) is None
    assert match("open office", {"microsoft-office", "adobe-office"}) is None


@pytest.mark.parametrize(
    ("said", "app"),
    [
        ("open photoshop", "adobe-photoshop-2026"),
        ("open earth", "google-earth"),
        ("open skype", "skype-desktop"),
    ],
)
def test_apps_on_no_list_lose_maker_and_year(said: str, app: str) -> None:
    assert opened(match(said, {app, "notepad"})) == ("open_application", app)


def test_browser_means_the_default_one() -> None:
    for said in ("open browser", "open my browser", "open the web browser"):
        assert opened(match(said, HERE, ["vivaldi", "edge"])) == ("open_application", "vivaldi")


def test_learned_names_come_after_the_known_ones() -> None:
    learned = {"davinci-resolve": ("video editor", "facebook", "file", "word", "calendar")}
    apps = {*HERE, "davinci-resolve", "calendar"}
    assert opened(match("open my video editor", apps, learned=learned))[1] == "davinci-resolve"
    assert opened(match("open facebook", apps, learned=learned))[1] == "facebook"
    assert opened(match("open file", apps, learned=learned))[1] == "file-explorer"
    assert opened(match("open word", apps, learned=learned))[1] == "word"
    assert opened(match("open calendar", apps, learned=learned))[1] == "calendar"


def test_only_apps_that_are_here_have_names() -> None:
    learned = {"gone": ("video editor",)}
    assert all(
        i.args["app"] == "notepad"
        for i in names({"notepad"}, learned=learned).values()
        if i.tool == "open_application"
    )


def test_the_shown_name_counts_in_any_script() -> None:
    titles = {"notas": "Notas rápidas", "app-1": "বাংলা অভিধান"}
    assert opened(match("abre notas rápidas", {"notas"}, titles=titles))[1] == "notas"
    assert opened(match("বাংলা অভিধান খোলো", {"app-1"}, titles=titles))[1] == "app-1"


def test_a_windows_in_another_language_has_the_same_apps() -> None:
    found = [
        ("Explorador de archivos", "Microsoft.Windows.Explorer", "::{52205FD8}"),
        ("Rechner", "Microsoft.WindowsCalculator_8wekyb3d8bbwe!App", ""),
        ("Einstellungen", "windows.immersivecontrolpanel_cw5n1h2txyewy!x", ""),
    ]
    catalog = build_catalog(found)
    assert set(catalog) == {"file-explorer", "calculator", "settings"}
    assert catalog["calculator"].name == "Rechner"


def test_notepad_plus_plus_is_not_notepad() -> None:
    found = [("Notepad", "a", ""), ("Notepad++", "b", "")]
    assert set(build_catalog(found)) == {"notepad", "notepad-plus-plus"}


# --- through the whole program ----------------------------------------------------


@pytest.fixture
def client(executor: Executor) -> Iterator[TestClient]:
    state = AgentState(
        token=TOKEN,
        port=PORT,
        executor=executor,
        provider_factory=lambda: None,  # no AI at all
        auth_failure_delay_s=0,
        settle_s=0,
        approval_timeout_s=5,
    )
    with TestClient(
        create_app(state),
        base_url=f"http://127.0.0.1:{PORT}",
        headers={"Authorization": f"Bearer {TOKEN}"},
    ) as c:
        yield c


def ask(c: TestClient, text: str, source: str = "voice") -> None:
    r = cmd(c, "task.submit", {"instruction": text, "source": source})
    assert r.status_code == 200, r.json()


def ended(c: TestClient) -> str:
    states = ("completed", "failed", "cancelled")
    status = wait_until(c, lambda s: s["active_task"]["state"] in states)
    return str(status["active_task"]["state"])


def test_a_site_opens_without_ai_and_without_an_ok(
    client: TestClient, adapter: FakeDesktopAdapter
) -> None:
    ask(client, "open facebook")
    assert ended(client) == "completed"
    assert ("open_page", "https://www.facebook.com/") in adapter.calls


def test_a_site_opens_in_a_browser_nobody_knows(
    client: TestClient, adapter: FakeDesktopAdapter, ctx: ToolContext
) -> None:
    adapter.browser = None
    ctx.site_wait_s = 0.1
    begun = time.monotonic()
    ask(client, "open facebook")
    assert ended(client) == "completed"
    assert time.monotonic() - begun < 2


def test_a_browser_in_the_background_comes_to_the_front(
    client: TestClient, adapter: FakeDesktopAdapter, ctx: ToolContext
) -> None:
    ctx.site_wait_s = 0.2
    adapter.browser = None
    ctx.apps.default_browser = "edge"
    editor = adapter.add_window("notepad.exe")
    browser = adapter.add_window("msedge.exe")
    adapter.foreground = editor.hwnd
    ask(client, "open facebook")
    assert ended(client) == "completed"
    assert adapter.foreground == browser.hwnd


@pytest.mark.parametrize("default", [None, "chrome"])
def test_another_browser_does_not_cover_the_page(
    client: TestClient, adapter: FakeDesktopAdapter, ctx: ToolContext, default: str | None
) -> None:
    """The person's own browser is not known, or needs its time to start."""
    ctx.site_wait_s = 0.2
    adapter.browser = None
    ctx.apps.default_browser = default
    adapter.add_window("msedge.exe")
    front = adapter.add_window("newbrowser.exe")
    adapter.foreground = front.hwnd
    ask(client, "open facebook")
    assert ended(client) == "completed"
    assert adapter.foreground == front.hwnd


def test_an_app_said_by_a_person_needs_no_ok(
    client: TestClient, adapter: FakeDesktopAdapter, ctx: ToolContext
) -> None:
    ctx.catalog = build_catalog([("Blender", "blender-id", "")])
    adapter.launch_creates["blender-id"] = "blender.exe"
    ask(client, "open blender")
    assert ended(client) == "completed"
    assert ("launch_app", "blender-id") in adapter.calls


def test_an_app_named_by_another_program_still_asks(
    client: TestClient, adapter: FakeDesktopAdapter, ctx: ToolContext
) -> None:
    """Another AI sends its words as text from this PC (mcp.py)."""
    ctx.catalog = build_catalog([("Blender", "blender-id", "")])
    ask(client, "open blender", source="text")
    wait_until(client, lambda s: bool(s["pending_approvals"]))
    assert ("launch_app", "blender-id") not in adapter.calls


def test_the_names_the_ai_made_are_used(
    client: TestClient, adapter: FakeDesktopAdapter, ctx: ToolContext
) -> None:
    ctx.catalog = build_catalog([("DaVinci Resolve", "resolve-id", "")])
    ctx.app_names = {"davinci-resolve": ("video editor",)}
    adapter.launch_creates["resolve-id"] = "resolve.exe"
    ask(client, "open my video editor")
    assert ended(client) == "completed"
    assert ("launch_app", "resolve-id") in adapter.calls


def test_no_site_opens_after_stop_or_while_a_person_has_control(
    executor: Executor, adapter: FakeDesktopAdapter
) -> None:
    def refused() -> str:
        with pytest.raises(ToolError) as e:
            asyncio.run(executor.invoke("open_website", {"site": "facebook"}, origin="ai"))
        return str(e.value.code)

    executor.control.take("phone", None)
    assert refused() == "CONTROL_HELD_BY_HUMAN"
    executor.control.release()
    executor.trip("test")
    assert refused() == "AGENT_STOPPED"
    assert not any(name == "open_page" for name, _ in adapter.calls)


def test_the_ai_may_only_name_a_site_of_the_list(executor: Executor) -> None:
    with pytest.raises(ToolError) as e:
        asyncio.run(executor.invoke("open_website", {"site": "evil"}, origin="ai"))
    assert e.value.code == "INVALID_ARGS"


# --- the list for the listener and the phone ---------------------------------------


def test_what_the_listener_may_hear() -> None:
    book = spoken(
        ["x", "facebook", "visual studio code", "7 zip", "ফেসবুক", "notepad++", "a b c d e"]
    )
    assert book["open facebook"] == "open facebook"
    assert book["go to facebook"] == "go to facebook"
    assert book["open visual studio code"] == "open visual studio code"
    assert book["open seven zip"] == "open 7 zip"
    assert book["scroll down"] == "scroll down"
    assert all(re.fullmatch(r"[a-z' ]+", heard) for heard in book)
    assert "open x" not in book and "open a b c d e" not in book  # too easy to mishear
    assert not set(DECOYS) & set(spoken(["mail", "the mail", "book"]))


def test_every_command_of_the_listener_is_a_command() -> None:
    apps = {*APPS, "calculator", "edge", "7-zip-file-manager"}
    for command in spoken(names(apps, ["edge"])).values():
        assert match(command, apps, ["edge"]) is not None, command


def test_the_phone_gets_the_list(client: TestClient, state: AgentState) -> None:
    assert client.get("/v1/simple", headers={"Authorization": "Bearer wrong"}).status_code == 401
    state.tasks.executor.ctx.app_names = {"notepad": ("jotter",)}
    simple = client.get("/v1/simple").json()
    assert {"facebook", "ফেসবুক", "notepad", "jotter"} <= set(simple["names"])
    assert "open" in simple["before"] and "kholo" in simple["after"]
    assert {"scroll down", "next tab", "নিচে স্ক্রল করো"} <= set(simple["phrases"])
