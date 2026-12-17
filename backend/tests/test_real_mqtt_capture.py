"""Replay real Frigate MQTT messages through the whole pipeline.

The fixture is a slice of a genuine capture (see fixtures/README.md), so these tests catch
the places where Frigate really behaves differently from what the documentation suggests.
"""

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app.models import State, Where
from app.mqtt import MqttListener
from app.sightings import normalize_event
from app.store import Store
from app.tracker import Tracker
from tests.test_health import make_client

LINES = (Path(__file__).parent / "fixtures" / "frigate_mqtt_events.jsonl").read_text().splitlines()
MESSAGES = [json.loads(line) for line in LINES]

OUTSIDE_CAM = "test_-_reolink_rlc-811a"
INSIDE_CAM = "test_cam_-_ankke_i91by"


def settings():
    return replace(
        make_client().app.state.settings,
        cats=("Pete", "Pedro"),
        labels=("cat",),
        cam_outside=OUTSIDE_CAM,
        cam_inside=INSIDE_CAM,
    )


def replay(lines=LINES) -> Tracker:
    tracker = Tracker(settings(), Store(":memory:"))
    listener = MqttListener(tracker.settings, tracker.ingest)
    for line in lines:  # the bytes exactly as the broker delivered them
        listener.handle_message("frigate/events", line.encode())
    return tracker


def after(event_suffix: str, index: int = -1) -> dict:
    return [m for m in MESSAGES if m["after"]["id"].endswith(event_suffix)][index]["after"]


def stored(tracker: Tracker) -> dict:
    return {s.event_id[-6:]: s for s in tracker.store.since(datetime(2000, 1, 1, tzinfo=UTC))}


def just_after_the_capture() -> datetime:
    times = [m["after"].get("end_time") or m["after"]["frame_time"] for m in MESSAGES]
    return datetime.fromtimestamp(max(times), tz=UTC) + timedelta(seconds=5)


# --- the fixture itself: guard the facts the rest of the app relies on ----------------


def test_the_fixture_is_real_frigate_output_with_the_quirks_we_depend_on():
    assert len(MESSAGES) == 22 and {m["type"] for m in MESSAGES} == {"new", "update", "end"}
    labels = {type(m["after"]["sub_label"]).__name__ for m in MESSAGES}
    assert labels == {"NoneType", "list"}  # never a bare string over MQTT
    ends = [m["after"] for m in MESSAGES if m["type"] == "end"]
    assert ends and all(a["end_time"] for a in ends)
    assert any(a["active"] for a in ends)  # Frigate still says active=True once the event has ended
    assert any(
        not m["after"]["active"] and m["after"]["end_time"] is None for m in MESSAGES
    )  # resting, still tracked


# --- replaying it ----------------------------------------------------------------------


def test_every_real_message_is_handled_and_people_and_dogs_are_ignored():
    sightings = stored(replay())
    assert set(sightings) == {"mhlqeb", "e84fb3", "tqevhr", "h1jkh2", "ltt4f6", "0g2yoy"}
    assert "3a0p78" not in sightings  # the person
    assert "9bho8i" not in sightings  # the dog: only cats are tracked


def test_named_cats_become_identified_sightings_on_the_right_side():
    sightings = stored(replay())
    assert (sightings["mhlqeb"].cat, sightings["mhlqeb"].where) == ("Pete", Where.OUTSIDE)
    assert (sightings["h1jkh2"].cat, sightings["h1jkh2"].where) == ("Pete", Where.INSIDE)
    assert (sightings["0g2yoy"].cat, sightings["0g2yoy"].where) == ("Pete", Where.INSIDE)


def test_cats_that_are_not_ours_are_stored_unidentified_and_change_nothing():
    sightings = stored(replay())
    for suffix in ("e84fb3", "tqevhr", "ltt4f6"):  # "Mittens" twice, a cat nobody named
        assert sightings[suffix].cat is None, suffix


def test_an_event_is_over_when_end_time_is_set_not_when_active_goes_false():
    sightings = stored(replay())
    for suffix in ("mhlqeb", "h1jkh2", "0g2yoy", "e84fb3", "ltt4f6"):
        assert not sightings[suffix].active, (
            suffix
        )  # they have an end_time, even though active=True
        end = datetime.fromtimestamp(after(suffix)["end_time"], tz=UTC)
        assert sightings[suffix].at == end
    # Mittens went still ("active": false) but Frigate is still tracking her: she is not over.
    assert sightings["tqevhr"].active
    assert sightings["tqevhr"].at == datetime.fromtimestamp(after("tqevhr")["frame_time"], tz=UTC)


def test_the_start_of_each_event_is_kept_for_timing_arrivals():
    for suffix, sighting in stored(replay()).items():
        assert sighting.started == datetime.fromtimestamp(after(suffix)["start_time"], tz=UTC), (
            suffix
        )


def test_a_name_that_only_arrives_in_the_final_message_still_counts():
    messages = [line for line in LINES if json.loads(line)["after"]["id"].endswith("0g2yoy")]
    assert len(messages) == 3
    before_the_end = stored(replay(messages[:-1]))["0g2yoy"]
    assert before_the_end.cat is None and before_the_end.active  # tracked, but nobody knows who yet
    assert stored(replay(messages))["0g2yoy"].cat == "Pete"  # the 'end' message names him


def test_an_end_message_for_an_event_we_never_saw_start_is_still_recorded():
    only_the_end = [line for line in LINES if json.loads(line)["after"]["id"].endswith("e84fb3")]
    assert len(only_the_end) == 1 and json.loads(only_the_end[0])["type"] == "end"
    assert "e84fb3" in stored(replay(only_the_end))


def test_replay_order_does_not_change_what_ends_up_stored():
    forward = {k: (v.cat, v.where, v.active) for k, v in stored(replay()).items()}
    # An event's messages must stay in order (the last one wins); shuffle only between events.
    by_event: dict[str, list[str]] = {}
    for line in LINES:
        by_event.setdefault(json.loads(line)["after"]["id"], []).append(line)
    interleaved = [line for event in reversed(list(by_event.values())) for line in event]
    assert {
        k: (v.cat, v.where, v.active) for k, v in stored(replay(interleaved)).items()
    } == forward


def test_both_cameras_seeing_the_same_cat_is_home_not_a_departure():
    tracker = replay()
    now = just_after_the_capture()
    pete = {p.cat: p for p in tracker.presence(now)}["Pete"]
    assert pete.state is State.HERE and pete.is_home  # seen on the inside camera seconds ago
    assert pete.last_seen_where is Where.INSIDE
    tracker.sync_journal(now)
    assert tracker.store.journal_between(now - timedelta(days=1), now + timedelta(days=1)) == []


def test_out_of_view_for_longer_than_the_gap_is_away_and_flagged_as_last_seen_inside():
    tracker = replay()
    soon = just_after_the_capture() + timedelta(minutes=8)
    later = just_after_the_capture() + timedelta(hours=5)
    pete_soon = {p.cat: p for p in tracker.presence(soon)}["Pete"]
    assert pete_soon.state is State.OUT_OF_VIEW  # still within the 10 minute gap
    pete = {p.cat: p for p in tracker.presence(later)}["Pete"]
    assert pete.state is State.AWAY and pete.last_seen_where is Where.INSIDE
    # The simple rule's weak spot: a cat last seen on the inside camera can't have walked out of
    # it, so this is more likely a nap out of view. The diagnostic makes that visible.
    flagged = tracker.lost_while_inside(later)
    assert flagged["count"] == 1 and flagged["recent"][0]["cat"] == "Pete"


@pytest.mark.parametrize("index", range(len(MESSAGES)))
def test_normalizing_a_real_message_never_raises_and_only_keeps_what_it_should(index):
    message = MESSAGES[index]["after"]
    result = normalize_event(message, settings())
    if message["label"] != "cat":  # the person and the dog
        assert result is None
    else:
        assert result is not None and result.event_id == message["id"]
