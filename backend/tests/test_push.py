import base64
import json
import os
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import http_ece
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from py_vapid import b64urlencode
from pywebpush import WebPushException, webpush

from app.models import Presence, State, Where
from app.push import (
    PushService,
    away_message,
    clean_prefs,
    duration_text,
    is_push_service,
)
from app.store import Store
from app.tracker import Tracker
from tests.test_health import make_client

NOW = datetime(2026, 12, 20, 15, 0, tzinfo=UTC)
ENDPOINT = "https://fcm.googleapis.com/fcm/send/phone-1"
OTHER = "https://web.push.apple.com/phone-2"


class FakeSender:
    """Stands in for pywebpush: records what would have been sent."""

    def __init__(self):
        self.calls: list[tuple[str, dict]] = []
        self.fail_with: Exception | None = None

    def __call__(self, info, data=None, **kwargs):
        if self.fail_with:
            raise self.fail_with
        self.calls.append((info["endpoint"], json.loads(data)))

    def titles(self, endpoint=None):
        return [m["title"] for e, m in self.calls if endpoint in (None, e)]


def make_service(tmp_path, presence=lambda now: [], sender=None):
    settings = replace(make_client().app.state.settings, data_dir=str(tmp_path))
    store = Store(":memory:")
    sender = sender or FakeSender()
    return PushService(settings, store, presence, sender=sender), store, sender


def subscribe(store, endpoint=ENDPOINT, **prefs):
    store.push_save(
        endpoint, "p256dh-key", "auth-secret", clean_prefs(prefs, ["Pete", "Pedro"]), NOW
    )


# --- identity ------------------------------------------------------------------------


def test_the_senders_key_is_made_once_kept_private_and_reused(tmp_path):
    first, _, _ = make_service(tmp_path)
    again, _, _ = make_service(tmp_path)
    assert first.public_key == again.public_key  # a restart must not orphan every subscription
    assert oct((tmp_path / "vapid_private.pem").stat().st_mode & 0o777) == "0o600"
    raw = base64.urlsafe_b64decode(first.public_key + "==")
    assert len(raw) == 65 and raw[0] == 4  # an uncompressed P-256 point, as browsers expect


# --- preferences ---------------------------------------------------------------------


def test_default_preferences_are_arrivals_and_a_long_absence_alert():
    assert clean_prefs({}, ["Pete", "Pedro"]) == {
        "back": True,
        "left": False,
        "away_hours": 8,
        "cats": None,
    }


def test_preferences_are_checked_and_cat_names_normalised():
    assert clean_prefs({"cats": ["pete"], "away_hours": None, "left": True}, ["Pete", "Pedro"]) == {
        "back": True,
        "left": True,
        "away_hours": None,
        "cats": ["Pete"],
    }
    for bad in (
        {"back": "yes"},
        {"away_hours": 0},
        {"away_hours": 999},
        {"away_hours": True},
        {"away_hours": "8"},
        {"cats": "Pete"},
        {"cats": ["Garfield"]},
        {"cats": [1]},
    ):
        with pytest.raises(ValueError):
            clean_prefs(bad, ["Pete", "Pedro"])


def test_unknown_preference_keys_are_ignored_not_stored():
    assert "evil" not in clean_prefs({"evil": 1}, ["Pete"])


# --- only real push services -----------------------------------------------------------


@pytest.mark.parametrize(
    "endpoint",
    [
        "https://fcm.googleapis.com/fcm/send/abc",
        "https://updates.push.services.mozilla.com/wpush/v2/abc",
        "https://web.push.apple.com/abc",
        "https://wns2-par02p.notify.windows.com/w/?token=abc",
    ],
)
def test_real_push_services_are_accepted(endpoint):
    assert is_push_service(endpoint)


@pytest.mark.parametrize(
    "endpoint",
    [
        "http://fcm.googleapis.com/fcm/send/abc",  # not https
        "https://localhost/push",
        "https://127.0.0.1/push",
        "https://10.0.0.5:8000/api",
        "https://evil.example.com/push",
        "https://fcm.googleapis.com.evil.example.com/push",  # a look-alike
        "https://notgoogleapis.com/push",
        "https://fcm.googleapis.com@evil.example.com/push",  # the real host is after the @
        "file:///etc/passwd",
        "",
    ],
)
def test_anything_else_is_refused_so_the_server_cannot_be_aimed_at_your_network(endpoint):
    assert not is_push_service(endpoint)


# --- who is told about arrivals and departures ----------------------------------------


def entries(*items):
    return [(NOW - timedelta(minutes=m), kind, cat) for m, kind, cat in items]


def test_arrivals_go_to_phones_that_want_them_and_departures_only_if_asked_for(tmp_path):
    service, store, sender = make_service(tmp_path)
    subscribe(store, ENDPOINT)  # defaults: arrivals only
    subscribe(store, OTHER, left=True)
    service.notify_entries(entries((1, "arrived", "Pete"), (1, "left", "Pedro")), now=NOW)
    assert sender.titles(ENDPOINT) == ["Pete is back"]
    assert sorted(sender.titles(OTHER)) == ["Pedro wandered off", "Pete is back"]


def test_a_phone_can_follow_just_one_cat(tmp_path):
    service, store, sender = make_service(tmp_path)
    subscribe(store, ENDPOINT, cats=["Pedro"])
    service.notify_entries(entries((1, "arrived", "Pete"), (1, "arrived", "Pedro")), now=NOW)
    assert sender.titles() == ["Pedro is back"]


def test_old_entries_are_never_announced(tmp_path):
    # After a restart or a backfill the journal is rebuilt; that must not replay yesterday's news.
    service, store, sender = make_service(tmp_path)
    subscribe(store)
    service.notify_entries(entries((16, "arrived", "Pete"), (600, "arrived", "Pedro")), now=NOW)
    assert sender.calls == []


def test_nothing_is_sent_twice_even_if_the_same_entry_shows_up_again(tmp_path):
    service, store, sender = make_service(tmp_path)
    subscribe(store)
    for _ in range(3):  # e.g. an entry deleted and re-derived
        service.notify_entries(entries((1, "arrived", "Pete")), now=NOW)
    assert sender.titles() == ["Pete is back"]


def test_a_return_says_how_long_the_cat_was_away(tmp_path):
    service, store, sender = make_service(tmp_path)
    subscribe(store)
    store.journal_add(NOW - timedelta(hours=3, minutes=10), "left", "Pete", "auto")
    service.notify_entries(entries((0, "arrived", "Pete")), now=NOW)
    assert sender.calls[0][1]["body"] == "Away for 3 h 10 min"


def test_a_return_with_no_known_departure_still_reads_sensibly(tmp_path):
    service, store, sender = make_service(tmp_path)
    subscribe(store)
    service.notify_entries(entries((0, "arrived", "Pete")), now=NOW)
    assert sender.calls[0][1]["body"] == "Seen on the cameras"


def test_the_message_carries_what_the_phone_needs_to_show_and_open_it(tmp_path):
    service, store, sender = make_service(tmp_path)
    subscribe(store)
    service.notify_entries(entries((0, "arrived", "Pete")), now=NOW)
    message = sender.calls[0][1]
    assert message["title"] == "Pete is back" and message["tag"] == "back:Pete"
    assert message["url"] == "/#who" and message["icon"] == "/icon-192.png"


# --- the "away for more than N hours" alert -----------------------------------------


def away(cat, hours_ago):
    since = NOW - timedelta(hours=hours_ago)
    return Presence(cat, State.AWAY, since, since - timedelta(minutes=10), Where.OUTSIDE)


def test_the_away_alert_fires_once_when_an_absence_crosses_the_limit(tmp_path):
    service, store, sender = make_service(tmp_path, presence=lambda now: [away("Pedro", 8.1)])
    subscribe(store, away_hours=8)
    service.check_away(NOW)
    service.check_away(NOW + timedelta(minutes=1))  # the minute-by-minute check must not repeat it
    assert sender.titles() == ["Pedro has been away over 8 hours"]


def test_no_alert_before_the_limit_and_none_for_old_news(tmp_path):
    for hours_ago, expected in (
        (7, 0),
        (8.2, 1),
        (12, 0),
    ):  # not yet / just crossed / crossed long ago
        service, store, sender = make_service(
            tmp_path, presence=lambda now, h=hours_ago: [away("Pedro", h)]
        )
        subscribe(store, away_hours=8)
        service.check_away(NOW)
        assert len(sender.calls) == expected, hours_ago


def test_the_away_alert_can_be_turned_off(tmp_path):
    service, store, sender = make_service(tmp_path, presence=lambda now: [away("Pedro", 8.1)])
    subscribe(store, away_hours=None)
    service.check_away(NOW)
    assert sender.calls == []


def test_each_phone_has_its_own_limit_and_cats(tmp_path):
    service, store, sender = make_service(
        tmp_path, presence=lambda now: [away("Pedro", 4.1), away("Pete", 4.1)]
    )
    subscribe(store, ENDPOINT, away_hours=4, cats=["Pedro"])
    subscribe(store, OTHER, away_hours=8)  # not crossed yet for this one
    service.check_away(NOW)
    assert [(e, m["title"]) for e, m in sender.calls] == [
        (ENDPOINT, away_message("Pedro", 4)["title"])
    ]


def test_a_cat_that_is_home_or_never_seen_raises_no_alert(tmp_path):
    here = Presence("Pete", State.HERE, NOW, NOW, Where.INSIDE)
    unknown = Presence("Pedro", State.UNKNOWN, None, None, None)
    service, store, sender = make_service(tmp_path, presence=lambda now: [here, unknown])
    subscribe(store)
    service.check_away(NOW)
    assert sender.calls == []


def test_a_new_absence_gets_its_own_alert(tmp_path):
    absence = {"since": NOW - timedelta(hours=8, minutes=5)}
    service, store, sender = make_service(
        tmp_path,
        presence=lambda now: [
            Presence("Pedro", State.AWAY, absence["since"], absence["since"], Where.OUTSIDE)
        ],
    )
    subscribe(store, away_hours=8)
    service.check_away(NOW)
    later = NOW + timedelta(hours=12)
    absence["since"] = later - timedelta(hours=8, minutes=5)  # he came back, then left again
    service.check_away(later)
    service.check_away(later + timedelta(minutes=1))  # the repeat check adds nothing
    assert len(sender.calls) == 2


# --- when sending goes wrong ---------------------------------------------------------


def failure(status):
    class Response:
        status_code = status

    return WebPushException("push service said no", response=Response())


@pytest.mark.parametrize("status", [404, 410])
def test_a_subscription_the_push_service_says_is_gone_is_forgotten(tmp_path, status):
    service, store, sender = make_service(tmp_path)
    subscribe(store)
    sender.fail_with = failure(status)
    service.notify_entries(entries((0, "arrived", "Pete")), now=NOW)
    assert store.push_get(ENDPOINT) is None


def test_a_temporary_failure_keeps_the_subscription_and_never_crashes(tmp_path):
    service, store, sender = make_service(tmp_path)
    subscribe(store)
    sender.fail_with = failure(500)
    service.notify_entries(entries((0, "arrived", "Pete")), now=NOW)
    assert store.push_get(ENDPOINT) is not None
    sender.fail_with = RuntimeError("network down")
    service.notify_entries(entries((0, "left", "Pete")), now=NOW)  # still no exception
    assert store.push_get(ENDPOINT) is not None


def test_a_test_notification_goes_to_that_phone_only(tmp_path):
    service, store, sender = make_service(tmp_path)
    subscribe(store, ENDPOINT)
    subscribe(store, OTHER)
    assert service.send_test(ENDPOINT) is True
    assert sender.calls[0][0] == ENDPOINT and len(sender.calls) == 1
    assert service.send_test("https://fcm.googleapis.com/unknown") is False


def test_unsubscribing_also_forgets_what_that_phone_was_told(tmp_path):
    service, store, sender = make_service(tmp_path)
    subscribe(store)
    service.notify_entries(entries((0, "arrived", "Pete")), now=NOW)
    store.push_delete(ENDPOINT)
    subscribe(store)  # the same phone subscribes again later
    service.notify_entries(entries((0, "arrived", "Pete")), now=NOW)
    assert len(sender.calls) == 2


# --- the real thing: encryption and identity ---------------------------------------------


class FakeSession:
    """Catches the HTTP request pywebpush would make, so the real crypto can be checked offline."""

    def __init__(self):
        self.requests = []

    def post(self, url, data=None, headers=None, timeout=None):
        self.requests.append((url, data, headers))

        class Created:
            status_code = 201
            text = ""
            headers: dict = {}  # noqa: RUF012

        return Created()


def test_a_real_message_is_encrypted_for_the_phone_and_signed_as_us(tmp_path):
    session = FakeSession()

    def real_sender(info, **kwargs):
        return webpush(info, requests_session=session, **kwargs)

    settings = replace(make_client().app.state.settings, data_dir=str(tmp_path))
    store = Store(":memory:")
    service = PushService(settings, store, lambda now: [], sender=real_sender)

    # The phone's side: its own key pair and secret, as a browser would create.
    phone_key = ec.generate_private_key(ec.SECP256R1())
    p256dh = b64urlencode(
        phone_key.public_key().public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
        )
    )
    auth = os.urandom(16)
    store.push_save(ENDPOINT, p256dh, b64urlencode(auth), clean_prefs({}, ["Pete"]), NOW)

    assert service.send_test(ENDPOINT) is True
    [(url, body, headers)] = session.requests
    assert url == ENDPOINT

    # Only the phone can read it.
    message = json.loads(
        http_ece.decrypt(body, private_key=phone_key, auth_secret=auth, version="aes128gcm")
    )
    assert message["title"] == "Kitty Kam" and message["icon"] == "/icon-192.png"

    # And the push service can tell it came from us.
    assert headers["Content-Encoding"] == "aes128gcm" and int(headers["TTL"]) > 0
    scheme, _, fields = headers["Authorization"].partition(" ")
    assert scheme == "vapid"
    parts = dict(f.strip().split("=", 1) for f in fields.split(","))
    assert parts["k"] == service.public_key
    claims = json.loads(base64.urlsafe_b64decode(parts["t"].split(".")[1] + "=="))
    assert claims["aud"] == "https://fcm.googleapis.com" and claims["sub"] == settings.push_contact


# --- end to end through the tracker ----------------------------------------------------


def test_a_cat_leaving_and_coming_back_notifies_through_the_whole_pipeline(tmp_path):
    settings = replace(make_client().app.state.settings, data_dir=str(tmp_path))
    store = Store(":memory:")
    tracker = Tracker(settings, store)
    sender = FakeSender()
    service = PushService(settings, store, tracker.presence, sender=sender)
    tracker.on_new_entries = service.notify_entries
    subscribe(store, left=True)

    now = datetime.now(UTC)

    def event(event_id, camera, start, end=None):
        return {
            "id": event_id,
            "label": "cat",
            "camera": camera,
            "sub_label": ["Pete", 0.9],
            "start_time": start.timestamp(),
            "end_time": end.timestamp() if end else None,
            "frame_time": (end or now).timestamp(),
        }

    # Last seen outside 12 minutes ago: the 10 minute gap has just run out, so he wandered off.
    tracker.ingest(event("e1", "cam_out", now - timedelta(minutes=13), now - timedelta(minutes=12)))
    assert sender.titles() == ["Pete wandered off"]
    # He is on the inside camera again.
    tracker.ingest(event("e2", "cam_in", now - timedelta(seconds=10)))
    assert sender.titles() == ["Pete wandered off", "Pete is back"]
    assert sender.calls[1][1]["body"].startswith("Away for")


def test_duration_text_matches_the_wording_in_the_app():
    assert [
        duration_text(s) for s in (20, 45 * 60, 2 * 3600, 3 * 3600 + 10 * 60, 26 * 3600, 2 * 86400)
    ] == [
        "under a minute",
        "45 min",
        "2 h",
        "3 h 10 min",
        "1 d 2 h",
        "2 d",
    ]
