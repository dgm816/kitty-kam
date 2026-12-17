import json
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

from app.models import Where
from app.sightings import normalize_event
from tests.test_health import make_client

EVENTS = json.loads((Path(__file__).parent / "fixtures" / "frigate_api_events.json").read_text())


def settings(**overrides):
    base = make_client().app.state.settings
    return replace(base, **overrides)


def real(kind):
    """A real event from Frigate 0.18.3, retargeted at the configured cameras."""
    return next(e for e in EVENTS if e["label"] == kind)


def test_unnamed_cat_event_becomes_unidentified_sighting():
    event = {**real("cat"), "camera": "cam_out"}
    s = normalize_event(event, settings())
    assert s is not None and s.cat is None and s.where is Where.OUTSIDE
    assert s.event_id == event["id"]


def test_named_cat_is_identified_case_insensitively():
    event = {**real("cat"), "camera": "cam_in", "sub_label": "pete"}
    s = normalize_event(event, settings())
    assert s.cat == "Pete" and s.where is Where.INSIDE


def test_real_named_cat_is_identified():
    event = next(e for e in EVENTS if e["sub_label"])
    s = normalize_event(event, settings(cam_outside=event["camera"]))
    assert s.cat == "Pete" and s.where is Where.OUTSIDE


def test_other_animals_can_count_as_cats_when_listed_in_labels():
    event = {**real("dog"), "camera": "cam_out", "sub_label": "Pete"}
    assert normalize_event(event, settings()) is None  # only cats by default
    assert normalize_event(event, settings(labels=("cat", "dog"))).cat == "Pete"


def test_sub_label_that_is_not_one_of_our_cats_is_unidentified():
    event = {**real("cat"), "camera": "cam_in", "sub_label": "Mittens"}
    assert normalize_event(event, settings()).cat is None


def test_mqtt_style_sub_label_list():
    event = {
        "label": "cat",
        "camera": "cam_in",
        "sub_label": ["Pedro", 0.93],
        "frame_time": 1_800_000_000.0,
        "end_time": None,
        "id": "x",
    }
    s = normalize_event(event, settings())
    assert s.cat == "Pedro" and s.active
    assert s.at == datetime.fromtimestamp(1_800_000_000, tz=UTC)


def test_finished_event_uses_end_time_and_is_not_active():
    event = {"label": "cat", "camera": "cam_in", "start_time": 100.0, "end_time": 160.0}
    s = normalize_event(event, settings())
    assert not s.active and s.at == datetime.fromtimestamp(160, tz=UTC)


def test_ignores_other_labels_cameras_and_false_positives():
    cfg = settings()
    assert normalize_event({**real("person"), "camera": "cam_out"}, cfg) is None
    assert normalize_event({**real("cat"), "camera": "some_other_cam"}, cfg) is None
    assert (
        normalize_event({**real("cat"), "camera": "cam_out", "false_positive": True}, cfg) is None
    )
