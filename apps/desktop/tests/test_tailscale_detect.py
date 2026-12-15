"""Finding the Tailscale CLI on Windows, and the installer signature check."""

from __future__ import annotations

import os
import sys
from pathlib import Path, PureWindowsPath

import pytest

from jarvis_desktop.setup_wizard import (
    find_tailscale,
    tailscale_candidates,
    tailscale_dir_from_image_path,
)


def test_candidates_use_uppercase_env_names() -> None:
    # dict(os.environ) on Windows holds upper-cased names; this used to miss.
    env = {"PROGRAMFILES": r"C:\Program Files", "PATH": ""}
    got = [str(PureWindowsPath(p)) for p in tailscale_candidates(env)]
    assert r"C:\Program Files\Tailscale\tailscale.exe" in got


def test_candidates_include_default_without_env() -> None:
    got = [str(PureWindowsPath(p)) for p in tailscale_candidates({})]
    assert got == [r"C:\Program Files\Tailscale\tailscale.exe"]


@pytest.fixture
def no_service(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ignore a real Tailscale service on the machine running the tests."""
    monkeypatch.setattr("jarvis_desktop.setup_wizard._service_dir", lambda: None)


def test_find_tailscale_in_program_files_with_stale_path(tmp_path: Path, no_service: None) -> None:
    exe = tmp_path / "Tailscale" / "tailscale.exe"
    exe.parent.mkdir()
    exe.write_bytes(b"")
    env = {"PROGRAMFILES": str(tmp_path), "PATH": str(tmp_path / "nothing-here")}
    assert find_tailscale(env) == exe


def test_find_tailscale_none(tmp_path: Path, no_service: None) -> None:
    env = {"PROGRAMFILES": str(tmp_path), "PATH": str(tmp_path), "SystemDrive": str(tmp_path)}
    assert find_tailscale(env) is None


@pytest.mark.parametrize(
    ("image", "folder"),
    [
        (r'"C:\Program Files\Tailscale\tailscaled.exe"', r"C:\Program Files\Tailscale"),
        (r'"D:\Apps\Tailscale\tailscaled.exe" -port 41641', r"D:\Apps\Tailscale"),
        (r"C:\Tailscale\tailscaled.exe", r"C:\Tailscale"),
        (r'"C:\Windows\evil.exe"', None),
        ("", None),
    ],
)
def test_service_image_path(image: str, folder: str | None) -> None:
    got = tailscale_dir_from_image_path(image)
    assert (str(PureWindowsPath(got)) if got else None) == folder


@pytest.mark.parametrize(
    ("output", "org", "ok"),
    [
        ("Valid\nCN=Tailscale Inc., O=Tailscale Inc., L=Toronto, C=CA\n", "Tailscale Inc.", True),
        ('Valid\r\nCN=x, O="Tailscale Inc.", C=CA\r\n', "Tailscale Inc.", True),
        ("NotSigned\n\n", "Tailscale Inc.", False),
        ("HashMismatch\nCN=Tailscale Inc., O=Tailscale Inc.\n", "Tailscale Inc.", False),
        ("Valid\nCN=Evil, O=Tailscale Inc. Fake, C=US\n", "Tailscale Inc.", False),
        ("Valid\nCN=Tailscale Inc., O=Evil Corp\n", "Tailscale Inc.", False),
        ("", "Tailscale Inc.", False),
    ],
)
def test_signature_verdict(output: str, org: str, ok: bool) -> None:
    from jarvis_desktop.connect import signature_verdict

    assert signature_verdict(output, org) is ok


@pytest.mark.skipif(sys.platform != "win32", reason="Authenticode is Windows only")
def test_signature_check_really_runs(tmp_path: Path) -> None:
    from jarvis_desktop.connect import read_signature, signature_verdict

    system_root = os.environ.get("SYSTEMROOT", r"C:\Windows")
    signed = Path(system_root) / "explorer.exe"
    out = read_signature(signed)
    assert out.splitlines()[0].strip() == "Valid", out
    assert signature_verdict(out, "Microsoft Corporation"), out
    assert not signature_verdict(out), out  # not signed by Tailscale
    unsigned = tmp_path / "x.exe"
    unsigned.write_bytes(b"MZ")
    assert not signature_verdict(read_signature(unsigned), "Microsoft Corporation")


def test_backend_state() -> None:
    from jarvis_desktop.connect import backend_state

    assert backend_state('{"BackendState": "NeedsLogin"}') == "NeedsLogin"
    assert backend_state("garbage") is None
    assert backend_state("[]") is None
    assert backend_state("{}") is None
