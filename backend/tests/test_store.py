from datetime import UTC, datetime, timedelta

from app.models import Sighting, Where
from app.store import Store

NOW = datetime(2026, 12, 20, 15, 0, tzinfo=UTC)


def test_upsert_updates_the_same_event_instead_of_duplicating():
    store = Store(":memory:")
    store.upsert(Sighting(None, Where.INSIDE, NOW, active=True, event_id="e1"))
    # Frigate later identifies the cat and ends the event.
    store.upsert(Sighting("Pete", Where.INSIDE, NOW + timedelta(minutes=5), False, "e1"))
    rows = store.since(NOW - timedelta(hours=1))
    assert store.count() == 1
    assert rows[0].cat == "Pete" and not rows[0].active


def test_since_filters_and_orders_by_time():
    store = Store(":memory:")
    store.upsert(Sighting("Pete", Where.INSIDE, NOW - timedelta(hours=5), False, "old"))
    store.upsert(Sighting("Pete", Where.OUTSIDE, NOW - timedelta(minutes=2), False, "b"))
    store.upsert(Sighting("Pete", Where.INSIDE, NOW - timedelta(minutes=9), False, "a"))
    ids = [s.event_id for s in store.since(NOW - timedelta(hours=1))]
    assert ids == ["a", "b"]


def test_roundtrip_preserves_fields_and_timezone():
    store = Store(":memory:")
    original = Sighting("Pedro", Where.OUTSIDE, NOW, True, "e9")
    store.upsert(original)
    assert store.since(NOW - timedelta(minutes=1)) == [original]
