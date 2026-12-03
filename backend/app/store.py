import sqlite3
import threading
from datetime import UTC, datetime

from .models import Sighting, Where

_SCHEMA = """
CREATE TABLE IF NOT EXISTS sightings (
    event_id TEXT PRIMARY KEY,
    cat      TEXT,
    side     TEXT NOT NULL,
    at       REAL NOT NULL,
    active   INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS sightings_at ON sightings (at);
"""


class Store:
    """SQLite storage. One row per Frigate event, updated as the event progresses."""

    def __init__(self, path: str):
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._lock = threading.Lock()  # MQTT runs on its own thread
        with self._lock:
            self._db.executescript(_SCHEMA)

    def upsert(self, s: Sighting) -> None:
        if not s.event_id:
            raise ValueError("sighting needs an event_id")
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO sightings (event_id, cat, side, at, active) VALUES (?,?,?,?,?) "
                "ON CONFLICT(event_id) DO UPDATE SET "
                "cat=excluded.cat, side=excluded.side, at=excluded.at, active=excluded.active",
                (s.event_id, s.cat, s.where.value, s.at.timestamp(), int(s.active)),
            )

    def since(self, start: datetime) -> list[Sighting]:
        with self._lock:
            rows = self._db.execute(
                "SELECT event_id, cat, side, at, active FROM sightings WHERE at >= ? ORDER BY at",
                (start.timestamp(),),
            ).fetchall()
        return [
            Sighting(cat, Where(side), datetime.fromtimestamp(at, tz=UTC), bool(active), event_id)
            for event_id, cat, side, at, active in rows
        ]

    def count(self) -> int:
        with self._lock:
            return self._db.execute("SELECT COUNT(*) FROM sightings").fetchone()[0]

    def close(self) -> None:
        with self._lock:
            self._db.close()
