import re
from dataclasses import replace
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.auth import COOKIE, Auth, hash_token
from app.main import create_app
from app.store import Store
from tests.test_health import make_client

LAN = ("10.1.2.3", 5000)  # inside the test settings' lan_nets (10.0.0.0/8)
REMOTE = ("203.0.113.9", 5000)
GOOD = {"user": "kitty", "password": "hunter2"}
ADMIN = {"X-Kitty-Admin": "1"}


def client_at(peer, store=None, **overrides) -> TestClient:
    base = make_client(mock=True).app.state.settings
    settings = replace(base, auth_password="hunter2", **overrides)
    return TestClient(create_app(settings, store=store or Store(":memory:")), client=peer)


def login(client: TestClient) -> None:
    assert client.post("/api/login", json=GOOD).status_code == 200


def test_disabled_without_a_password_everything_is_open():
    settings = make_client(mock=True).app.state.settings
    client = TestClient(create_app(settings, store=Store(":memory:")), client=REMOTE)
    assert client.get("/api/presence").status_code == 200
    me = client.get("/api/me").json()
    assert me["via"] == "open" and me["authenticated"] and not me["readonly"]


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
    me = client.get("/api/me").json()
    assert me["required"] and not me["authenticated"] and me["via"] is None


@pytest.mark.parametrize(
    "headers",
    [
        {"X-Forwarded-For": "203.0.113.9"},
        {"X-Real-IP": "203.0.113.9"},
        {"Forwarded": "for=203.0.113.9"},
        {"X-Forwarded-For": "10.9.9.9"},
        {"X-Forwarded-For": "10.9.9.9, 203.0.113.9"},
    ],
)
def test_requests_through_a_proxy_are_never_treated_as_lan(headers):
    assert client_at(LAN).get("/api/presence", headers=headers).status_code == 401


def test_static_frontend_is_served_without_a_login(tmp_path):
    (tmp_path / "index.html").write_text("<title>Kitty Kam</title>")
    assert client_at(REMOTE, static_dir=str(tmp_path)).get("/").status_code == 200


def test_login_sets_a_long_lived_cookie_that_holds_no_user_data():
    client = client_at(REMOTE)
    res = client.post("/api/login", json=GOOD)
    cookie = res.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie and "max-age=" in cookie
    assert "secure" not in cookie  # plain http in this test
    assert client.get("/api/presence").status_code == 200
    assert client.get("/api/me").json()["via"] == "session"
    token = client.cookies[COOKIE]
    assert "kitty" not in token and "." not in token  # opaque, not a signed payload


def test_me_tells_you_what_the_server_sees_of_the_connection():
    direct = client_at(LAN).get("/api/me").json()
    assert direct["client_ip"] == "10.1.2.3" and direct["proxied"] is False
    client = client_at(LAN)
    via_proxy = client.get("/api/me", headers={"X-Forwarded-For": "198.51.100.7"}).json()
    assert via_proxy["proxied"] is True and via_proxy["authenticated"] is False
    assert via_proxy["client_ip"] is None  # nothing about the connection for someone not signed in


def test_only_a_hash_of_the_cookie_is_stored():
    store = Store(":memory:")
    client = client_at(REMOTE, store=store)
    login(client)
    token = client.cookies[COOKIE]
    assert store.session_get(hash_token(token)) is not None
    assert store.session_get(token) is None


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


def test_logout_ends_the_session_on_the_server():
    store = Store(":memory:")
    client = client_at(REMOTE, store=store)
    login(client)
    token = client.cookies[COOKIE]
    client.post("/api/logout")
    client.cookies.set(COOKIE, token)  # a copied cookie must be dead too
    assert client.get("/api/presence").status_code == 401


def test_repeated_failures_lock_out_even_the_right_password():
    client = client_at(REMOTE)
    for _ in range(5):
        assert client.post("/api/login", json={**GOOD, "password": "bad"}).status_code == 401
    assert client.post("/api/login", json=GOOD).status_code == 429


def test_failures_are_counted_per_real_client_not_per_proxy():
    client = client_at(LAN)
    attacker = {"X-Forwarded-For": "203.0.113.50"}
    for _ in range(5):
        client.post("/api/login", json={**GOOD, "password": "bad"}, headers=attacker)
    other = {"X-Forwarded-For": "198.51.100.7"}
    assert client.post("/api/login", json=GOOD, headers=other).status_code == 200


def test_guessed_and_malformed_cookies_are_rejected():
    client = client_at(REMOTE)
    for bad in ("garbage", "x" * 43, "a.b.c"):
        client.cookies.set(COOKIE, bad)
        assert client.get("/api/presence").status_code == 401, bad


def test_a_device_session_slides_but_stops_at_the_hard_cap():
    store = Store(":memory:")
    client = client_at(REMOTE, store=store)
    login(client)
    key = hash_token(client.cookies[COOKIE])
    auth: Auth = client.app.state.auth
    start = auth.now()
    first = store.session_get(key)
    assert first.hard_expires - start > timedelta(days=364)

    # Use it 20 days in: idle window is pushed out to 30 days from then.
    auth.now = lambda: start + timedelta(days=20)
    assert client.get("/api/presence").status_code == 200
    assert store.session_get(key).idle_expires >= start + timedelta(days=49)

    # 31 idle days after that: gone.
    auth.now = lambda: start + timedelta(days=52)
    assert client.get("/api/presence").status_code == 401

    # A fresh login is capped by the absolute limit however often it is used.
    auth.now = lambda: start
    login(client)
    key = hash_token(client.cookies[COOKIE])
    for day in range(25, 400, 25):
        auth.now = lambda day=day: start + timedelta(days=day)
        status = client.get("/api/presence").status_code
        assert status == (200 if day < 365 else 401)


def test_the_expired_cookie_is_not_revived_after_the_server_forgets_it():
    store = Store(":memory:")
    client = client_at(REMOTE, store=store)
    login(client)
    store.session_delete_all()
    assert client.get("/api/presence").status_code == 401


def make_invite(client: TestClient, **body):
    """Create an invite through the LAN-only admin API and return the token in its link."""
    admin = TestClient(client.app, client=LAN)
    res = admin.post("/admin/api/invite", json=body, headers=ADMIN)
    assert res.status_code == 200, res.text
    return re.search(r"join=([\w-]+)", res.json()["url"]).group(1), res.json()


def test_a_device_link_signs_in_once_and_only_once():
    client = client_at(REMOTE)
    token, made = make_invite(client, kind="device")
    assert "<svg" in made["qr_svg"]
    assert client.post("/api/join", json={"token": token}).status_code == 200
    assert client.get("/api/me").json()["readonly"] is False
    assert client.get("/api/presence").status_code == 200
    other = TestClient(client.app, client=REMOTE)
    assert other.post("/api/join", json={"token": token}).status_code == 401


def test_an_unknown_or_expired_link_is_refused():
    client = client_at(REMOTE)
    assert client.post("/api/join", json={"token": "x" * 30}).status_code == 401
    token, _ = make_invite(client, kind="device")
    client.app.state.auth.now = lambda: (
        __import__("datetime").datetime.now(__import__("datetime").UTC) + timedelta(minutes=11)
    )
    assert client.post("/api/join", json={"token": token}).status_code == 401


def test_a_guest_link_is_view_only_and_expires_without_extending():
    store = Store(":memory:")
    client = client_at(REMOTE, store=store)
    token, _ = make_invite(client, kind="guest", duration_seconds=3600, readonly=True)
    assert client.post("/api/join", json={"token": token}).status_code == 200
    me = client.get("/api/me").json()
    assert me["readonly"] and me["expires_at"]
    assert client.get("/api/presence").status_code == 200
    assert client.post("/api/journal", json={"kind": "fed"}).status_code == 403
    auth: Auth = client.app.state.auth
    start = auth.now()
    for minutes in (30, 59):  # using it doesn't push the end out
        auth.now = lambda m=minutes: start + timedelta(minutes=m)
        assert client.get("/api/presence").status_code == 200
    auth.now = lambda: start + timedelta(minutes=61)
    assert client.get("/api/presence").status_code == 401


def test_a_guest_can_still_sign_out_but_a_writable_guest_can_write():
    client = client_at(REMOTE)
    token, _ = make_invite(client, kind="guest", duration_seconds=3600, readonly=True)
    client.post("/api/join", json={"token": token})
    assert client.post("/api/logout").status_code == 200
    assert client.get("/api/presence").status_code == 401

    token, _ = make_invite(client, kind="guest", duration_seconds=3600, readonly=False)
    client.post("/api/join", json={"token": token})
    assert client.post("/api/journal", json={"kind": "fed"}).status_code != 403


def test_guest_length_is_limited():
    admin = TestClient(client_at(REMOTE).app, client=LAN)
    for seconds in (0, 30, 40 * 86400):
        res = admin.post(
            "/admin/api/invite", json={"kind": "guest", "duration_seconds": seconds}, headers=ADMIN
        )
        assert res.status_code == 422


def test_admin_is_invisible_from_outside_even_when_signed_in():
    client = client_at(REMOTE)
    login(client)
    for path in ("/admin", "/admin/stats.json", "/admin/api/state"):
        assert client.get(path).status_code == 404
    assert client.post("/admin/api/revoke-all", headers=ADMIN).status_code == 404


@pytest.mark.parametrize("headers", [{"X-Forwarded-For": "203.0.113.9"}, {"X-Real-IP": "1.2.3.4"}])
def test_admin_is_not_reachable_through_the_proxy(headers):
    assert client_at(LAN).get("/admin/stats.json", headers=headers).status_code == 404


def test_admin_refuses_a_hostname_that_could_be_dns_rebinding():
    client = client_at(LAN)
    assert client.get("/admin/stats.json", headers={"Host": "evil.example.com"}).status_code == 404
    assert client.get("/admin/stats.json", headers={"Host": "10.1.14.10:8000"}).status_code == 200
    assert client.get("/admin/stats.json", headers={"Host": "tower:8000"}).status_code == 200


def test_admin_page_and_stats_work_from_the_lan():
    client = client_at(LAN)
    assert "Kitty Kam admin" in client.get("/admin").text
    stats = client.get("/admin/stats.json").json()
    assert stats["sessions_active"] == 0 and stats["new_logins_24h"] == 0


def test_stats_count_logins_and_failures_for_monitoring():
    store = Store(":memory:")
    remote = client_at(REMOTE, store=store)
    remote.post("/api/login", json={**GOOD, "password": "bad"})
    login(remote)
    stats = TestClient(remote.app, client=LAN).get("/admin/stats.json").json()
    assert stats["sessions_active"] == 1
    assert stats["new_logins_1h"] == 1 and stats["new_logins_24h"] == 1
    assert stats["failed_logins_24h"] == 1
    assert stats["last_login_at"]


def test_admin_posts_need_the_header_and_reject_cross_site_origins():
    client = client_at(LAN)
    assert client.post("/admin/api/revoke-all", json={}).status_code == 403
    assert client.post("/admin/api/revoke-all", content="{}").status_code == 415
    cross = {**ADMIN, "Origin": "https://evil.example.com"}
    assert client.post("/admin/api/revoke-all", json={}, headers=cross).status_code == 403
    same = {**ADMIN, "Origin": "http://testserver"}
    assert client.post("/admin/api/revoke-all", json={}, headers=same).status_code == 200


def test_admin_can_sign_out_one_device_or_everyone():
    store = Store(":memory:")
    a, b = client_at(REMOTE, store=store), None
    b = TestClient(a.app, client=REMOTE)
    login(a)
    login(b)
    admin = TestClient(a.app, client=LAN)
    sessions = admin.get("/admin/api/state").json()["sessions"]
    assert len(sessions) == 2
    gone = hash_token(a.cookies[COOKIE])
    assert admin.post("/admin/api/revoke", json={"id": gone}, headers=ADMIN).status_code == 200
    assert a.get("/api/presence").status_code == 401
    assert b.get("/api/presence").status_code == 200
    assert admin.post("/admin/api/revoke-all", json={}, headers=ADMIN).json()["ended"] == 1
    assert b.get("/api/presence").status_code == 401


def test_changing_the_password_signs_everyone_out_and_kills_links():
    store = Store(":memory:")
    old = client_at(REMOTE, store=store)
    login(old)
    token, _ = make_invite(old, kind="device")
    settings = replace(old.app.state.settings, auth_password="a-new-password")
    new = TestClient(create_app(settings, store=store), client=REMOTE)
    new.cookies.set(COOKIE, old.cookies[COOKIE])
    assert new.get("/api/presence").status_code == 401
    assert new.post("/api/join", json={"token": token}).status_code == 401
    assert new.post("/api/login", json={**GOOD, "password": "a-new-password"}).status_code == 200


def test_a_restart_with_the_same_password_keeps_everyone_signed_in():
    store = Store(":memory:")
    old = client_at(REMOTE, store=store)
    login(old)
    again = TestClient(create_app(old.app.state.settings, store=store), client=REMOTE)
    again.cookies.set(COOKIE, old.cookies[COOKIE])
    assert again.get("/api/presence").status_code == 200


def test_live_video_websocket_is_protected_too():
    with (
        pytest.raises(WebSocketDisconnect),
        client_at(REMOTE).websocket_connect("/api/live/inside/ws"),
    ):
        pass
    remote = client_at(REMOTE)
    login(remote)
    with remote.websocket_connect("/api/live/inside/ws") as ws:
        assert ws.receive_json()["type"] == "error"
    with client_at(LAN).websocket_connect("/api/live/inside/ws") as ws:
        assert ws.receive_json()["type"] == "error"


def test_the_app_installs_from_the_login_page_because_pwa_files_need_no_login(tmp_path):
    (tmp_path / "index.html").write_text("<title>Kitty Kam</title>")
    (tmp_path / "manifest.webmanifest").write_text('{"name": "Kitty Kam"}')
    (tmp_path / "sw.js").write_text("// worker")
    (tmp_path / "icon-192.png").write_bytes(b"\x89PNG")
    client = client_at(REMOTE, static_dir=str(tmp_path))
    assert client.get("/api/presence").status_code == 401
    manifest = client.get("/manifest.webmanifest")
    assert manifest.status_code == 200
    assert manifest.headers["content-type"].startswith("application/manifest+json")
    assert client.get("/sw.js").status_code == 200
    assert client.get("/icon-192.png").status_code == 200
