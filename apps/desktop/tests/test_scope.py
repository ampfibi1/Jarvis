"""What an OK for a whole task can cover: one app, one website, or nothing."""

from __future__ import annotations

import os
from dataclasses import replace

import pytest

from jarvis_desktop.security.scope import scope_of
from jarvis_desktop.tools.desktop import Program
from jarvis_desktop.tools.fake import FakeDesktopAdapter

FRAME = "applicationframehost.exe"


def test_an_app_is_its_program_and_its_folder(adapter: FakeDesktopAdapter) -> None:
    a = scope_of(adapter, adapter.add_window("writer.exe", "One", image_path=r"C:\A\Writer.exe"))
    again = scope_of(
        adapter, adapter.add_window("writer.exe", "Two", image_path=r"c:\a\writer.exe")
    )
    twin = scope_of(adapter, adapter.add_window("writer.exe", "One", image_path=r"C:\B\writer.exe"))
    assert a is not None and (a.kind, a.name) == ("app", "Writer")
    assert a == again and hash(a) == hash(again)
    assert a != twin


def test_a_program_that_windows_does_not_name_gets_nothing(adapter: FakeDesktopAdapter) -> None:
    unknown = replace(adapter.add_window("writer.exe"), image_path=None)
    assert scope_of(adapter, unknown) is None
    assert scope_of(adapter, None) is None


def test_the_app_inside_the_windows_frame_counts(adapter: FakeDesktopAdapter) -> None:
    """Calculator, Settings and the Store all show up as ApplicationFrameHost.exe."""
    calc, settings, unknown = (
        adapter.add_window(FRAME, t) for t in ("Calculator", "Settings", "?")
    )
    adapter.programs = {
        calc.hwnd: Program("calculatorapp.exe", r"C:\P\CalculatorApp.exe", "Calculator"),
        settings.hwnd: Program("systemsettings.exe", r"C:\W\SystemSettings.exe", "Settings"),
        unknown.hwnd: None,
    }
    found = scope_of(adapter, calc)
    assert found is not None and found.name == "Calculator"
    assert scope_of(adapter, settings) is None
    assert scope_of(adapter, unknown) is None
    # A frame that nobody looked into is not an app of its own.
    adapter.programs = {}
    assert scope_of(adapter, calc) is None


@pytest.mark.parametrize(
    "process",
    [
        "systemsettings.exe",
        "sechealthui.exe",
        "winstore.app.exe",
        "consent.exe",
        "msiexec.exe",
        "setup.exe",
        "jarvis-setup-0.9.0.exe",
        "is-3k2f1.tmp",
        "unins000.exe",
        "vlc-installer.exe",
        "powershell.exe",
        "windowsterminal.exe",
        "explorer.exe",
        "regedit.exe",
        "taskmgr.exe",
        "searchhost.exe",
        "startmenuexperiencehost.exe",
    ],
)
def test_never_for_a_whole_task(adapter: FakeDesktopAdapter, process: str) -> None:
    assert scope_of(adapter, adapter.add_window(process)) is None


def test_not_for_jarvis_itself(adapter: FakeDesktopAdapter) -> None:
    """Its window holds the switch that turns the questions off."""
    own = replace(adapter.add_window("python-app.exe"), pid=os.getpid())
    assert scope_of(adapter, own) is None


def site(adapter: FakeDesktopAdapter, *addresses: str, browser: str = "chrome.exe") -> object:
    w = adapter.add_window(browser)
    adapter.addresses[w.hwnd] = list(addresses)
    return scope_of(adapter, w)


def test_a_website_is_scheme_host_and_port(adapter: FakeDesktopAdapter) -> None:
    a = site(adapter, "https://A.example/x?y=1#z")
    assert a is not None and (a.kind, a.name) == ("website", "a.example")  # type: ignore[attr-defined]
    assert a == site(adapter, "https://a.example/other")
    assert a == site(adapter, "https://a.example:443/")
    for other in ("http://a.example", "https://b.example", "https://a.example:8443"):
        assert a != site(adapter, other)
    assert site(adapter, "http://a.example").name == "http://a.example"  # type: ignore[attr-defined]
    assert site(adapter, "https://a.example:8443").name == "a.example:8443"  # type: ignore[attr-defined]


def test_the_same_site_in_another_browser_is_another_login(adapter: FakeDesktopAdapter) -> None:
    assert site(adapter, "https://a.example") != site(
        adapter, "https://a.example", browser="firefox.exe"
    )


@pytest.mark.parametrize(
    "addresses",
    [
        (),
        ("",),
        ("edge://settings",),
        ("chrome-error://chromewebdata/",),
        ("file:///c:/x.html",),
        ("about:blank",),
        ("view-source:https://a.example",),
        ("https://",),
        ("https://a.example:99999",),
        ("https://[",),
        # Two pages side by side: which one gets the click is not known.
        ("https://a.example", "https://b.example"),
        ("https://a.example", "chrome://side-panel"),
    ],
)
def test_without_a_clear_address_there_is_nothing_to_allow(
    adapter: FakeDesktopAdapter, addresses: tuple[str, ...]
) -> None:
    assert site(adapter, *addresses) is None


def test_two_views_of_one_site_are_fine(adapter: FakeDesktopAdapter) -> None:
    assert site(adapter, "https://a.example/1", "https://a.example/2") is not None


def test_a_login_in_the_address_is_never_shown(adapter: FakeDesktopAdapter) -> None:
    s = site(adapter, "https://bank.example:secret@evil.example/")
    assert s is not None and s.name == "evil.example"  # type: ignore[attr-defined]
    assert "secret" not in repr(s)
