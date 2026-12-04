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
    minute = 60

    def send(kind, event_id, camera, seconds_ago, end=None):
        listener.handle_message(
            "frigate/events",
            mqtt_event(
                kind,
                id=event_id,
                label="cat",
                camera=camera,
                sub_label=["Pete", 0.9],
                start_time=now - seconds_ago,
                frame_time=now - seconds_ago,
                end_time=end,
            ),
        )

    # Pete naps in the cat house, then walks out and is not seen again.
    send("end", "e1", "cam_in", 90 * minute, end=now - 80 * minute)
    assert states(tracker) == {
        "Pete": State.RESTING,
        "Pedro": State.UNKNOWN,
    }  # out of view inside: napping
    send("end", "e2", "cam_out", 40 * minute, end=now - 39 * minute)
    assert states(tracker)["Pete"] is State.AWAY  # last seen outside, long enough ago

    # He comes back and is on the inside camera right now.
    send("new", "e3", "cam_in", 30)
    assert states(tracker)["Pete"] is State.HERE


def test_a_sleeper_the_camera_no_longer_updates_is_still_counted_as_home():
    tracker = make_tracker()
    now = datetime.now(UTC)
    # Frigate never sent an "end" for this one (say, we restarted), and it's hours old.
    tracker.ingest(
        {
            "id": "e1",
            "label": "cat",
            "camera": "cam_in",
            "sub_label": "Pete",
            "start_time": (now - timedelta(hours=8)).timestamp(),
            "frame_time": (now - timedelta(hours=8)).timestamp(),
            "end_time": None,
        }
    )
    p = tracker.presence(now)[0]
    assert p.state is State.RESTING  # no longer "in view", but last seen inside: napping
    assert p.is_home


def test_an_outside_sighting_that_goes_quiet_does_not_keep_a_cat_home_forever():
    tracker = make_tracker()
    now = datetime.now(UTC)
    tracker.ingest(
        {
            "id": "e1",
            "label": "cat",
            "camera": "cam_out",
            "sub_label": "Pete",
            "start_time": (now - timedelta(hours=3)).timestamp(),
            "frame_time": (now - timedelta(hours=3)).timestamp(),
            "end_time": None,
        }
    )
    assert tracker.presence(now)[0].state is State.AWAY


def test_a_cat_away_for_days_still_shows_when_it_was_last_seen():
    tracker = make_tracker()
    now = datetime.now(UTC)
    gone = (now - timedelta(days=4)).timestamp()
    tracker.ingest(
        {
            "id": "e1",
            "label": "cat",
            "camera": "cam_out",
            "sub_label": "Pete",
            "start_time": gone,
            "end_time": gone + 60,
        }
    )
    p = tracker.presence(now)[0]
    assert p.state is State.AWAY and p.last_seen is not None
    assert timedelta(days=3, hours=23) < now - p.last_seen < timedelta(days=4, hours=1)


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
