import json
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from app.main import create_app
from app.models import Sighting, Where
from app.mqtt import MqttListener
from app.store import Store
from app.tracker import Tracker
from tests.test_health import make_client


def iso(dt: datetime) -> str:
    return dt.isoformat().replace("+00:00", "Z")


def today_range():
    now = datetime.now(UTC)
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    return {"start": iso(start - timedelta(days=1)), "end": iso(now + timedelta(days=1))}


def test_tapping_adds_an_entry_that_shows_up_in_the_journal():
    client = make_client()
    res = client.post("/api/journal", json={"kind": "fed"})
    assert res.status_code == 201
    entry = res.json()
    assert entry["kind"] == "fed" and entry["source"] == "manual" and entry["cat"] is None

    body = client.get("/api/journal", params=today_range()).json()
    assert [e["id"] for e in body["entries"]] == [entry["id"]]
    assert body["summary"]["manual"] == {"fed": 1}


def test_a_tap_can_be_for_one_cat_and_names_are_normalised():
    client = make_client()
    assert (
        client.post("/api/journal", json={"kind": "treats", "cat": "pete"}).json()["cat"] == "Pete"
    )


def test_bad_taps_are_rejected():
    client = make_client()
    assert client.post("/api/journal", json={"kind": "dance"}).status_code == 422
    assert client.post("/api/journal", json={"kind": "fed", "cat": "Garfield"}).status_code == 422
    assert client.post("/api/journal", json={}).status_code == 422


def test_double_tapping_does_not_create_two_entries():
    client = make_client()
    a = client.post("/api/journal", json={"kind": "fed"}).json()
    b = client.post("/api/journal", json={"kind": "fed"}).json()
    assert a["id"] == b["id"]
    assert len(client.get("/api/journal", params=today_range()).json()["entries"]) == 1


def test_undo_deletes_a_tapped_entry_and_only_that():
    client = make_client()
    entry = client.post("/api/journal", json={"kind": "water"}).json()
    assert client.delete(f"/api/journal/{entry['id']}").status_code == 204
    assert client.get("/api/journal", params=today_range()).json()["entries"] == []
    assert client.delete(f"/api/journal/{entry['id']}").status_code == 404  # already gone
    assert client.delete("/api/journal/999999").status_code == 404


def test_automatic_entries_cannot_be_deleted_through_the_api():
    store = Store(":memory:")
    auto = store.journal_add(datetime.now(UTC), "left", "Pete", "auto")
    client = TestClient(create_app(make_client().app.state.settings, store=store))
    assert client.delete(f"/api/journal/{auto.id}").status_code == 404
    assert len(client.get("/api/journal", params=today_range()).json()["entries"]) == 1


def test_range_must_be_sane_and_have_a_timezone():
    client = make_client()
    now = datetime.now(UTC)
    ok = {"start": iso(now - timedelta(days=1)), "end": iso(now)}
    assert client.get("/api/journal", params=ok).status_code == 200
    reversed_ = {"start": ok["end"], "end": ok["start"]}
    assert client.get("/api/journal", params=reversed_).status_code == 422
    too_long = {"start": iso(now - timedelta(days=40)), "end": iso(now)}
    assert client.get("/api/journal", params=too_long).status_code == 422
    naive = {"start": "2026-12-20T00:00:00", "end": "2026-12-21T00:00:00"}
    assert client.get("/api/journal", params=naive).status_code == 422
    assert client.get("/api/journal").status_code == 422


def test_a_day_is_whatever_range_the_browser_asks_for():
    store = Store(":memory:")
    client = TestClient(create_app(make_client().app.state.settings, store=store))
    noon = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
    store.journal_add(noon, "left", "Pete", "auto")
    mine = {"start": iso(noon - timedelta(hours=1)), "end": iso(noon + timedelta(hours=1))}
    other = {"start": iso(noon + timedelta(hours=1)), "end": iso(noon + timedelta(hours=25))}
    assert len(client.get("/api/journal", params=mine).json()["entries"]) == 1
    assert client.get("/api/journal", params=other).json()["entries"] == []


def test_mock_mode_fills_a_month_of_journal_with_departures_returns_and_feedings():
    settings = make_client(mock=True).app.state.settings
    with TestClient(create_app(settings, store=Store(":memory:"))) as client:
        now = datetime.now(UTC)
        week = {"start": iso(now - timedelta(days=8)), "end": iso(now + timedelta(days=1))}
        body = client.get("/api/journal", params=week).json()
    kinds = {(e["source"], e["kind"]) for e in body["entries"]}
    assert {("auto", "left"), ("auto", "arrived"), ("manual", "fed"), ("manual", "treats")} <= kinds
    pete = body["summary"]["cats"]["Pete"]
    assert pete["left"] >= 8 and pete["home_seconds"] > 0 and pete["away_seconds"] > 0
    assert pete["home_seconds"] > pete["away_seconds"]  # cats spend most of their time with us


def mqtt(kind, **after):
    return json.dumps({"type": kind, "before": {}, "after": after}).encode()


def test_live_events_become_journal_entries_start_to_finish():
    client = make_client()
    tracker: Tracker = client.app.state.tracker
    listener = MqttListener(tracker.settings, tracker.ingest)
    now = datetime.now(UTC).timestamp()
    minute = 60

    def send(kind, event_id, camera, cat, ago, length=60, end=True):
        start = now - ago * minute
        listener.handle_message(
            "frigate/events",
            mqtt(
                kind,
                id=event_id,
                label="cat",
                camera=camera,
                start_time=start,
                sub_label=[cat, 0.9] if cat else None,
                frame_time=start + length,
                end_time=start + length if end else None,
            ),
        )

    def journal():
        return [
            (e["kind"], e["cat"])
            for e in client.get("/api/journal", params=today_range()).json()["entries"]
        ]

    send("end", "e1", "cam_in", "Pete", 180)  # seen in the cat house, then not for a long while
    assert journal() == [("left", "Pete")]  # the gap ran out: the stay is over
    send("new", "e2", "cam_out", None, 120)  # something outside, not yet identified
    assert journal() == [("left", "Pete")]
    send("update", "e2", "cam_out", "Pete", 120)  # ...now Frigate says it's Pete
    assert journal() == [("left", "Pete"), ("arrived", "Pete"), ("left", "Pete")]
    send("new", "e3", "cam_in", "Pete", 5, end=False)  # and he is back, in view right now
    assert journal() == [
        ("left", "Pete"),
        ("arrived", "Pete"),
        ("left", "Pete"),
        ("arrived", "Pete"),
    ]

    send("update", "e2", "cam_out", None, 120)  # Frigate un-names the outside event
    assert journal() == [("left", "Pete"), ("arrived", "Pete")]  # its trip out and back goes away


def test_ingesting_in_any_order_gives_the_same_journal():
    base = make_client().app.state.settings
    now = datetime.now(UTC).timestamp()
    events = [
        {
            "id": "a",
            "label": "cat",
            "camera": "cam_in",
            "sub_label": "Pete",
            "start_time": now - 3600,
            "end_time": now - 3580,
        },
        {
            "id": "b",
            "label": "cat",
            "camera": "cam_out",
            "sub_label": "Pete",
            "start_time": now - 3000,
            "end_time": now - 2990,
        },
        {
            "id": "c",
            "label": "cat",
            "camera": "cam_in",
            "sub_label": "Pete",
            "start_time": now - 300,
            "end_time": now - 290,
        },
    ]
    results = []
    for order in (events, list(reversed(events))):  # Frigate's API returns newest first
        tracker = Tracker(base, Store(":memory:"))
        for e in order:
            tracker.ingest(e, sync=False)
        tracker.sync_journal()
        start = datetime.now(UTC) - timedelta(days=1)
        found = tracker.store.journal_between(start, start + timedelta(days=2))
        results.append([(e.kind, round(e.at.timestamp())) for e in found])
    assert results[0] == results[1]
    assert [k for k, _ in results[0]] == ["left", "arrived"]


def test_time_passing_alone_turns_a_cat_last_seen_outside_into_a_departure():
    tracker = Tracker(make_client().app.state.settings, Store(":memory:"))
    seen = datetime.now(UTC) - timedelta(minutes=30)
    tracker.ingest(
        {
            "id": "a",
            "label": "cat",
            "camera": "cam_out",
            "sub_label": "Pete",
            "start_time": seen.timestamp(),
            "end_time": seen.timestamp() + 5,
        },
        sync=False,
    )
    soon = seen + timedelta(minutes=8)  # inside the grace period: might still be there
    tracker.sync_journal(now=soon)
    assert tracker.store.journal_between(seen - timedelta(days=1), soon) == []
    tracker.sync_journal()  # no new event, just the clock moving on
    entries = tracker.store.journal_between(seen - timedelta(days=1), datetime.now(UTC))
    assert [(e.kind, e.cat) for e in entries] == [("left", "Pete")]


def test_the_stats_come_with_stays_and_when_each_cat_was_first_seen():
    store = Store(":memory:")
    client = TestClient(create_app(make_client().app.state.settings, store=store))
    noon = (datetime.now(UTC) - timedelta(days=3)).replace(microsecond=0)
    store.upsert(Sighting("Pete", Where.INSIDE, noon + timedelta(hours=1), False, "a", noon))
    store.journal_add(noon + timedelta(hours=1, minutes=10), "left", "Pete", "auto")
    store.journal_add_manual(noon, "fed", None)  # tapped entries are not trips
    rng = {"start": iso(noon - timedelta(days=1)), "end": iso(noon + timedelta(days=2))}
    body = client.get("/api/trips", params=rng).json()
    assert [(t["kind"], t["cat"]) for t in body["trips"]] == [("left", "Pete")]
    assert body["known_from"] == {"Pete": noon.isoformat(), "Pedro": None}
    [stay] = [s for s in body["stays"] if s["cat"] == "Pete"]
    assert stay["start"] == noon.isoformat() and stay["seen_seconds"] == 3600


def test_the_stats_are_empty_before_any_sightings_and_the_range_is_validated():
    client = make_client()
    now = datetime.now(UTC)
    ok = {"start": iso(now - timedelta(days=90)), "end": iso(now)}
    assert client.get("/api/trips", params=ok).json() == {
        "trips": [],
        "stays": [],
        "known_from": {"Pete": None, "Pedro": None},
    }
    too_long = {"start": iso(now - timedelta(days=400)), "end": iso(now)}
    assert client.get("/api/trips", params=too_long).status_code == 422
    assert (
        client.get(
            "/api/trips", params={"start": "2026-01-01T00:00:00", "end": ok["end"]}
        ).status_code
        == 422
    )


def test_mock_mode_has_a_month_of_stays_with_one_long_absence_for_the_stats():
    settings = make_client(mock=True).app.state.settings
    with TestClient(create_app(settings, store=Store(":memory:"))) as client:
        now = datetime.now(UTC)
        rng = {"start": iso(now - timedelta(days=40)), "end": iso(now + timedelta(days=1))}
        body = client.get("/api/trips", params=rng).json()
    left = [t for t in body["trips"] if t["cat"] == "Pete" and t["kind"] == "left"]
    assert 40 <= len(left) <= 70  # about two outings a day for a month, minus rainy-day skips
    assert len({datetime.fromisoformat(t["at"]).hour for t in left}) >= 4  # spread through the day
    pedro = sorted(
        (datetime.fromisoformat(t["at"]), t["kind"]) for t in body["trips"] if t["cat"] == "Pedro"
    )
    gaps = [
        b[0] - a[0]
        for a, b in zip(pedro, pedro[1:], strict=False)
        if (a[1], b[1]) == ("left", "arrived")
    ]
    assert max(gaps) > timedelta(hours=40)  # the two days he disappeared


def test_mock_times_are_in_the_servers_local_timezone_not_utc():
    import os
    import time

    from app import mock

    old = os.environ.get("TZ")
    os.environ["TZ"] = "America/Chicago"
    time.tzset()
    try:
        store = Store(":memory:")
        mock.seed(store, ("Pete",), datetime(2026, 12, 20, 15, 0, tzinfo=UTC), days=10)
        everything = store.since(datetime(2026, 1, 1, tzinfo=UTC))
        outings = {s.at.astimezone().hour for s in everything if s.where is Where.OUTSIDE}
    finally:
        if old is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = old
        time.tzset()
    # The cat steps out around 7-10 AM and 5-8 PM local. Generated in UTC and shown in Chicago
    # those would be 1-4 AM and 11 AM-2 PM, so nothing would land in the evening or the small hours.
    assert outings and min(outings) >= 6 and max(outings) <= 21, sorted(outings)
