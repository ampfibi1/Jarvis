"""Unit: configuration loading and the loopback-only bind rule."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest

from jarvis_desktop.config import (
    SETTINGS_FILE_NAME,
    ConfigError,
    Settings,
    read_settings_file,
    validate_bind_host,
    write_setting,
)
from jarvis_desktop.security.apps import load_apps


@pytest.mark.parametrize("host", ["127.0.0.1", "127.0.0.2", "::1", "[::1]"])
def test_loopback_hosts_accepted(host: str) -> None:
    assert validate_bind_host(host)


@pytest.mark.parametrize(
    "host",
    [
        "0.0.0.0",
        "::",
        "192.168.1.10",
        "10.0.0.5",
        "100.101.102.103",
        "localhost",
        "",
        "example.com",
    ],
)
def test_non_loopback_hosts_refused(host: str) -> None:
    with pytest.raises(ConfigError):
        validate_bind_host(host)


def test_defaults(tmp_path) -> None:
    s = Settings.from_env({"JARVIS_DATA_DIR": str(tmp_path)})
    assert s.bind_host == "127.0.0.1"
    assert s.port == 8765
    assert s.dev_mode is False
    assert s.audit_verbose is False
    assert s.audit_path == tmp_path / "logs" / "audit.jsonl"


def test_env_bind_to_all_interfaces_refused(tmp_path) -> None:
    with pytest.raises(ConfigError):
        Settings.from_env({"JARVIS_DATA_DIR": str(tmp_path), "JARVIS_BIND_HOST": "0.0.0.0"})


@pytest.mark.parametrize(
    "env",
    [
        {"JARVIS_ALLOW_SHELL": "true"},
        {"JARVIS_ALLOW_FILE_DELETE": "1"},
        {"JARVIS_REQUIRE_APPROVAL_FOR_EXTERNAL_ACTIONS": "false"},
        {"JARVIS_PORT": "80"},
        {"JARVIS_PORT": "abc"},
        {"JARVIS_LOG_LEVEL": "LOUD"},
    ],
)
def test_unsafe_or_invalid_settings_refused(env: dict[str, str], tmp_path) -> None:
    with pytest.raises(ConfigError):
        Settings.from_env({"JARVIS_DATA_DIR": str(tmp_path), **env})


def test_default_data_dir_windows(monkeypatch) -> None:

    from jarvis_desktop import config

    monkeypatch.setattr(config.sys, "platform", "win32")
    assert (
        config.default_data_dir({"LOCALAPPDATA": "C:/Users/u/AppData/Local"})
        == Path("C:/Users/u/AppData/Local") / "Jarvis"
    )


def test_default_data_dir_posix(monkeypatch) -> None:

    from jarvis_desktop import config

    monkeypatch.setattr(config.sys, "platform", "linux")
    assert config.default_data_dir({"XDG_STATE_HOME": "/s"}) == Path("/s/jarvis")


def test_settings_file_is_read_and_env_wins(tmp_path) -> None:
    from jarvis_desktop.config import SETTINGS_FILE_NAME, write_setting

    write_setting(tmp_path, "JARVIS_PUBLIC_HOSTNAMES", "pc.tail1234.ts.net")
    write_setting(tmp_path, "JARVIS_MAX_TASK_STEPS", "10")
    write_setting(tmp_path, "JARVIS_MAX_TASK_STEPS", "12")  # replaces, not duplicates
    text = (tmp_path / SETTINGS_FILE_NAME).read_text()
    assert text.count("JARVIS_MAX_TASK_STEPS") == 1
    s = Settings.from_env({"JARVIS_DATA_DIR": str(tmp_path)})
    assert s.public_hostnames == ("pc.tail1234.ts.net",) and s.max_task_steps == 12
    s = Settings.from_env({"JARVIS_DATA_DIR": str(tmp_path), "JARVIS_MAX_TASK_STEPS": "7"})
    assert s.max_task_steps == 7


@pytest.mark.parametrize(
    "line",
    ["GEMINI_API_KEY=abc", "JARVIS_DATA_DIR=C:/x", "JARVIS_ALLOW_SHELL=true", "nonsense"],
)
def test_settings_file_rejects_secrets_and_unknown_keys(tmp_path, line) -> None:
    from jarvis_desktop.config import SETTINGS_FILE_NAME

    (tmp_path / SETTINGS_FILE_NAME).write_text(f"# comment\n{line}\n")
    with pytest.raises(ConfigError):
        Settings.from_env({"JARVIS_DATA_DIR": str(tmp_path)})


def test_settings_file_cannot_widen_the_bind(tmp_path) -> None:
    from jarvis_desktop.config import write_setting

    with pytest.raises(ConfigError):
        write_setting(tmp_path, "JARVIS_BIND_HOST", "0.0.0.0")
    with pytest.raises(ConfigError):
        write_setting(tmp_path, "JARVIS_PUBLIC_HOSTNAMES", "a\nJARVIS_PORT=1")


def test_relay_must_be_https() -> None:
    from jarvis_desktop.config import validate_relay

    assert validate_relay("https://Relay.example.com/") == "https://relay.example.com"
    assert validate_relay("off") == validate_relay("") == ""
    assert validate_relay("http://127.0.0.1:8780") == "http://127.0.0.1:8780"
    for bad in (
        "http://relay.example.com",
        "wss://relay.example.com",
        "https://user@relay.example.com",
        "https://relay.example.com/path",
        "relay.example.com",
    ):
        with pytest.raises(ConfigError):
            validate_relay(bad)


def test_direct_connection_is_the_way_without_a_relay(tmp_path) -> None:
    env = {"JARVIS_DATA_DIR": str(tmp_path)}
    assert Settings.from_env({**env, "JARVIS_RELAY_URL": "off"}).direct
    with_relay = {**env, "JARVIS_RELAY_URL": "https://relay.example.com"}
    assert not Settings.from_env(with_relay).direct
    assert Settings.from_env({**with_relay, "JARVIS_DIRECT": "true"}).direct


def test_fallback_models_setting() -> None:
    from jarvis_desktop.config import DEFAULT_FALLBACK_MODELS

    def load(env: dict[str, str]) -> tuple[str, ...]:
        return Settings.from_env(env, settings_file=False).gemini_fallback_models

    assert load({}) == DEFAULT_FALLBACK_MODELS
    assert load({"GEMINI_FALLBACK_MODELS": ""}) == ()
    assert load({"GEMINI_FALLBACK_MODELS": "gemini-a, gemini-b"}) == ("gemini-a", "gemini-b")
    with pytest.raises(ConfigError):
        load({"GEMINI_FALLBACK_MODELS": "Not A Model"})


def test_a_broken_relay_address_is_explained() -> None:
    from jarvis_desktop.config import validate_relay

    for bad in ("https://[relay", "https://[abc]:1", "https://relay.example.com:port"):
        with pytest.raises(ConfigError):
            validate_relay(bad)


@pytest.mark.parametrize(
    "saved", ["# café\n".encode("cp1252"), "JARVIS_PORT=9000\n".encode("utf-16")]
)
def test_a_settings_file_in_another_encoding_is_explained(tmp_path, saved: bytes) -> None:
    """Notepad can save it so. The window shows only problems that are a ConfigError."""
    (tmp_path / "settings.env").write_bytes(saved)
    with pytest.raises(ConfigError, match="UTF-8"):
        Settings.from_env({"JARVIS_DATA_DIR": str(tmp_path)})
    with pytest.raises(ConfigError, match="UTF-8"):
        write_setting(tmp_path, "JARVIS_ISLAND", "true")
    assert (tmp_path / "settings.env").read_bytes() == saved


@pytest.mark.parametrize(
    "text", ["apps = 5", "[[apps]]\nx = 1", "[apps]\nx = 'y'", "[apps.x]\npaths = 1", "[", "é"]
)
def test_a_broken_apps_file_is_explained(tmp_path, text: str) -> None:
    path = tmp_path / "apps.toml"
    path.write_bytes(text.encode("cp1252"))
    with pytest.raises(ConfigError, match=r"apps\.toml"):
        load_apps(path)


def test_an_apps_file_saved_by_notepad(tmp_path) -> None:
    path = tmp_path / "apps.toml"
    text = "[apps.notes]\npaths = ['C:\\Notes\\notes.exe']\nprocess = 'notes.exe'\n"
    path.write_text(text, encoding="utf-8-sig")  # with a mark at the start
    assert list(load_apps(path)) == ["notes"]


def test_settings_survive_a_full_disk(tmp_path, monkeypatch) -> None:
    write_setting(tmp_path, "JARVIS_PORT", "9000")

    def full(file: int) -> None:
        os.truncate(file, 5)
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(os, "fsync", full)
    with pytest.raises(OSError, match="No space"):
        write_setting(tmp_path, "JARVIS_ISLAND", "true")
    assert read_settings_file(tmp_path / "settings.env") == {"JARVIS_PORT": "9000"}


@pytest.mark.parametrize("times", [2, 1000])
def test_a_virus_scanner_may_hold_the_settings_file(tmp_path, monkeypatch, times: int) -> None:
    """Windows refuses to swap a file that another program has open, mostly for a moment."""
    monkeypatch.setattr("time.sleep", lambda _s: None)
    write_setting(tmp_path, "JARVIS_PORT", "9000")
    swap, left = os.replace, iter(range(times))

    def refused(old: Any, new: Any) -> None:
        if next(left, None) is not None:
            raise PermissionError(13, "used by another process")
        swap(old, new)

    monkeypatch.setattr(os, "replace", refused)
    write_setting(tmp_path, "JARVIS_ISLAND", "true")
    kept = read_settings_file(tmp_path / "settings.env")
    assert kept == {"JARVIS_PORT": "9000", "JARVIS_ISLAND": "true"}


def test_settings_saved_at_the_same_moment_are_all_kept(tmp_path) -> None:
    from concurrent.futures import ThreadPoolExecutor

    keys = ["JARVIS_DIRECT", "JARVIS_ISLAND", "JARVIS_SPEAK", "JARVIS_PC_VOICE"]
    for value in ("true", "false") * 10:
        with ThreadPoolExecutor(len(keys)) as pool:
            list(pool.map(lambda k, v=value: write_setting(tmp_path, k, v), keys))
        lines = (tmp_path / SETTINGS_FILE_NAME).read_text(encoding="utf-8").splitlines()
        assert sorted(lines) == sorted(f"{k}={value}" for k in keys)


def test_a_settings_file_that_a_power_cut_emptied(tmp_path) -> None:
    """Windows can leave a file full of zeros. JARVIS did not start any more."""
    (tmp_path / "settings.env").write_bytes(b"\0" * 60)
    assert read_settings_file(tmp_path / "settings.env") == {}
    write_setting(tmp_path, "JARVIS_ISLAND", "false")
    assert (tmp_path / "settings.env").read_text() == "JARVIS_ISLAND=false\n"
