import sqlite3
from datetime import UTC, datetime, timedelta

from app.models import Sighting, Where
from app.store import Store

NOW = datetime(2026, 12, 20, 15, 0, tzinfo=UTC)


def test_taps_are_stored_and_listed_in_time_order():
    store = Store(":memory:")
    store.journal_add_manual(NOW, "treats", None)
    store.journal_add_manual(NOW - timedelta(hours=1), "fed", None)
    entries = store.journal_between(NOW - timedelta(days=1), NOW + timedelta(days=1))
    assert [(e.kind, e.source) for e in entries] == [("fed", "manual"), ("treats", "manual")]


def test_a_double_tap_is_one_entry_but_a_later_tap_is_another():
    store = Store(":memory:")
    first = store.journal_add_manual(NOW, "fed", None)
    again = store.journal_add_manual(NOW + timedelta(seconds=1), "fed", None)
    assert again.id == first.id
    store.journal_add_manual(NOW + timedelta(seconds=10), "fed", None)
    store.journal_add_manual(
        NOW + timedelta(seconds=11), "treats", None
    )  # different kind: separate
    assert len(store.journal_between(NOW - timedelta(hours=1), NOW + timedelta(hours=1))) == 3


def test_undo_removes_a_tapped_entry_but_never_an_automatic_one():
    store = Store(":memory:")
    tapped = store.journal_add_manual(NOW, "fed", None)
    auto = store.journal_add(NOW, "left", "Pete", "auto")
    assert store.journal_delete_manual(tapped.id) is True
    assert store.journal_delete_manual(auto.id) is False
    assert [
        e.id for e in store.journal_between(NOW - timedelta(hours=1), NOW + timedelta(hours=1))
    ] == [auto.id]


def test_range_is_start_inclusive_and_end_exclusive():
    store = Store(":memory:")
    store.journal_add(NOW, "left", "Pete", "auto")
    assert len(store.journal_between(NOW, NOW + timedelta(hours=1))) == 1
    assert len(store.journal_between(NOW - timedelta(hours=1), NOW)) == 0


def test_sync_adds_missing_removes_stale_and_leaves_matching_entries_alone():
    store = Store(":memory:")
    since = NOW - timedelta(hours=48)
    keep = (NOW - timedelta(hours=2), "left", "Pete")
    stale = (NOW - timedelta(hours=1), "arrived", "Pete")
    store.journal_sync_auto(since, [keep, stale])
    keep_id = next(e.id for e in store.journal_between(since, NOW) if e.kind == "left")

    new = (NOW - timedelta(minutes=30), "arrived", "Pete")
    store.journal_sync_auto(since, [keep, new])  # `stale` no longer implied; `new` is
    entries = store.journal_between(since, NOW)
    assert [(e.kind, e.at) for e in entries] == [("left", keep[0]), ("arrived", new[0])]
    assert entries[0].id == keep_id  # untouched entries keep their ids


def test_sync_never_touches_tapped_entries_or_entries_before_the_window():
    store = Store(":memory:")
    since = NOW - timedelta(hours=48)
    store.journal_add_manual(NOW, "fed", None)
    store.journal_add(since - timedelta(hours=5), "left", "Pete", "auto")  # older than the window
    store.journal_sync_auto(since, [])
    kinds = [
        e.kind for e in store.journal_between(since - timedelta(days=1), NOW + timedelta(hours=1))
    ]
    assert sorted(kinds) == ["fed", "left"]


def test_latest_sighting_and_first_seen_for_a_cat_ignore_case_and_other_cats():
    store = Store(":memory:")
    old = NOW - timedelta(days=3)
    store.upsert(Sighting("Pete", Where.INSIDE, old, False, "a", old - timedelta(minutes=5)))
    store.upsert(Sighting("pete", Where.OUTSIDE, NOW, False, "b", NOW - timedelta(minutes=1)))
    store.upsert(Sighting("Pedro", Where.INSIDE, NOW, False, "c", NOW))
    assert store.latest_for("PETE").event_id == "b"
    assert store.first_seen("Pete") == old - timedelta(minutes=5)
    assert store.latest_for("Nobody") is None and store.first_seen("Nobody") is None


def test_first_seen_falls_back_to_last_seen_when_there_is_no_start_time():
    store = Store(":memory:")
    store.upsert(Sighting("Pete", Where.INSIDE, NOW, False, "a", None))
    assert store.first_seen("Pete") == NOW


def test_started_time_is_kept_from_the_first_sighting_of_an_event(tmp_path):
    store = Store(":memory:")
    began = NOW - timedelta(hours=3)
    store.upsert(Sighting("Pete", Where.INSIDE, NOW - timedelta(hours=3), True, "e1", began))
    store.upsert(Sighting("Pete", Where.INSIDE, NOW, True, "e1", None))  # a later update without it
    [row] = store.since(NOW - timedelta(days=1))
    assert row.at == NOW and row.started == began


def test_an_existing_database_without_the_started_column_is_upgraded_in_place(tmp_path):
    path = str(tmp_path / "old.db")
    old = sqlite3.connect(path)  # the schema the live container created before journals existed
    old.executescript(
        "CREATE TABLE sightings (event_id TEXT PRIMARY KEY, cat TEXT, side TEXT NOT NULL, "
        "at REAL NOT NULL, active INTEGER NOT NULL);"
        f"INSERT INTO sightings VALUES ('old1', 'Pete', 'inside', {NOW.timestamp()}, 0);"
    )
    old.commit()
    old.close()

    store = Store(path)  # must not crash, must keep the data
    [row] = store.since(NOW - timedelta(days=1))
    assert (row.event_id, row.cat, row.started) == ("old1", "Pete", None)
    store.upsert(Sighting("Pete", Where.OUTSIDE, NOW, False, "new1", NOW))  # and be writable
    assert store.count() == 2
    Store(path)  # opening again is fine too
