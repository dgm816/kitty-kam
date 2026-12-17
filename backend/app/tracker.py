import logging
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime, timedelta

from .config import Settings
from .frigate import FrigateClient
from .journal import derive, summarize
from .models import Presence, Sighting, Where
from .presence import presence_all
from .sightings import normalize_event
from .store import Store
from .timeline import Stay, stays

log = logging.getLogger(__name__)

# Frigate keeps sending updates while it tracks an object. If an "active" sighting goes
# quiet this long (e.g. we missed the end message), stop trusting that it is still in view.
ACTIVE_STALE = timedelta(minutes=15)

# Automatic journal entries are recomputed over this window.
JOURNAL_WINDOW = timedelta(hours=48)


def _stay_json(stay: Stay) -> dict:
    return {
        "cat": stay.cat,
        "start": stay.start.isoformat(),
        "end": stay.end.isoformat(),
        "seen_seconds": round(stay.seen_seconds),
        "ongoing": stay.ongoing,
    }


class Tracker:
    """Ties Frigate events, storage, presence and the journal together."""

    def __init__(self, settings: Settings, store: Store):
        self.settings = settings
        self.store = store
        self.rules = settings.rules()
        self.last_event_at: datetime | None = None
        # Called with the journal entries a sync has just created, e.g. to send push notifications.
        self.on_new_entries: Callable[[list[tuple[datetime, str, str]]], None] | None = None

    # --- taking events in ----------------------------------------------

    def ingest(self, event: dict, sync: bool = True) -> Sighting | None:
        """Record one Frigate event (REST or MQTT shape). Returns the sighting if it matters."""
        s = normalize_event(event, self.settings)
        if s is None or not s.event_id:
            return None
        # Events that began before the history was started over stay forgotten.
        start = self.store.history_start()
        if start and (s.started or s.at) < start:
            return None
        was_cat = self.store.upsert(s)
        self.last_event_at = datetime.now(UTC)
        # Only identified cats make journal entries, so only a change involving one matters:
        # an event that is named now, or was named before and just lost its name.
        if sync and (s.cat or was_cat):
            self.sync_journal()
        return s

    async def backfill(self, frigate: FrigateClient, hours: int = 24) -> int:
        """Load recent history from Frigate's API so a restart doesn't forget the day."""
        after = datetime.now(UTC) - timedelta(hours=hours)
        if (start := self.store.history_start()) and start > after:
            after = start  # nothing from before a reset
        after = after.timestamp()
        events = await frigate.events(after=after, limit=500)
        count = sum(1 for e in events if self.ingest(e, sync=False))
        self.sync_journal()  # once, after the whole backlog is in
        return count

    # --- reading sightings ---------------------------------------------

    def _lookback(self) -> timedelta:
        """How far back a stay at home can still be reaching into the present."""
        return self.rules.gap + timedelta(hours=1)

    @staticmethod
    def _adjust(s: Sighting, now: datetime) -> Sighting:
        return replace(s, active=False) if s.active and now - s.at > ACTIVE_STALE else s

    def recent(self, now: datetime, lookback: timedelta) -> list[Sighting]:
        return [self._adjust(s, now) for s in self.store.since(now - lookback)]

    # --- what the screens ask for --------------------------------------

    def presence(self, now: datetime | None = None) -> list[Presence]:
        now = now or datetime.now(UTC)
        sightings = self.recent(now, self._lookback())
        seen = {s.cat.lower() for s in sightings if s.cat}
        for cat in self.settings.cats:
            # A cat away for days has nothing recent; its last sighting says when it left.
            if cat.lower() not in seen and (latest := self.store.latest_for(cat)):
                sightings.append(self._adjust(latest, now))
        return presence_all(self.settings.cats, sightings, now, self.rules)

    def sync_journal(
        self, now: datetime | None = None, window: timedelta = JOURNAL_WINDOW
    ) -> list[tuple[datetime, str, str]]:
        """Bring the automatic journal entries in line with the stored sightings.

        Returns the entries this created, and passes them to `on_new_entries`.
        """
        now = now or datetime.now(UTC)
        since = now - window
        sightings = self.recent(now, window + self._lookback())
        wanted = [
            w for w in derive(sightings, self.settings.cats, now, self.rules) if w[0] >= since
        ]
        created = self.store.journal_sync_auto(since, wanted)
        if created and self.on_new_entries:
            try:
                self.on_new_entries(created)
            except Exception:
                log.exception("handling new journal entries failed")
        return created

    def _stays(self, start: datetime, now: datetime) -> dict[str, list[Stay]]:
        sightings = self.recent(now, now - start + self._lookback())
        return {c: stays(sightings, c, now, self.rules) for c in self.settings.cats}

    def day_summary(self, start: datetime, end: datetime, now: datetime) -> tuple[list, dict]:
        """Journal entries for [start, end) and the time-with-us summary."""
        entries = self.store.journal_between(start, end)
        known = {c: self.store.first_seen(c) for c in self.settings.cats}
        summary = summarize(
            entries, self._stays(start, now), known, self.settings.cats, start, end, now
        )
        return entries, summary

    def lost_while_inside(self, now: datetime, days: int = 7, limit: int = 5) -> dict:
        """Departures whose last sighting was on the INSIDE camera: the simple rule's weak spot.

        A cat can't leave through the inside camera, so each of these is probably a cat that
        curled up out of view, or pressed against the lens, rather than one that went away.
        Frequent ones mean the gap should grow, or the rule needs to learn about naps.
        """
        since = now - timedelta(days=days)
        found = sorted(
            (s.left_at, s.cat)
            for cat_stays in self._stays(since, now).values()
            for s in cat_stays
            if s.left_at is not None and s.left_at >= since and s.last_side is Where.INSIDE
        )
        return {
            "days": days,
            "count": len(found),
            "recent": [{"cat": cat, "at": at.isoformat()} for at, cat in found[-limit:]],
        }

    def stats(self, start: datetime, end: datetime, now: datetime) -> dict:
        """Departures, returns and home stays for [start, end), for the stats screen.

        The browser buckets these by its own local hour, weekday and day, which keeps
        daylight-saving changes right without the server needing a timezone database.
        """
        by_cat = self._stays(start, now)
        return {
            "trips": [
                {"at": e.at.isoformat(), "kind": e.kind, "cat": e.cat}
                for e in self.store.journal_trips_between(start, end)
            ],
            "stays": [
                _stay_json(s)
                for cat_stays in by_cat.values()
                for s in cat_stays
                if s.end > start and s.start < end
            ],
            "known_from": {
                c: (t.isoformat() if (t := self.store.first_seen(c)) else None)
                for c in self.settings.cats
            },
        }
