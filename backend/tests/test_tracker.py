import json
from datetime import UTC, datetime, timedelta

from app.models import State
from app.mqtt import MqttListener
from app.store import Store
from app.tracker import Tracker
from tests.test_health import make_client


def make_tracker():
    settings = make_client().app.state.settings  # cats Pete/Pedro, cams cam_out/cam_in
    return Tracker(settings, Store(":memory:"))


def mqtt_event(kind, **after):
    return json.dumps({"type": kind, "before": {}, "after": after}).encode()


def states(tracker, now=None):
    return {p.cat: p.state for p in tracker.presence(now)}


def test_mqtt_events_drive_presence_through_the_whole_pipeline():
    tracker = make_tracker()
    listener = MqttListener(tracker.settings, tracker.ingest)
    now = datetime.now(UTC).timestamp()

    # Pete is spotted outside, then the event ends.
    listener.handle_message(
        "frigate/events",
        mqtt_event(
            "new",
            id="e1",
            label="cat",
            camera="cam_out",
            sub_label=["Pete", 0.9],
            frame_time=now - 60,
            end_time=None,
        ),
    )
    assert states(tracker)["Pete"] is State.OUTSIDE
    listener.handle_message(
        "frigate/events",
        mqtt_event(
            "end",
            id="e1",
            label="cat",
            camera="cam_out",
            sub_label=["Pete", 0.9],
            frame_time=now - 30,
            end_time=now - 30,
        ),
    )
    # Then he walks in and is seen on the indoor camera.
    listener.handle_message(
        "frigate/events",
        mqtt_event(
            "new",
            id="e2",
            label="cat",
            camera="cam_in",
            sub_label=["Pete", 0.95],
            frame_time=now,
            end_time=None,
        ),
    )
    assert states(tracker) == {"Pete": State.INSIDE, "Pedro": State.UNKNOWN}


def test_listener_ignores_other_topics_and_bad_payloads():
    tracker = make_tracker()
    listener = MqttListener(tracker.settings, tracker.ingest)
    listener.handle_message("frigate/stats", b"{}")
    listener.handle_message("frigate/events", b"not json")
    listener.handle_message("frigate/events", b"[1, 2]")
    assert tracker.store.count() == 0


def test_events_for_other_cameras_or_labels_are_not_stored():
    tracker = make_tracker()
    assert (
        tracker.ingest({"id": "x", "label": "person", "camera": "cam_out", "start_time": 1}) is None
    )
    assert (
        tracker.ingest({"id": "y", "label": "cat", "camera": "elsewhere", "start_time": 1}) is None
    )
    assert tracker.store.count() == 0


def test_active_sighting_that_goes_quiet_stops_counting_as_now():
    tracker = make_tracker()
    now = datetime.now(UTC)
    tracker.ingest(
        {
            "id": "e1",
            "label": "cat",
            "camera": "cam_in",
            "sub_label": "Pete",
            "frame_time": (now - timedelta(hours=8)).timestamp(),
            "end_time": None,
        }
    )
    # Still "active" in the DB, but silent for 8h: confidence must have decayed.
    [pete, _] = tracker.presence(now)
    assert pete.confidence < 0.95
