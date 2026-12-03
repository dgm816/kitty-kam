import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from app.main import create_app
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


def test_mock_mode_fills_a_week_of_journal_with_trips_and_feedings():
    settings = replace(make_client(mock=True).app.state.settings)
    with TestClient(create_app(settings, store=Store(":memory:"))) as client:
        week = {
            "start": iso(datetime.now(UTC) - timedelta(days=8)),
            "end": iso(datetime.now(UTC) + timedelta(days=1)),
        }
        body = client.get("/api/journal", params=week).json()
    kinds = {(e["source"], e["kind"]) for e in body["entries"]}
    assert {("auto", "left"), ("auto", "arrived"), ("manual", "fed"), ("manual", "treats")} <= kinds
    assert (
        body["summary"]["cats"]["Pete"]["left"] >= 10
        and body["summary"]["cats"]["Pete"]["out_seconds"] > 0
    )


def mqtt(kind, **after):
    return json.dumps({"type": kind, "before": {}, "after": after}).encode()


def test_live_events_become_journal_entries_start_to_finish():
    client = make_client()
    tracker: Tracker = client.app.state.tracker
    listener = MqttListener(tracker.settings, tracker.ingest)
    now = datetime.now(UTC).timestamp()

    def send(kind, event_id, camera, cat, seconds_ago, end=None):
        listener.handle_message(
            "frigate/events",
            mqtt(
                kind,
                id=event_id,
                label="cat",
                camera=camera,
                sub_label=[cat, 0.9] if cat else None,
                start_time=now - seconds_ago,
                frame_time=now - seconds_ago,
                end_time=end,
            ),
        )

    def journal():
        return [
            (e["kind"], e["cat"])
            for e in client.get("/api/journal", params=today_range()).json()["entries"]
        ]

    send("end", "e1", "cam_in", "Pete", 600, end=now - 590)  # seen inside
    assert journal() == []  # the first sighting is not an arrival
    send("new", "e2", "cam_out", None, 300)  # a cat outside, not yet identified
    assert journal() == []
    send("update", "e2", "cam_out", "Pete", 300)  # ...now Frigate says it's Pete
    assert journal() == [("left", "Pete")]
    send("new", "e3", "cam_in", "Pete", 60)  # and he comes back in
    assert journal() == [("left", "Pete"), ("arrived", "Pete")]

    send("update", "e2", "cam_out", None, 300)  # Frigate un-names the outside event
    assert journal() == []  # the departure it implied goes away too


def test_backfill_style_ingest_in_any_order_gives_the_same_journal():
    base = make_client().app.state.settings
    now = datetime.now(UTC).timestamp()
    events = [
        {
            "id": "a",
            "label": "cat",
            "camera": "cam_in",
            "sub_label": "Pete",
            "start_time": now - 900,
            "end_time": now - 880,
        },
        {
            "id": "b",
            "label": "cat",
            "camera": "cam_out",
            "sub_label": "Pete",
            "start_time": now - 600,
            "end_time": now - 590,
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
        results.append(
            [
                (e.kind, round(e.at.timestamp()))
                for e in tracker.store.journal_between(start, start + timedelta(days=2))
            ]
        )
    assert results[0] == results[1] and [k for k, _ in results[0]] == ["left", "arrived"]


def test_trips_endpoint_returns_only_automatic_arrivals_and_departures():
    store = Store(":memory:")
    client = TestClient(create_app(make_client().app.state.settings, store=store))
    noon = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
    store.journal_add(noon, "left", "Pete", "auto")
    store.journal_add(noon + timedelta(hours=2), "arrived", "Pete", "auto")
    store.journal_add_manual(noon, "fed", None)  # tapped entries are not trips
    rng = {"start": iso(noon - timedelta(days=1)), "end": iso(noon + timedelta(days=1))}
    body = client.get("/api/trips", params=rng).json()
    assert [(t["kind"], t["cat"]) for t in body["trips"]] == [("left", "Pete"), ("arrived", "Pete")]
    assert body["first_at"] == noon.isoformat()


def test_trips_first_at_is_empty_before_any_trip_and_range_is_validated():
    client = make_client()
    now = datetime.now(UTC)
    ok = {"start": iso(now - timedelta(days=90)), "end": iso(now)}
    assert client.get("/api/trips", params=ok).json() == {"trips": [], "first_at": None}
    too_long = {"start": iso(now - timedelta(days=400)), "end": iso(now)}
    assert client.get("/api/trips", params=too_long).status_code == 422
    assert (
        client.get(
            "/api/trips", params={"start": "2026-01-01T00:00:00", "end": ok["end"]}
        ).status_code
        == 422
    )


def test_mock_mode_has_a_month_of_varied_trips_for_the_stats():
    settings = make_client(mock=True).app.state.settings
    with TestClient(create_app(settings, store=Store(":memory:"))) as client:
        rng = {
            "start": iso(datetime.now(UTC) - timedelta(days=40)),
            "end": iso(datetime.now(UTC) + timedelta(days=1)),
        }
        trips = client.get("/api/trips", params=rng).json()["trips"]
    pete_left = [t for t in trips if t["cat"] == "Pete" and t["kind"] == "left"]
    assert 40 <= len(pete_left) <= 60  # ~2 a day for 30 days, minus rainy-day skips
    hours = {datetime.fromisoformat(t["at"]).hour for t in pete_left}
    assert len(hours) >= 4  # weekdays, weekends and jitter spread them out


def test_mock_times_are_in_the_servers_local_timezone_not_utc(monkeypatch):
    import os
    import time

    from app import mock

    old = os.environ.get("TZ")
    os.environ["TZ"] = "America/Chicago"
    time.tzset()
    try:
        store = Store(":memory:")
        mock.seed(store, ("Pete",), datetime(2026, 12, 20, 15, 0, tzinfo=UTC), days=10)
        hours = {
            s.at.astimezone().hour
            for s in store.since(datetime(2026, 1, 1, tzinfo=UTC))
            if s.event_id.startswith("mock") and s.at.day != 20
        }
    finally:
        if old is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = old
        time.tzset()
    # Cats go out around 7-11 AM and 4-8 PM local; in UTC those would read as 1-5 AM and 10 AM-2 PM.
    assert hours and min(hours) >= 6 and max(hours) <= 21, sorted(hours)
