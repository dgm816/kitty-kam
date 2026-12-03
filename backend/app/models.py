from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class Where(StrEnum):
    """Which side of the cat house a camera watches."""

    INSIDE = "inside"
    OUTSIDE = "outside"


class State(StrEnum):
    INSIDE = "inside"
    OUTSIDE = "outside"
    UNKNOWN = "unknown"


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
    confidence: float  # 0..1, best guess
    last_seen: datetime | None
    last_seen_where: Where | None


@dataclass(frozen=True)
class JournalEntry:
    id: int
    at: datetime
    kind: str  # "arrived" / "left" (auto) or a manual kind like "fed"
    cat: str | None  # None means "the cats" / unspecified
    source: str  # "auto" or "manual"
