"""The browser version: which files are served, to whom, and how a browser signs in."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from test_remote import (  # noqa: F401  (fixtures)
    PORT,
    PUBLIC,
    TOKEN,
    WS_URL,
    pair_device,
    provider,
    rstate,
)

from jarvis_desktop.api.app import AgentState, create_app, ws_credential
from jarvis_desktop.api.webapp import WebApp
from jarvis_desktop.controller import browser_link


@pytest.fixture
def web(tmp_path: Path) -> WebApp:
    root = tmp_path / "web"
    (root / "_expo").mkdir(parents=True)
    (root / "index.html").write_text("<title>JARVIS</title>", encoding="utf-8")
    (root / "_expo" / "entry-1.js").write_text("1", encoding="utf-8")
    (root / "manifest.webmanifest").write_text("{}", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("secret", encoding="utf-8")
    return WebApp(root)


@pytest.fixture
def local(rstate: AgentState, web: WebApp) -> Iterator[TestClient]:  # noqa: F811
    with TestClient(
        create_app(rstate, web=web),
        base_url=f"http://127.0.0.1:{PORT}",
        headers={"Authorization": f"Bearer {TOKEN}"},
    ) as c:
        yield c


@pytest.fixture
def browser(local: TestClient) -> TestClient:
    return TestClient(local.app, base_url=f"https://{PUBLIC}")


@pytest.mark.parametrize("path", ["/", "/pair", "/home", "/settings", "/task/0a1b-2c"])
def test_screens_open_without_sign_in(browser: TestClient, path: str) -> None:
    r = browser.get(path)
    assert r.status_code == 200 and "JARVIS" in r.text
    assert r.headers["content-type"].startswith("text/html")
    assert r.headers["cache-control"] == "no-cache"
    policy = r.headers["content-security-policy"]
    assert "script-src 'self';" in policy and f"wss://{PUBLIC}" in policy
    assert "frame-ancestors 'none'" in policy
    assert r.headers["x-content-type-options"] == "nosniff"


def test_files_have_fixed_types_and_caching(browser: TestClient) -> None:
    r = browser.get("/_expo/entry-1.js")
    assert r.headers["content-type"].startswith("text/javascript")
    assert "immutable" in r.headers["cache-control"]
    r = browser.get("/manifest.webmanifest")
    assert r.headers["content-type"].startswith("application/manifest+json")


@pytest.mark.parametrize(
    "path",
    [
        "/docs",
        "/openapi.json",
        "/v1/status",
        "/v1/tasks",
        "/secret.txt",
        "/../secret.txt",
        "/%2e%2e/secret.txt",
        "/_expo/..%2f..%2fsecret.txt",
        "/task/../../secret.txt",
        "/_expo",
    ],
)
def test_everything_else_still_needs_sign_in(browser: TestClient, path: str) -> None:
    r = browser.get(path)
    assert r.status_code == 401
    assert "secret" not in r.text.replace("device_secret", "")


def test_only_reading_is_open(browser: TestClient) -> None:
    assert browser.post("/pair", json={}).status_code == 401


def test_other_host_names_get_no_page(local: TestClient) -> None:
    other = TestClient(local.app, base_url="https://evil.example")
    assert other.get("/").status_code >= 400
    assert "JARVIS</title>" not in other.get("/").text


def test_without_built_files_nothing_is_served(rstate: AgentState, tmp_path: Path) -> None:  # noqa: F811
    web = WebApp(tmp_path / "missing")
    assert not web.available
    with TestClient(create_app(rstate, web=web), base_url=f"http://127.0.0.1:{PORT}") as c:
        assert c.get("/").status_code == 401


# --- signing in on the WebSocket ---------------------------------------------------


def offer(credential: str) -> list[str]:
    return ["jarvis.v1", f"jarvis.auth.{credential}"]


def test_browser_signs_in_with_a_subprotocol(local: TestClient, browser: TestClient) -> None:
    device_id, secret = pair_device(local, "iPhone")
    with browser.websocket_connect(
        WS_URL,
        subprotocols=offer(f"{device_id}.{secret}"),
        headers={"Origin": f"https://{PUBLIC}"},
    ) as ws:
        # The credential itself is never sent back.
        assert ws.accepted_subprotocol == "jarvis.v1"
        ws.send_json({"type": "hello", "last_seq": None, "boot_id": None})
        assert ws.receive_json()["type"] == "hello_ok"


@pytest.mark.parametrize("credential", ["", "0" * 16 + ".wrong", "nonsense"])
def test_browser_with_a_bad_credential_is_refused(browser: TestClient, credential: str) -> None:
    with (
        pytest.raises(WebSocketDisconnect),
        browser.websocket_connect(WS_URL, subprotocols=offer(credential)) as ws,
    ):
        ws.receive_json()


def test_removed_browser_is_refused(local: TestClient, browser: TestClient) -> None:
    device_id, secret = pair_device(local, "iPhone")
    assert local.post(f"/v1/devices/{device_id}/revoke").status_code == 200
    with (
        pytest.raises(WebSocketDisconnect),
        browser.websocket_connect(WS_URL, subprotocols=offer(f"{device_id}.{secret}")) as ws,
    ):
        ws.receive_json()


def test_another_web_page_cannot_connect(local: TestClient, browser: TestClient) -> None:
    device_id, secret = pair_device(local, "iPhone")
    with (
        pytest.raises(WebSocketDisconnect),
        browser.websocket_connect(
            WS_URL,
            subprotocols=offer(f"{device_id}.{secret}"),
            headers={"Origin": "https://evil.example"},
        ) as ws,
    ):
        ws.receive_json()


def test_ws_credential_prefers_the_header_for_apps() -> None:
    assert ws_credential({"authorization": "Bearer a.b"}) == ("Bearer a.b", None)
    assert ws_credential({"sec-websocket-protocol": "jarvis.v1, jarvis.auth.a.b"}) == (
        "Bearer a.b",
        "jarvis.v1",
    )


def test_browser_link_keeps_the_code_out_of_requests() -> None:
    link = browser_link(f"https://{PUBLIC}", "ABCD2345")
    assert link == f"https://{PUBLIC}/pair#c=ABCD2345"
    assert "ABCD2345" not in link.split("#")[0]
