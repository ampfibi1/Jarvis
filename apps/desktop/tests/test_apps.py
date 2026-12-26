"""Unit: application allowlist resolution (no PATH, no shell, no args)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from jarvis_desktop.security.apps import (
    DEFAULT_APPS,
    WINDOWS_APPS,
    AppNotAllowedError,
    AppNotFoundError,
    AppResolver,
    expand,
    load_apps,
)


def test_resolves_allowlisted_app(fake_windows_env: dict[str, str]) -> None:
    r = AppResolver(WINDOWS_APPS, env=fake_windows_env)
    exe = r.resolve_executable("notepad")
    assert exe.name == "notepad.exe" and exe.is_absolute()


def test_falls_through_candidates(fake_windows_env: dict[str, str]) -> None:
    # ProgramFiles(x86) is unset, so the second edge candidate is used.
    r = AppResolver(WINDOWS_APPS, env=fake_windows_env)
    assert r.resolve_executable("edge").name == "msedge.exe"


def test_unknown_app_refused(fake_windows_env: dict[str, str]) -> None:
    r = AppResolver(WINDOWS_APPS, env=fake_windows_env)
    with pytest.raises(AppNotAllowedError):
        r.resolve_executable("cmd")
    with pytest.raises(AppNotAllowedError):
        r.resolve_executable("powershell")


def test_missing_app(fake_windows_env: dict[str, str]) -> None:
    r = AppResolver(WINDOWS_APPS, env=fake_windows_env)
    with pytest.raises(AppNotFoundError):
        r.resolve_executable("chrome")


def test_installed_ids_leaves_out_apps_that_cannot_start(fake_windows_env: dict[str, str]) -> None:
    r = AppResolver(WINDOWS_APPS, env=fake_windows_env)
    ids = r.installed_ids()
    assert "notepad" in ids and "edge" in ids and "chrome" not in ids


def test_only_allowlisted_env_vars_expand() -> None:
    assert expand(r"%SystemRoot%\x.exe", {"SystemRoot": "C:\\Windows"}) == "C:\\Windows\\x.exe"
    assert expand(r"%TEMP%\evil.exe", {"TEMP": "C:\\Temp"}) is None
    assert expand(r"%PATH%\evil.exe", {"PATH": "C:\\"}) is None
    assert expand(r"%SystemRoot%\x.exe", {}) is None


@pytest.mark.skipif(os.name == "nt", reason="symlink creation needs privileges on Windows")
def test_symlink_escape_refused(tmp_path: Path) -> None:
    root = tmp_path / "Windows" / "System32"
    root.mkdir(parents=True)
    outside = tmp_path / "evil" / "payload.exe"
    outside.parent.mkdir()
    outside.write_bytes(b"MZ")
    (root / "notepad.exe").symlink_to(outside)
    r = AppResolver(WINDOWS_APPS, env={"SystemRoot": str(tmp_path / "Windows")})
    with pytest.raises(AppNotFoundError):
        r.resolve_executable("notepad")


def test_relative_and_non_exe_candidates_refused(tmp_path: Path) -> None:
    (tmp_path / "Windows" / "System32").mkdir(parents=True)
    (tmp_path / "Windows" / "System32" / "notepad.bat").write_text("echo")
    cfg = tmp_path / "apps.toml"
    cfg.write_text(
        '[apps.np]\npaths = ["notepad.exe", "%SystemRoot%\\\\System32\\\\notepad.bat"]\n'
        'process = "notepad.exe"\n'
    )
    r = AppResolver(load_apps(cfg), env={"SystemRoot": str(tmp_path / "Windows")})
    with pytest.raises(AppNotFoundError):
        r.resolve_executable("np")


def test_user_allowlist_validation(tmp_path: Path) -> None:
    cfg = tmp_path / "apps.toml"
    cfg.write_text('[apps.np]\npaths = ["x"]\nprocess = "notepad.exe"\nargs = ["/c"]\n')
    with pytest.raises(ValueError, match="no args"):
        load_apps(cfg)
    cfg.write_text('[apps.np]\npaths = ["x"]\nprocess = "notepad"\n')
    with pytest.raises(ValueError):
        load_apps(cfg)
    cfg.write_text('[apps."Bad Id"]\npaths = ["x"]\nprocess = "a.exe"\n')
    with pytest.raises(ValueError):
        load_apps(cfg)


def test_missing_user_file_uses_defaults(tmp_path: Path) -> None:
    assert set(load_apps(tmp_path / "nope.toml")) == set(DEFAULT_APPS)


@pytest.mark.parametrize("exe", ["cmd.exe", "powershell.exe", "mshta.exe", "rundll32.exe"])
def test_shells_cannot_be_allowlisted(tmp_path: Path, exe: str) -> None:
    cfg = tmp_path / "apps.toml"
    cfg.write_text(f'[apps.x]\npaths = ["%SystemRoot%\\\\System32\\\\{exe}"]\nprocess = "{exe}"\n')
    with pytest.raises(ValueError, match="shells"):
        load_apps(cfg)
    # Renamed process name does not help: the path's file name is checked too.
    cfg.write_text(f'[apps.x]\npaths = ["%SystemRoot%\\\\System32\\\\{exe}"]\nprocess = "a.exe"\n')
    with pytest.raises(ValueError, match="shells"):
        load_apps(cfg)


def test_temp_folder_is_not_an_allowed_location(tmp_path: Path) -> None:
    lad = tmp_path / "Local"
    (lad / "Temp").mkdir(parents=True)
    (lad / "Temp" / "tool.exe").write_bytes(b"MZ")
    cfg = tmp_path / "apps.toml"
    cfg.write_text(
        '[apps.t]\npaths = ["%LOCALAPPDATA%\\\\Temp\\\\tool.exe"]\nprocess = "tool.exe"\n'
    )
    r = AppResolver(load_apps(cfg), env={"LOCALAPPDATA": str(lad)})
    with pytest.raises(AppNotFoundError):
        r.resolve_executable("t")


def test_example_allowlist_file_is_valid() -> None:
    example = Path(__file__).resolve().parents[3] / "docs" / "examples" / "apps.example.toml"
    assert set(load_apps(example)) == {"notepad", "edge"}


def test_trusted_image_paths(fake_windows_env, tmp_path) -> None:
    lad = tmp_path / "Local"
    env = {**fake_windows_env, "LOCALAPPDATA": str(lad)}
    r = AppResolver(WINDOWS_APPS, env=env)
    pf = fake_windows_env["ProgramFiles"]
    assert r.is_trusted_image(f"{pf}/Microsoft/Edge/Application/msedge.exe")
    assert r.is_trusted_image(f"{pf}/WindowsApps/Microsoft.WindowsNotepad_1/Notepad/Notepad.exe")
    assert not r.is_trusted_image(str(tmp_path / "Downloads" / "notepad.exe"))
    assert not r.is_trusted_image(str(lad / "Temp" / "notepad.exe"))
    assert not r.is_trusted_image(str(lad / "Microsoft" / "WindowsApps" / "notepad.exe"))
    assert not r.is_trusted_image(f"{pf}/x/cmd.exe")
    assert not r.is_trusted_image(None)
    assert not r.is_trusted_image("")
    assert not r.is_trusted_image("relative/notepad.exe")
