from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class Where(StrEnum):
    """Which side of the cat house a camera watches."""

    INSIDE = "inside"
    OUTSIDE = "outside"


class State(StrEnum):
    HERE = "here"  # in view right now
    OUT_OF_VIEW = "out_of_view"  # not in view, but within the gap: still counts as here
    AWAY = "away"
    UNKNOWN = "unknown"  # never seen


@dataclass(frozen=True)
class Sighting:
    """A cat seen by a camera, normalized from a Frigate event.

    `cat` is the identified cat's name, or None when Frigate saw a cat but could
    not say which one. `active` is True while Frigate still tracks the object
    (a cat sleeping in view stays active).
    """

    cat: str | None
    where: Where
    at: datetime
    active: bool = False
    event_id: str | None = None
    # When Frigate first saw it (`at` is the last time). Arrivals are timed by this.
    started: datetime | None = None


@dataclass(frozen=True)
class Presence:
    cat: str
    state: State
    since: datetime | None  # when this home stay began, or when the cat left
    last_seen: datetime | None
    last_seen_where: Where | None

    @property
    def is_home(self) -> bool:
        return self.state in (State.HERE, State.OUT_OF_VIEW)


@dataclass(frozen=True)
class JournalEntry:
    id: int
    at: datetime
    kind: str  # "arrived" / "left" (auto) or a manual kind like "fed"
    cat: str | None  # None means "the cats" / unspecified
    source: str  # "auto" or "manual"


@dataclass(frozen=True)
class PushSubscription:
    """One phone or browser that asked for notifications, and what it wants to hear about."""

    endpoint: str
    p256dh: str
    auth: str
    prefs: dict
    created: datetime


@dataclass(frozen=True)
class Session:
    """One signed-in device (or a guest). `id_hash` is a hash of the cookie, never the cookie."""

    id_hash: str
    kind: str  # "device" or "guest"
    readonly: bool
    label: str
    created: datetime
    last_used: datetime
    idle_expires: datetime  # slides forward each time it is used, for devices
    hard_expires: datetime  # never extended
    ip: str


@dataclass(frozen=True)
class Invite:
    """A one-time link or QR code that signs a device in."""

    id_hash: str
    kind: str  # "device" or "guest"
    readonly: bool
    label: str
    session_seconds: float  # how long the session it creates lasts (guests); unused for devices
    created: datetime
    expires: datetime  # until when the link itself can still be opened
