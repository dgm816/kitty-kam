import base64
import time
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.auth import COOKIE, Auth
from app.main import create_app
from app.store import Store
from tests.test_health import make_client

LAN = ("10.1.2.3", 5000)  # inside the test settings' lan_nets (10.0.0.0/8)
REMOTE = ("203.0.113.9", 5000)
GOOD = {"user": "kitty", "password": "hunter2"}


def client_at(peer, **overrides) -> TestClient:
    base = make_client(mock=True).app.state.settings
    settings = replace(base, auth_password="hunter2", secret="test-secret", **overrides)
    return TestClient(create_app(settings, store=Store(":memory:")), client=peer)


def test_disabled_without_a_password_everything_is_open():
    client = TestClient(
        create_app(make_client().app.state.settings, store=Store(":memory:")), client=REMOTE
    )
    assert client.get("/api/presence").status_code == 200
    assert client.get("/api/me").json() == {"required": False, "authenticated": True, "via": "open"}


def test_lan_client_connecting_directly_skips_the_login():
    client = client_at(LAN)
    assert client.get("/api/presence").status_code == 200
    assert client.get("/api/me").json()["via"] == "lan"


def test_remote_client_needs_to_log_in_but_health_stays_open():
    client = client_at(REMOTE)
    assert client.get("/api/presence").status_code == 401
    assert client.get("/api/status").status_code == 401
    assert client.get("/api/live/inside/snapshot").status_code == 401
    assert client.get("/api/health").status_code == 200  # the Docker healthcheck needs this
    assert client.get("/api/me").json() == {"required": True, "authenticated": False, "via": None}


@pytest.mark.parametrize(
    "headers",
    [
        {"X-Forwarded-For": "203.0.113.9"},
        {"X-Real-IP": "203.0.113.9"},
        {"Forwarded": "for=203.0.113.9"},
        # A remote user forging a LAN address through our proxy must not get in either.
        {"X-Forwarded-For": "10.9.9.9"},
        {"X-Forwarded-For": "10.9.9.9, 203.0.113.9"},
    ],
)
def test_requests_through_a_proxy_are_never_treated_as_lan(headers):
    # The proxy (NPM) itself sits on the LAN, so the peer address alone proves nothing.
    client = client_at(LAN)
    assert client.get("/api/presence", headers=headers).status_code == 401


def test_static_frontend_is_served_without_a_login(tmp_path):
    (tmp_path / "index.html").write_text("<title>Kitty Kam</title>")
    client = client_at(REMOTE, static_dir=str(tmp_path))
    assert client.get("/").status_code == 200


def test_login_sets_a_session_cookie_that_unlocks_the_api():
    client = client_at(REMOTE)
    res = client.post("/api/login", json=GOOD)
    assert res.status_code == 200
    assert '"' not in res.headers["set-cookie"].split(";")[0]  # value must not need quoting
    cookie = res.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie and "max-age=" in cookie
    assert "secure" not in cookie  # plain http in this test
    assert client.get("/api/presence").status_code == 200
    assert client.get("/api/me").json()["via"] == "session"


def test_cookie_is_marked_secure_behind_an_https_proxy():
    res = client_at(REMOTE).post("/api/login", json=GOOD, headers={"X-Forwarded-Proto": "https"})
    assert "secure" in res.headers["set-cookie"].lower()


@pytest.mark.parametrize(
    "creds", [{"user": "kitty", "password": "nope"}, {"user": "root", "password": "hunter2"}]
)
def test_wrong_credentials_are_rejected(creds):
    client = client_at(REMOTE)
    assert client.post("/api/login", json=creds).status_code == 401
    assert client.get("/api/presence").status_code == 401


def test_logout_ends_the_session():
    client = client_at(REMOTE)
    client.post("/api/login", json=GOOD)
    client.post("/api/logout")
    assert client.get("/api/presence").status_code == 401


def test_repeated_failures_lock_out_even_the_right_password():
    client = client_at(REMOTE)
    for _ in range(5):
        assert client.post("/api/login", json={**GOOD, "password": "bad"}).status_code == 401
    assert client.post("/api/login", json=GOOD).status_code == 429


def test_failures_are_counted_per_real_client_not_per_proxy():
    # All remote users arrive from the proxy's address; one attacker must not lock out everyone.
    client = client_at(LAN)
    attacker = {"X-Forwarded-For": "203.0.113.50"}
    for _ in range(5):
        client.post("/api/login", json={**GOOD, "password": "bad"}, headers=attacker)
    other = {"X-Forwarded-For": "198.51.100.7"}
    assert client.post("/api/login", json=GOOD, headers=other).status_code == 200


def test_tampered_forged_and_expired_cookies_are_rejected():
    client = client_at(REMOTE)
    client.post("/api/login", json=GOOD)
    token = client.cookies[COOKIE]
    client.cookies.clear()  # otherwise the valid cookie would be sent alongside each bad one

    payload, _, signature = token.partition(".")
    forged_payload = (
        base64.urlsafe_b64encode(f"kitty|{int(time.time()) + 10**9}".encode()).decode().rstrip("=")
    )

    for bad in (
        f"{payload}.{'0' * len(signature)}",
        f"{forged_payload}.{signature}",
        "garbage",
        "",
    ):
        client.cookies.set(COOKIE, bad)
        assert client.get("/api/presence").status_code == 401, bad

    settings = client.app.state.settings
    auth = Auth(settings)
    long_ago = base64.urlsafe_b64encode(b"kitty|1000").decode().rstrip("=")
    client.cookies.set(COOKIE, f"{long_ago}.{auth._sign(long_ago)}")  # validly signed but expired
    assert client.get("/api/presence").status_code == 401


def test_a_token_signed_with_another_secret_is_rejected():
    mine = client_at(REMOTE)
    theirs = Auth(replace(mine.app.state.settings, secret="a-different-secret"))
    mine.cookies.set(COOKIE, theirs.make_token())
    assert mine.get("/api/presence").status_code == 401


def test_live_video_websocket_is_protected_too():
    with (
        pytest.raises(WebSocketDisconnect),
        client_at(REMOTE).websocket_connect("/api/live/inside/ws"),
    ):
        pass
    remote = client_at(REMOTE)
    remote.post("/api/login", json=GOOD)
    with remote.websocket_connect(
        "/api/live/inside/ws"
    ) as ws:  # mock mode answers with an error message
        assert ws.receive_json()["type"] == "error"
    with client_at(LAN).websocket_connect("/api/live/inside/ws") as ws:
        assert ws.receive_json()["type"] == "error"


def test_session_key_is_stored_so_logins_survive_a_restart(tmp_path):
    settings = replace(make_client().app.state.settings, auth_password="x", data_dir=str(tmp_path))
    token = Auth(settings).make_token()
    assert Auth(settings)._verify(token)  # a new instance (restart) reads the same key
    assert oct((tmp_path / "secret.key").stat().st_mode & 0o777) == "0o600"


def test_the_app_installs_from_the_login_page_because_pwa_files_need_no_login(tmp_path):
    # Browsers fetch the manifest and service worker without credentials, and "install" must work
    # before anyone has signed in. They are static files, outside the guarded /api.
    (tmp_path / "index.html").write_text("<title>Kitty Kam</title>")
    (tmp_path / "manifest.webmanifest").write_text('{"name": "Kitty Kam"}')
    (tmp_path / "sw.js").write_text("// worker")
    (tmp_path / "icon-192.png").write_bytes(b"\x89PNG")
    client = client_at(REMOTE, static_dir=str(tmp_path))
    assert client.get("/api/presence").status_code == 401  # the data is still locked
    manifest = client.get("/manifest.webmanifest")
    assert manifest.status_code == 200
    assert manifest.headers["content-type"].startswith("application/manifest+json")
    assert client.get("/sw.js").status_code == 200
    assert client.get("/icon-192.png").status_code == 200
