from dataclasses import replace
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from app.main import MAX_PUSH_SUBSCRIPTIONS, create_app
from app.push import PushService
from app.store import Store
from tests.test_health import make_client
from tests.test_push import ENDPOINT, OTHER, FakeSender

KEYS = {"p256dh": "BPhoneKey_-abc123", "auth": "authSecret_-xyz"}


def api(tmp_path, peer=("10.1.2.3", 5000), password="", sender=None):
    settings = replace(
        make_client().app.state.settings, data_dir=str(tmp_path), auth_password=password, secret="s"
    )
    store = Store(":memory:")
    sender = sender or FakeSender()
    push = PushService(settings, store, lambda now: [], sender=sender)
    app = create_app(settings, store=store, push=push)
    return TestClient(app, client=peer), store, sender


def subscribe(client, endpoint=ENDPOINT, **extra):
    return client.post("/api/push/subscribe", json={"endpoint": endpoint, "keys": KEYS, **extra})


def test_push_is_locked_behind_the_login_like_everything_else(tmp_path):
    client, _, _ = api(tmp_path, peer=("203.0.113.9", 5000), password="hunter2")
    assert client.get("/api/push/config").status_code == 401
    assert subscribe(client).status_code == 401
    assert client.post("/api/push/test", json={"endpoint": ENDPOINT}).status_code == 401


def test_the_config_gives_a_phone_what_it_needs_to_subscribe(tmp_path):
    client, _, _ = api(tmp_path)
    body = client.get("/api/push/config").json()
    assert len(body["public_key"]) == 87  # a base64url P-256 point
    assert body["cats"] == ["Pete", "Pedro"]
    assert body["defaults"] == {"back": True, "left": False, "away_hours": 8, "cats": None}


def test_subscribing_stores_the_phone_with_the_default_preferences(tmp_path):
    client, store, _ = api(tmp_path)
    reply = subscribe(client).json()
    assert (
        reply["subscribed"] and reply["prefs"]["back"] is True and reply["prefs"]["away_hours"] == 8
    )
    saved = store.push_get(ENDPOINT)
    assert (saved.p256dh, saved.auth) == (KEYS["p256dh"], KEYS["auth"])
    assert (
        client.get("/api/push/subscription", params={"endpoint": ENDPOINT}).json()["subscribed"]
        is True
    )


def test_a_phone_can_choose_its_notifications_and_change_its_mind(tmp_path):
    client, _, _ = api(tmp_path)
    subscribe(client, prefs={"left": True, "away_hours": None, "cats": ["pedro"]})
    prefs = client.get("/api/push/subscription", params={"endpoint": ENDPOINT}).json()["prefs"]
    assert prefs == {"back": True, "left": True, "away_hours": None, "cats": ["Pedro"]}
    changed = client.put(
        "/api/push/prefs", json={"endpoint": ENDPOINT, "prefs": {"back": False}}
    ).json()
    assert (
        changed["prefs"]["back"] is False and changed["prefs"]["away_hours"] == 8
    )  # others reset to defaults


def test_subscribing_again_updates_the_phone_instead_of_duplicating_it(tmp_path):
    client, store, _ = api(tmp_path)
    subscribe(client)
    subscribe(client, prefs={"left": True})
    assert len(store.push_all()) == 1 and store.push_get(ENDPOINT).prefs["left"] is True


def test_unsubscribing_removes_the_phone(tmp_path):
    client, store, _ = api(tmp_path)
    subscribe(client)
    assert client.post("/api/push/unsubscribe", json={"endpoint": ENDPOINT}).json() == {
        "subscribed": False
    }
    assert store.push_get(ENDPOINT) is None
    assert (
        client.post("/api/push/unsubscribe", json={"endpoint": ENDPOINT}).status_code == 200
    )  # harmless to repeat


def test_the_test_button_sends_to_that_phone(tmp_path):
    client, _, sender = api(tmp_path)
    subscribe(client)
    assert client.post("/api/push/test", json={"endpoint": ENDPOINT}).json() == {"sent": True}
    assert sender.titles() == ["Kitty Kam"]


def test_unknown_phones_get_a_clear_not_found(tmp_path):
    client, _, _ = api(tmp_path)
    assert client.post("/api/push/test", json={"endpoint": ENDPOINT}).status_code == 404
    assert (
        client.put("/api/push/prefs", json={"endpoint": ENDPOINT, "prefs": {}}).status_code == 404
    )
    assert client.get("/api/push/subscription", params={"endpoint": ENDPOINT}).json() == {
        "subscribed": False,
        "prefs": None,
    }


@pytest.mark.parametrize(
    "endpoint",
    [
        "https://evil.example.com/push",
        "http://fcm.googleapis.com/x",
        "https://127.0.0.1/x",
        "https://10.0.0.5/x",
        "not a url",
    ],
)
def test_only_real_push_services_can_be_subscribed_so_the_server_cannot_be_aimed_at_the_lan(
    tmp_path, endpoint
):
    client, store, _ = api(tmp_path)
    assert subscribe(client, endpoint=endpoint).status_code == 422
    assert store.push_all() == []


def test_bad_keys_and_bad_preferences_are_rejected(tmp_path):
    client, store, _ = api(tmp_path)
    for keys in (
        {"p256dh": "", "auth": "x"},
        {"p256dh": "has spaces!", "auth": "x"},
        {"auth": "x"},
    ):
        assert (
            client.post(
                "/api/push/subscribe", json={"endpoint": ENDPOINT, "keys": keys}
            ).status_code
            == 422
        )
    assert subscribe(client, prefs={"away_hours": 0}).status_code == 422
    assert subscribe(client, prefs={"cats": ["Garfield"]}).status_code == 422
    assert store.push_all() == []


def test_the_number_of_phones_is_capped(tmp_path):
    client, store, _ = api(tmp_path)
    for i in range(MAX_PUSH_SUBSCRIPTIONS):
        store.push_save(
            f"https://fcm.googleapis.com/fcm/send/{i}",
            "k",
            "a",
            {},
            datetime.now(UTC),
        )
    assert subscribe(client, endpoint=OTHER).status_code == 409
    assert (
        subscribe(client, endpoint="https://fcm.googleapis.com/fcm/send/3").status_code == 200
    )  # existing ones can still update
