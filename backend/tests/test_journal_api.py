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
