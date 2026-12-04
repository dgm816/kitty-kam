import sqlite3
import threading
from datetime import UTC, datetime, timedelta

from .models import JournalEntry, Sighting, Where

_SCHEMA = """
CREATE TABLE IF NOT EXISTS sightings (
    event_id TEXT PRIMARY KEY,
    cat      TEXT,
    side     TEXT NOT NULL,
    at       REAL NOT NULL,
    active   INTEGER NOT NULL,
    started  REAL
);
CREATE INDEX IF NOT EXISTS sightings_at ON sightings (at);

CREATE TABLE IF NOT EXISTS journal (
    id     INTEGER PRIMARY KEY AUTOINCREMENT,
    at     REAL NOT NULL,
    kind   TEXT NOT NULL,
    cat    TEXT,
    source TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS journal_at ON journal (at);
"""


def _dt(ts: float) -> datetime:
    return datetime.fromtimestamp(ts, tz=UTC)


class Store:
    """SQLite storage: sightings (one row per Frigate event) and the journal."""

    def __init__(self, path: str):
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._lock = threading.Lock()  # MQTT runs on its own thread
        with self._lock:
            self._db.executescript(_SCHEMA)
            self._migrate()

    def _migrate(self) -> None:
        # Databases created before `started` existed (the live one on Unraid) get the column.
        columns = {row[1] for row in self._db.execute("PRAGMA table_info(sightings)")}
        if "started" not in columns:
            self._db.execute("ALTER TABLE sightings ADD COLUMN started REAL")
            self._db.commit()

    # --- sightings -----------------------------------------------------

    def upsert(self, s: Sighting) -> str | None:
        """Insert or update an event's sighting. Returns the cat it was identified as before."""
        if not s.event_id:
            raise ValueError("sighting needs an event_id")
        with self._lock, self._db:
            row = self._db.execute(
                "SELECT cat FROM sightings WHERE event_id=?", (s.event_id,)
            ).fetchone()
            self._db.execute(
                "INSERT INTO sightings (event_id, cat, side, at, active, started) "
                "VALUES (?,?,?,?,?,?) "
                "ON CONFLICT(event_id) DO UPDATE SET "
                "cat=excluded.cat, side=excluded.side, at=excluded.at, active=excluded.active, "
                "started=COALESCE(sightings.started, excluded.started)",
                (
                    s.event_id,
                    s.cat,
                    s.where.value,
                    s.at.timestamp(),
                    int(s.active),
                    s.started.timestamp() if s.started else None,
                ),
            )
        return row[0] if row else None

    def since(self, start: datetime) -> list[Sighting]:
        with self._lock:
            rows = self._db.execute(
                "SELECT event_id, cat, side, at, active, started FROM sightings "
                "WHERE at >= ? ORDER BY at",
                (start.timestamp(),),
            ).fetchall()
        return [
            Sighting(cat, Where(side), _dt(at), bool(active), event_id, _dt(st) if st else None)
            for event_id, cat, side, at, active, st in rows
        ]

    def latest_for(self, cat: str) -> Sighting | None:
        """The most recent sighting of a cat, however long ago."""
        with self._lock:
            row = self._db.execute(
                "SELECT event_id, cat, side, at, active, started FROM sightings "
                "WHERE lower(cat) = lower(?) ORDER BY at DESC LIMIT 1",
                (cat,),
            ).fetchone()
        if not row:
            return None
        event_id, name, side, at, active, started = row
        return Sighting(
            name, Where(side), _dt(at), bool(active), event_id, _dt(started) if started else None
        )

    def first_seen(self, cat: str) -> datetime | None:
        """When we first ever saw this cat. Time before that is unknown, not "away"."""
        with self._lock:
            row = self._db.execute(
                "SELECT MIN(COALESCE(started, at)) FROM sightings WHERE lower(cat) = lower(?)",
                (cat,),
            ).fetchone()
        return _dt(row[0]) if row and row[0] is not None else None

    def count(self) -> int:
        with self._lock:
            return self._db.execute("SELECT COUNT(*) FROM sightings").fetchone()[0]

    # --- journal -------------------------------------------------------

    def journal_add(self, at: datetime, kind: str, cat: str | None, source: str) -> JournalEntry:
        with self._lock, self._db:
            cursor = self._db.execute(
                "INSERT INTO journal (at, kind, cat, source) VALUES (?,?,?,?)",
                (at.timestamp(), kind, cat, source),
            )
        return JournalEntry(cursor.lastrowid, at, kind, cat, source)

    def journal_add_manual(
        self, at: datetime, kind: str, cat: str | None, dedupe: timedelta = timedelta(seconds=3)
    ) -> JournalEntry:
        """Add a tapped entry, unless the same tap just happened (a kid mashing the button)."""
        with self._lock:
            row = self._db.execute(
                "SELECT id, at FROM journal WHERE source='manual' AND kind=? AND cat IS ? "
                "AND at >= ? ORDER BY at DESC LIMIT 1",
                (kind, cat, (at - dedupe).timestamp()),
            ).fetchone()
        if row:
            return JournalEntry(row[0], _dt(row[1]), kind, cat, "manual")
        return self.journal_add(at, kind, cat, "manual")

    def journal_between(self, start: datetime, end: datetime) -> list[JournalEntry]:
        with self._lock:
            rows = self._db.execute(
                "SELECT id, at, kind, cat, source FROM journal "
                "WHERE at >= ? AND at < ? ORDER BY at, id",
                (start.timestamp(), end.timestamp()),
            ).fetchall()
        return [JournalEntry(i, _dt(at), kind, cat, source) for i, at, kind, cat, source in rows]

    def journal_trips_between(self, start: datetime, end: datetime) -> list[JournalEntry]:
        """Automatic arrivals and departures only (what the stats are built from)."""
        return [e for e in self.journal_between(start, end) if e.source == "auto"]

    def journal_delete_manual(self, entry_id: int) -> bool:
        """Remove a tapped entry (undo). Automatic entries can't be deleted by hand."""
        with self._lock, self._db:
            cursor = self._db.execute(
                "DELETE FROM journal WHERE id=? AND source='manual'", (entry_id,)
            )
        return cursor.rowcount > 0

    def journal_sync_auto(self, since: datetime, wanted: list[tuple[datetime, str, str]]) -> None:
        """Make the automatic entries from `since` on match `wanted` exactly.

        Only the differences are written, so frequent calls are cheap and entries
        that haven't changed keep their ids.
        """

        def key(at: float, kind: str, cat: str) -> tuple[int, str, str]:
            return (round(at * 1000), kind, cat)

        wanted_keys = {key(at.timestamp(), kind, cat): (at, kind, cat) for at, kind, cat in wanted}
        with self._lock, self._db:
            existing = {
                key(at, kind, cat): row_id
                for row_id, at, kind, cat in self._db.execute(
                    "SELECT id, at, kind, cat FROM journal WHERE source='auto' AND at >= ?",
                    (since.timestamp(),),
                )
            }
            for k, row_id in existing.items():
                if k not in wanted_keys:
                    self._db.execute("DELETE FROM journal WHERE id=?", (row_id,))
            for k, (at, kind, cat) in wanted_keys.items():
                if k not in existing:
                    self._db.execute(
                        "INSERT INTO journal (at, kind, cat, source) VALUES (?,?,?, 'auto')",
                        (at.timestamp(), kind, cat),
                    )

    def close(self) -> None:
        with self._lock:
            self._db.close()
