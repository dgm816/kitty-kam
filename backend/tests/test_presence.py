from datetime import UTC, datetime, timedelta

from app.models import Sighting, State, Where
from app.presence import presence_all, presence_for

T0 = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
IN, OUT = Where.INSIDE, Where.OUTSIDE


def at(minutes: float) -> datetime:
    return T0 + timedelta(minutes=minutes)


def seen(cat, where, start, end=None, active=False):
    end = start + 1 if end is None else end
    return Sighting(cat, where, at(end), active, f"{cat}-{where}-{start}", at(start))


def state(sightings, now_minutes, cat="Pete"):
    return presence_for(cat, sightings, at(now_minutes))


def test_a_cat_never_seen_is_unknown():
    p = state([], 0)
    assert p.state is State.UNKNOWN and p.last_seen is None and p.since is None
    assert not p.is_home


def test_a_cat_frigate_is_tracking_right_now_is_here():
    p = state([seen("Pete", IN, 0, 30, active=True)], 30)
    assert p.state is State.HERE and p.is_home
    assert p.since == at(0)


def test_a_sighting_that_just_ended_still_counts_as_here_for_a_moment():
    sightings = [seen("Pete", IN, 0, 30)]
    assert state(sightings, 31).state is State.HERE  # a minute ago
    assert state(sightings, 40).state is State.RESTING  # ten minutes ago


def test_out_of_view_after_being_inside_means_resting_even_for_many_hours():
    p = state([seen("Pete", IN, 0, 30)], 10 * 60)
    assert p.state is State.RESTING and p.is_home
    assert p.last_seen == at(30) and p.last_seen_where is IN
    assert p.since == at(0)  # the stay began at the first sighting


def test_resting_is_only_assumed_for_so_long():
    p = state([seen("Pete", IN, 0, 30)], 30 + 25 * 60)  # 25 hours later
    assert p.state is State.AWAY and not p.is_home
    assert p.last_seen == at(30) and p.last_seen_where is IN


def test_just_out_of_view_outside_is_nearby_and_then_away_from_when_last_seen():
    sightings = [seen("Pete", OUT, 0, 5)]
    assert state(sightings, 10).state is State.NEARBY  # within the 10-minute grace
    gone = state(sightings, 60)
    assert gone.state is State.AWAY
    assert gone.since == at(5)  # away from when we last saw it, not from when we noticed
    assert gone.last_seen_where is OUT


def test_a_cat_away_for_days_is_still_reported_with_when_it_was_last_seen():
    p = state([seen("Pete", OUT, 0, 5)], 3 * 24 * 60)
    assert p.state is State.AWAY and p.last_seen == at(5)


def test_coming_back_after_being_away_starts_a_new_stay():
    sightings = [seen("Pete", OUT, 0, 5), seen("Pete", OUT, 600, 602, active=True)]
    p = state(sightings, 602)
    assert p.state is State.HERE and p.since == at(600)


def test_both_cameras_count_as_home():
    # Seen outside, then in: one stay, no "away" in between.
    sightings = [seen("Pete", OUT, 0, 5), seen("Pete", IN, 8, 20, active=True)]
    p = state(sightings, 20)
    assert p.state is State.HERE and p.since == at(0)


def test_unidentified_cats_say_nothing_about_a_named_cat():
    p = state([seen(None, IN, 0, 30, active=True)], 30)
    assert p.state is State.UNKNOWN


def test_cats_are_independent_and_names_ignore_case():
    sightings = [seen("pete", IN, 0, 30, active=True), seen("Pedro", OUT, 0, 5)]
    result = {p.cat: p.state for p in presence_all(["Pete", "Pedro"], sightings, at(60))}
    assert result == {"Pete": State.HERE, "Pedro": State.AWAY}
