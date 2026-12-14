"""Unit: configuration loading and the loopback-only bind rule."""

from __future__ import annotations

import pytest

from jarvis_desktop.config import ConfigError, Settings, validate_bind_host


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
    from pathlib import Path

    from jarvis_desktop import config

    monkeypatch.setattr(config.sys, "platform", "win32")
    assert (
        config.default_data_dir({"LOCALAPPDATA": "C:/Users/u/AppData/Local"})
        == Path("C:/Users/u/AppData/Local") / "Jarvis"
    )


def test_default_data_dir_posix(monkeypatch) -> None:
    from pathlib import Path

    from jarvis_desktop import config

    monkeypatch.setattr(config.sys, "platform", "linux")
    assert config.default_data_dir({"XDG_STATE_HOME": "/s"}) == Path("/s/jarvis")
