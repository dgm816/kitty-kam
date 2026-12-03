from datetime import datetime, timedelta

from app.models import Sighting, State, Where
from app.presence import presence_all, presence_for

NOW = datetime(2026, 12, 20, 15, 0)


def seen(cat, where, minutes_ago=0, active=False):
    return Sighting(cat, where, NOW - timedelta(minutes=minutes_ago), active)


def test_no_sightings_is_unknown():
    p = presence_for("Pete", [], NOW)
    assert p.state is State.UNKNOWN and p.last_seen is None and p.confidence == 0


def test_recent_indoor_sighting_means_inside():
    p = presence_for("Pete", [seen("Pete", Where.INSIDE, 5)], NOW)
    assert p.state is State.INSIDE and p.confidence > 0.9


def test_latest_sighting_wins_when_cat_goes_out():
    sightings = [seen("Pete", Where.INSIDE, 30), seen("Pete", Where.OUTSIDE, 2)]
    assert presence_for("Pete", sightings, NOW).state is State.OUTSIDE


def test_latest_sighting_wins_when_cat_comes_home():
    sightings = [seen("Pete", Where.OUTSIDE, 30), seen("Pete", Where.INSIDE, 2)]
    assert presence_for("Pete", sightings, NOW).state is State.INSIDE


def test_outside_sighting_goes_stale_much_faster_than_inside():
    outside = presence_for("Pete", [seen("Pete", Where.OUTSIDE, 4 * 60)], NOW)
    inside = presence_for("Pete", [seen("Pete", Where.INSIDE, 4 * 60)], NOW)
    assert outside.state is State.UNKNOWN
    assert inside.state is State.INSIDE


def test_stale_state_keeps_last_seen_details():
    p = presence_for("Pete", [seen("Pete", Where.OUTSIDE, 8 * 60)], NOW)
    assert p.state is State.UNKNOWN
    assert p.last_seen_where is Where.OUTSIDE and p.last_seen == NOW - timedelta(hours=8)


def test_active_sighting_counts_as_now():
    # Tracked for hours (sleeping in view): still fully confident.
    old_but_active = Sighting("Pete", Where.INSIDE, NOW - timedelta(hours=10), active=True)
    assert presence_for("Pete", [old_but_active], NOW).confidence == 0.95


def test_unidentified_cat_does_not_change_state():
    sightings = [seen("Pete", Where.INSIDE, 20), seen(None, Where.OUTSIDE, 1)]
    assert presence_for("Pete", sightings, NOW).state is State.INSIDE


def test_cats_are_tracked_independently_and_names_are_case_insensitive():
    sightings = [seen("pete", Where.INSIDE, 5), seen("Pedro", Where.OUTSIDE, 5)]
    result = {p.cat: p.state for p in presence_all(["Pete", "Pedro"], sightings, NOW)}
    assert result == {"Pete": State.INSIDE, "Pedro": State.OUTSIDE}


def test_future_sightings_are_ignored():
    future = Sighting("Pete", Where.INSIDE, NOW + timedelta(minutes=5))
    assert presence_for("Pete", [future], NOW).state is State.UNKNOWN
