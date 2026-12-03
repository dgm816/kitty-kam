import logging
from dataclasses import replace
from datetime import UTC, datetime, timedelta

from .config import Settings
from .frigate import FrigateClient
from .models import Presence, Sighting
from .presence import presence_all
from .sightings import normalize_event
from .store import Store

log = logging.getLogger(__name__)

# Frigate keeps sending updates while it tracks an object. If an "active"
# sighting goes quiet this long (e.g. we missed the end message), stop trusting it.
ACTIVE_STALE = timedelta(minutes=15)

# How far back presence looks. Beyond this, "unknown" is the honest answer.
LOOKBACK = timedelta(hours=24)


class Tracker:
    """Ties Frigate events, storage and presence together."""

    def __init__(self, settings: Settings, store: Store):
        self.settings = settings
        self.store = store
        self.last_event_at: datetime | None = None

    def ingest(self, event: dict) -> Sighting | None:
        """Record one Frigate event (REST or MQTT shape). Returns the sighting if it matters."""
        s = normalize_event(event, self.settings)
        if s is None or not s.event_id:
            return None
        self.store.upsert(s)
        self.last_event_at = datetime.now(UTC)
        return s

    async def backfill(self, frigate: FrigateClient, hours: int = 24) -> int:
        """Load recent history from Frigate's API so a restart doesn't forget the day."""
        after = (datetime.now(UTC) - timedelta(hours=hours)).timestamp()
        events = await frigate.events(after=after, limit=500)
        return sum(1 for e in events if self.ingest(e))

    def recent(self, now: datetime, lookback: timedelta = LOOKBACK) -> list[Sighting]:
        sightings = self.store.since(now - lookback)
        return [
            replace(s, active=False) if s.active and now - s.at > ACTIVE_STALE else s
            for s in sightings
        ]

    def presence(self, now: datetime | None = None) -> list[Presence]:
        now = now or datetime.now(UTC)
        return presence_all(self.settings.cats, self.recent(now), now)
