"""A photo of each cat, taken from Frigate's saved snapshots of events it named."""

import asyncio
import time
from collections.abc import Callable
from dataclasses import dataclass

from .frigate import FrigateClient

RECENT = 8  # how many of the newest named events to choose from
TTL_SECONDS = 120  # how long a chosen photo is reused before asking Frigate again


@dataclass(frozen=True)
class Photo:
    event_id: str
    jpeg: bytes


def best_event(events: list[dict]) -> dict | None:
    """The best of the recent events: highest detection score, newest on a tie.

    A clean copy of the snapshot is preferred, since only those can be drawn without
    Frigate's bounding box and label.
    """
    usable = [e for e in events if e.get("has_snapshot")]
    clean = [e for e in usable if e.get("data", {}).get("snapshot_clean")]
    pool = clean or usable
    if not pool:
        return None
    return max(
        pool, key=lambda e: (e.get("data", {}).get("top_score") or 0, e.get("start_time") or 0)
    )


class PhotoService:
    """Finds and caches each cat's photo, so screens can ask often without bothering Frigate."""

    def __init__(self, frigate: FrigateClient, clock: Callable[[], float] = time.monotonic):
        self._frigate = frigate
        self._clock = clock
        self._cache: dict[str, tuple[float, Photo | None]] = {}
        self._locks: dict[str, asyncio.Lock] = {}

    async def photo(self, cat: str) -> Photo | None:
        lock = self._locks.setdefault(cat, asyncio.Lock())
        async with lock:  # several screens asking at once cause one trip to Frigate
            cached = self._cache.get(cat)
            if cached and self._clock() < cached[0]:
                return cached[1]
            event = best_event(await self._frigate.events_for(cat, RECENT))
            photo = None
            if event:
                # Reuse the bytes if the best event hasn't changed.
                if cached and cached[1] and cached[1].event_id == event["id"]:
                    photo = cached[1]
                else:
                    photo = Photo(event["id"], await self._frigate.event_snapshot(event["id"]))
            self._cache[cat] = (self._clock() + TTL_SECONDS, photo)
            return photo
