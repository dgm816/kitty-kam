"""Web push notifications: tell phones when a cat comes back, wanders off, or has been away a while.

How it works: each phone subscribes once (the browser hands it an address at Apple's, Google's or
Mozilla's push service plus encryption keys) and tells us what it wants to hear about. When
something happens we encrypt a short message for each interested phone and post it to that address.
The push service only relays it; the text is end-to-end encrypted.

Nothing here is sent twice: every message a phone has been told is remembered by key.
"""

import json
import logging
from collections.abc import Callable, Iterable
from concurrent.futures import Executor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlparse

from cryptography.hazmat.primitives import serialization
from py_vapid import Vapid02, b64urlencode
from pywebpush import WebPushException, webpush

from .config import Settings
from .models import Presence, PushSubscription, State
from .store import Store

log = logging.getLogger(__name__)

# Only entries this fresh are announced, so a restart or backfill never replays old news.
FRESH = timedelta(minutes=15)
# An "away for N hours" alert goes out when the absence crosses N, within this window afterwards.
AWAY_WINDOW = timedelta(minutes=30)
# How long a push service should hold a message for a phone that is off or out of signal.
TTL_SECONDS = 60 * 60

DEFAULT_PREFS = {"back": True, "left": False, "away_hours": 8, "cats": None}

# We post to whatever address a subscriber gives us, so only real push services are allowed:
# otherwise a logged-in person could aim this server at anything on your network.
_PUSH_HOST_SUFFIXES = (
    "googleapis.com",  # Chrome, Edge, Samsung, Opera (FCM)
    "mozilla.com",  # Firefox
    "push.apple.com",  # Safari, iPhone and iPad web apps
    "notify.windows.com",  # Edge on Windows
)


def is_push_service(endpoint: str) -> bool:
    url = urlparse(endpoint)
    host = (url.hostname or "").lower()
    return url.scheme == "https" and any(
        host == s or host.endswith("." + s) for s in _PUSH_HOST_SUFFIXES
    )


def clean_prefs(raw: dict, known_cats: Iterable[str]) -> dict:
    """Validate preferences from a phone, filling in defaults. Raises ValueError if they're bad."""
    known = {c.lower(): c for c in known_cats}
    prefs = {**DEFAULT_PREFS, **{k: v for k, v in raw.items() if k in DEFAULT_PREFS}}
    for flag in ("back", "left"):
        if not isinstance(prefs[flag], bool):
            raise ValueError(f"{flag} must be true or false")
    hours = prefs["away_hours"]
    if hours is not None and (
        isinstance(hours, bool) or not isinstance(hours, int | float) or not 1 <= hours <= 168
    ):
        raise ValueError("away_hours must be between 1 and 168, or null to turn it off")
    cats = prefs["cats"]
    if cats is not None:
        if not isinstance(cats, list) or not all(isinstance(c, str) for c in cats):
            raise ValueError("cats must be a list of names, or null for all")
        unknown = [c for c in cats if c.lower() not in known]
        if unknown:
            raise ValueError(f"unknown cat: {unknown[0]}")
        prefs["cats"] = [known[c.lower()] for c in cats]
    return prefs


def duration_text(seconds: float) -> str:
    """ "under a minute", "45 min", "2 h 10 min", "2 d 4 h": the same wording as the app."""
    minutes = round(seconds / 60)
    if minutes < 1:
        return "under a minute"
    if minutes < 60:
        return f"{minutes} min"
    hours = minutes // 60
    if hours >= 24:
        days = hours // 24
        return f"{days} d {hours % 24} h" if hours % 24 else f"{days} d"
    return f"{hours} h {minutes % 60} min" if minutes % 60 else f"{hours} h"


# --- the messages --------------------------------------------------------------------------


def arrival_message(cat: str, away_for: timedelta | None) -> dict:
    body = (
        f"Away for {duration_text(away_for.total_seconds())}" if away_for else "Seen on the cameras"
    )
    return {"title": f"{cat} is back", "body": body, "tag": f"back:{cat}", "url": "/#who"}


def departure_message(cat: str, gap: timedelta) -> dict:
    body = f"Not seen for {duration_text(gap.total_seconds())}"
    return {"title": f"{cat} wandered off", "body": body, "tag": f"left:{cat}", "url": "/#who"}


def away_message(cat: str, hours: float) -> dict:
    shown = f"{hours:g} hour{'s' if hours != 1 else ''}"
    return {
        "title": f"{cat} has been away over {shown}",
        "body": "Not seen on either camera",
        "tag": f"away:{cat}",
        "url": "/#who",
    }


def test_message() -> dict:
    return {
        "title": "Kitty Kam",
        "body": "Notifications are working on this device.",
        "tag": "test",
        "url": "/#settings",
    }


# --- the service ---------------------------------------------------------------------------

Sender = Callable[..., object]


class PushService:
    """Owns the VAPID key, the subscriptions' rules, and the sending."""

    def __init__(
        self,
        settings: Settings,
        store: Store,
        presence: Callable[[datetime], list[Presence]],
        sender: Sender = webpush,
        executor: Executor | None = None,
    ):
        self.settings = settings
        self.store = store
        self._presence = presence
        self._send = sender
        self._executor = executor  # None sends inline, which is what the tests want
        self._key: Vapid02 | None = None

    # --- the sender's identity ---------------------------------------

    @property
    def _vapid(self) -> Vapid02:
        """Our signing key: made on first use and kept in the data folder, so restarts reuse it."""
        if self._key is None:
            path = Path(self.settings.data_dir) / "vapid_private.pem"
            if path.exists():
                key = Vapid02.from_file(str(path))
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                key = Vapid02()
                key.generate_keys()
                key.save_key(str(path))
                path.chmod(0o600)
            # RFC 8292 allows an https: contact as well as mailto:, but py-vapid's strict check only
            # accepts mailto:, which would reject every message sent with the default https contact.
            key.conf["no-strict"] = self.settings.push_contact.startswith("https://")
            self._key = key
        return self._key

    @property
    def public_key(self) -> str:
        """What a browser needs to subscribe to us (the 'application server key')."""
        raw = self._vapid.public_key.public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
        )
        return b64urlencode(raw)

    # --- sending ------------------------------------------------------

    def _submit(self, fn: Callable, *args) -> None:
        if self._executor is None:
            fn(*args)
        else:
            self._executor.submit(fn, *args)

    def _deliver(self, sub: PushSubscription, message: dict) -> bool:
        """Send one message. Forgets the subscription if the push service says it is gone."""
        try:
            self._send(
                {"endpoint": sub.endpoint, "keys": {"p256dh": sub.p256dh, "auth": sub.auth}},
                data=json.dumps({**message, "icon": "/icon-192.png", "badge": "/icon-192.png"}),
                vapid_private_key=self._vapid,
                vapid_claims={"sub": self.settings.push_contact},
                ttl=TTL_SECONDS,
                timeout=10,
            )
            return True
        except WebPushException as exc:
            status = getattr(exc.response, "status_code", None)
            if status in (404, 410):  # the phone unsubscribed or the app was removed
                self.store.push_delete(sub.endpoint)
                log.info("push subscription expired, removed (HTTP %s)", status)
            else:
                log.warning("push failed (HTTP %s): %s", status, exc)
            return False
        except Exception:
            log.exception("push failed")
            return False

    def send_test(self, endpoint: str) -> bool:
        sub = self.store.push_get(endpoint)
        return self._deliver(sub, test_message()) if sub else False

    # --- who wants to hear about what ---------------------------------

    @staticmethod
    def _wants_cat(sub: PushSubscription, cat: str) -> bool:
        cats = sub.prefs.get("cats")
        return cats is None or cat in cats

    def notify_entries(
        self, entries: Iterable[tuple[datetime, str, str]], now: datetime | None = None
    ) -> None:
        """Announce journal entries that were just created (arrivals and departures)."""
        now = now or datetime.now(UTC)
        gap = self.settings.rules().gap
        subs = self.store.push_all()
        for at, kind, cat in entries:
            if now - at > FRESH:
                continue  # old news: a restart, or the backlog being loaded
            if kind == "arrived":
                left = self.store.journal_last_left_before(cat, at)
                message = arrival_message(cat, at - left if left else None)
                wants = "back"
            elif kind == "left":
                message, wants = departure_message(cat, gap), "left"
            else:
                continue
            for sub in subs:
                if not (sub.prefs.get(wants) and self._wants_cat(sub, cat)):
                    continue
                if self.store.push_claim(sub.endpoint, f"{kind}:{cat}:{at.isoformat()}", now):
                    self._submit(self._deliver, sub, message)

    def check_away(self, now: datetime | None = None) -> None:
        """Send "away for more than N hours" alerts for cats whose absence has just crossed N."""
        now = now or datetime.now(UTC)
        subs = [s for s in self.store.push_all() if s.prefs.get("away_hours")]
        if not subs:
            return
        for p in self._presence(now):
            if p.state is not State.AWAY or p.since is None:
                continue
            for sub in subs:
                hours = sub.prefs["away_hours"]
                crossed = p.since + timedelta(hours=hours)
                if not crossed <= now < crossed + AWAY_WINDOW or not self._wants_cat(sub, p.cat):
                    continue
                key = f"away:{p.cat}:{p.since.isoformat()}:{hours}"
                if self.store.push_claim(sub.endpoint, key, now):
                    self._submit(self._deliver, sub, away_message(p.cat, hours))
        self.store.push_prune_log(now - timedelta(days=30))
