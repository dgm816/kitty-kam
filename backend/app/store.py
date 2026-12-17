import json
import sqlite3
import threading
from datetime import UTC, datetime, timedelta

from .models import Invite, JournalEntry, PushSubscription, Session, Sighting, Where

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

CREATE TABLE IF NOT EXISTS push_subscriptions (
    endpoint TEXT PRIMARY KEY,
    p256dh   TEXT NOT NULL,
    auth     TEXT NOT NULL,
    prefs    TEXT NOT NULL,
    created  REAL NOT NULL
);

-- Who is signed in. Only a hash of each cookie is kept, so a copy of the database
-- can't be used to sign in.
CREATE TABLE IF NOT EXISTS sessions (
    id_hash      TEXT PRIMARY KEY,
    kind         TEXT NOT NULL,
    readonly     INTEGER NOT NULL,
    label        TEXT NOT NULL,
    created      REAL NOT NULL,
    last_used    REAL NOT NULL,
    idle_expires REAL NOT NULL,
    hard_expires REAL NOT NULL,
    ip           TEXT NOT NULL
);

-- One-time sign-in links and QR codes, also stored only as hashes.
CREATE TABLE IF NOT EXISTS invites (
    id_hash         TEXT PRIMARY KEY,
    kind            TEXT NOT NULL,
    readonly        INTEGER NOT NULL,
    label           TEXT NOT NULL,
    session_seconds REAL NOT NULL,
    created         REAL NOT NULL,
    expires         REAL NOT NULL,
    used            INTEGER NOT NULL DEFAULT 0
);

-- A log of sign-ins and failures, for the admin page and for monitoring.
CREATE TABLE IF NOT EXISTS auth_events (
    id    INTEGER PRIMARY KEY AUTOINCREMENT,
    at    REAL NOT NULL,
    kind  TEXT NOT NULL,
    ip    TEXT NOT NULL,
    label TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS auth_events_at ON auth_events (at);

CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

-- What each subscription has already been told, so nothing is sent twice.
CREATE TABLE IF NOT EXISTS push_log (
    endpoint TEXT NOT NULL,
    key      TEXT NOT NULL,
    at       REAL NOT NULL,
    PRIMARY KEY (endpoint, key)
);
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

    def journal_last_left_before(self, cat: str, before: datetime) -> datetime | None:
        """When a cat last wandered off before a moment, so a return can say how long."""
        with self._lock:
            row = self._db.execute(
                "SELECT at FROM journal WHERE source='auto' AND kind='left' AND cat=? AND at < ? "
                "ORDER BY at DESC LIMIT 1",
                (cat, before.timestamp()),
            ).fetchone()
        return _dt(row[0]) if row else None

    def journal_delete_manual(self, entry_id: int) -> bool:
        """Remove a tapped entry (undo). Automatic entries can't be deleted by hand."""
        with self._lock, self._db:
            cursor = self._db.execute(
                "DELETE FROM journal WHERE id=? AND source='manual'", (entry_id,)
            )
        return cursor.rowcount > 0

    def journal_sync_auto(
        self, since: datetime, wanted: list[tuple[datetime, str, str]]
    ) -> list[tuple[datetime, str, str]]:
        """Make the automatic entries from `since` on match `wanted` exactly.

        Only the differences are written, so frequent calls are cheap and entries
        that haven't changed keep their ids. Returns the entries that were newly created,
        which is how the rest of the app learns that something just happened.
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
            created = []
            for k, (at, kind, cat) in wanted_keys.items():
                if k not in existing:
                    self._db.execute(
                        "INSERT INTO journal (at, kind, cat, source) VALUES (?,?,?, 'auto')",
                        (at.timestamp(), kind, cat),
                    )
                    created.append((at, kind, cat))
        return sorted(created)

    # --- push subscriptions --------------------------------------------

    @staticmethod
    def _subscription(row) -> PushSubscription:
        endpoint, p256dh, auth, prefs, created = row
        return PushSubscription(endpoint, p256dh, auth, json.loads(prefs), _dt(created))

    def push_save(self, endpoint: str, p256dh: str, auth: str, prefs: dict, now: datetime) -> None:
        """Add a subscription, or update the keys and preferences of one we already have."""
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO push_subscriptions (endpoint, p256dh, auth, prefs, created) "
                "VALUES (?,?,?,?,?) ON CONFLICT(endpoint) DO UPDATE SET "
                "p256dh=excluded.p256dh, auth=excluded.auth, prefs=excluded.prefs",
                (endpoint, p256dh, auth, json.dumps(prefs), now.timestamp()),
            )

    def push_get(self, endpoint: str) -> PushSubscription | None:
        with self._lock:
            row = self._db.execute(
                "SELECT endpoint, p256dh, auth, prefs, created "
                "FROM push_subscriptions WHERE endpoint=?",
                (endpoint,),
            ).fetchone()
        return self._subscription(row) if row else None

    def push_all(self) -> list[PushSubscription]:
        with self._lock:
            rows = self._db.execute(
                "SELECT endpoint, p256dh, auth, prefs, created "
                "FROM push_subscriptions ORDER BY created"
            ).fetchall()
        return [self._subscription(r) for r in rows]

    def push_set_prefs(self, endpoint: str, prefs: dict) -> bool:
        with self._lock, self._db:
            cursor = self._db.execute(
                "UPDATE push_subscriptions SET prefs=? WHERE endpoint=?",
                (json.dumps(prefs), endpoint),
            )
        return cursor.rowcount > 0

    def push_delete(self, endpoint: str) -> bool:
        with self._lock, self._db:
            cursor = self._db.execute(
                "DELETE FROM push_subscriptions WHERE endpoint=?", (endpoint,)
            )
            self._db.execute("DELETE FROM push_log WHERE endpoint=?", (endpoint,))
        return cursor.rowcount > 0

    def push_claim(self, endpoint: str, key: str, at: datetime) -> bool:
        """Record that `endpoint` is being told `key`. False if it already was: do not resend."""
        with self._lock, self._db:
            cursor = self._db.execute(
                "INSERT OR IGNORE INTO push_log (endpoint, key, at) VALUES (?,?,?)",
                (endpoint, key, at.timestamp()),
            )
        return cursor.rowcount > 0

    def push_prune_log(self, before: datetime) -> None:
        with self._lock, self._db:
            self._db.execute("DELETE FROM push_log WHERE at < ?", (before.timestamp(),))

    # --- sessions, invites and the sign-in log -------------------------

    _SESSION_COLUMNS = (
        "id_hash, kind, readonly, label, created, last_used, idle_expires, hard_expires, ip"
    )

    @staticmethod
    def _session(row) -> Session:
        id_hash, kind, readonly, label, created, last_used, idle, hard, ip = row
        return Session(
            id_hash,
            kind,
            bool(readonly),
            label,
            _dt(created),
            _dt(last_used),
            _dt(idle),
            _dt(hard),
            ip,
        )

    def session_create(self, s: Session) -> None:
        with self._lock, self._db:
            self._db.execute(
                f"INSERT INTO sessions ({self._SESSION_COLUMNS}) VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    s.id_hash,
                    s.kind,
                    int(s.readonly),
                    s.label,
                    s.created.timestamp(),
                    s.last_used.timestamp(),
                    s.idle_expires.timestamp(),
                    s.hard_expires.timestamp(),
                    s.ip,
                ),
            )

    def session_get(self, id_hash: str) -> Session | None:
        with self._lock:
            row = self._db.execute(
                f"SELECT {self._SESSION_COLUMNS} FROM sessions WHERE id_hash=?", (id_hash,)
            ).fetchone()
        return self._session(row) if row else None

    def session_touch(self, id_hash: str, now: datetime, idle_expires: datetime) -> None:
        with self._lock, self._db:
            self._db.execute(
                "UPDATE sessions SET last_used=?, idle_expires=? WHERE id_hash=?",
                (now.timestamp(), idle_expires.timestamp(), id_hash),
            )

    def session_list(self, now: datetime) -> list[Session]:
        """Sessions that can still be used, most recently used first."""
        with self._lock:
            rows = self._db.execute(
                f"SELECT {self._SESSION_COLUMNS} FROM sessions "
                "WHERE idle_expires > ? AND hard_expires > ? ORDER BY last_used DESC",
                (now.timestamp(), now.timestamp()),
            ).fetchall()
        return [self._session(r) for r in rows]

    def session_delete(self, id_hash: str) -> bool:
        with self._lock, self._db:
            return self._db.execute("DELETE FROM sessions WHERE id_hash=?", (id_hash,)).rowcount > 0

    def session_delete_all(self) -> int:
        with self._lock, self._db:
            return self._db.execute("DELETE FROM sessions").rowcount

    def session_prune(self, now: datetime) -> None:
        with self._lock, self._db:
            self._db.execute(
                "DELETE FROM sessions WHERE idle_expires <= ? OR hard_expires <= ?",
                (now.timestamp(), now.timestamp()),
            )

    def invite_create(self, i: Invite) -> None:
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO invites "
                "(id_hash, kind, readonly, label, session_seconds, created, expires) "
                "VALUES (?,?,?,?,?,?,?)",
                (
                    i.id_hash,
                    i.kind,
                    int(i.readonly),
                    i.label,
                    i.session_seconds,
                    i.created.timestamp(),
                    i.expires.timestamp(),
                ),
            )

    def invite_consume(self, id_hash: str, now: datetime) -> Invite | None:
        """Use an invite exactly once. None if it is unknown, already used, or has expired."""
        with self._lock, self._db:
            row = self._db.execute(
                "SELECT id_hash, kind, readonly, label, session_seconds, created, expires "
                "FROM invites WHERE id_hash=? AND used=0 AND expires > ?",
                (id_hash, now.timestamp()),
            ).fetchone()
            if not row:
                return None
            self._db.execute("UPDATE invites SET used=1 WHERE id_hash=?", (id_hash,))
        h, kind, readonly, label, seconds, created, expires = row
        return Invite(h, kind, bool(readonly), label, seconds, _dt(created), _dt(expires))

    def invite_delete_all(self) -> int:
        with self._lock, self._db:
            return self._db.execute("DELETE FROM invites").rowcount

    def event_add(self, at: datetime, kind: str, ip: str, label: str) -> None:
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO auth_events (at, kind, ip, label) VALUES (?,?,?,?)",
                (at.timestamp(), kind, ip, label),
            )

    def event_count(self, kinds: tuple[str, ...], since: datetime) -> int:
        marks = ",".join("?" * len(kinds))
        with self._lock:
            return self._db.execute(
                f"SELECT COUNT(*) FROM auth_events WHERE kind IN ({marks}) AND at >= ?",
                (*kinds, since.timestamp()),
            ).fetchone()[0]

    def event_recent(self, limit: int = 20) -> list[tuple[datetime, str, str, str]]:
        with self._lock:
            rows = self._db.execute(
                "SELECT at, kind, ip, label FROM auth_events ORDER BY at DESC, id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [(_dt(at), kind, ip, label) for at, kind, ip, label in rows]

    def event_prune(self, before: datetime) -> None:
        with self._lock, self._db:
            self._db.execute("DELETE FROM auth_events WHERE at < ?", (before.timestamp(),))

    # --- starting the history over ----------------------------------------

    def reset_history(self, at: datetime) -> dict[str, int]:
        """Forget every sighting, journal entry and sent notification, and start at `at`.

        Sign-ins, push subscriptions and settings are kept. The start is remembered, so
        events from before it (Frigate's backfill after a restart) are never taken in again.
        """
        with self._lock, self._db:
            counts = {
                table: self._db.execute(f"DELETE FROM {table}").rowcount
                for table in ("sightings", "journal", "push_log")
            }
            self._db.execute(
                "INSERT INTO meta (key, value) VALUES ('history_start', ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (str(at.timestamp()),),
            )
        return counts

    def history_start(self) -> datetime | None:
        """When the history was last started over, if ever."""
        value = self.meta_get("history_start")
        return _dt(float(value)) if value else None

    def meta_get(self, key: str) -> str | None:
        with self._lock:
            row = self._db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row[0] if row else None

    def meta_set(self, key: str, value: str) -> None:
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO meta (key, value) VALUES (?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, value),
            )

    def close(self) -> None:
        with self._lock:
            self._db.close()
