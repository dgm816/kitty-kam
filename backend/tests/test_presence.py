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
    assert p.state is State.HERE and p.is_home and p.since == at(0)


def test_a_sighting_that_just_ended_is_still_here_then_out_of_view_for_the_gap_then_away():
    sightings = [seen("Pete", IN, 0, 30)]
    assert state(sightings, 31).state is State.HERE  # a minute ago
    out = state(sightings, 38)  # eight minutes ago
    assert out.state is State.OUT_OF_VIEW and out.is_home  # still counts as here
    assert state(sightings, 45).state is State.AWAY  # fifteen minutes ago


def test_away_starts_when_the_gap_runs_out_and_remembers_the_last_sighting():
    p = state([seen("Pete", OUT, 0, 5)], 60)
    assert p.state is State.AWAY and not p.is_home
    assert p.since == at(15)  # last seen + the 10 minute gap
    assert p.last_seen == at(5) and p.last_seen_where is OUT


def test_inside_and_outside_are_the_same_to_presence():
    assert state([seen("Pete", IN, 0, 5)], 60).state is State.AWAY
    assert state([seen("Pete", OUT, 0, 5)], 60).state is State.AWAY


def test_a_cat_away_for_days_is_still_reported_with_when_it_was_last_seen():
    p = state([seen("Pete", OUT, 0, 5)], 3 * 24 * 60)
    assert p.state is State.AWAY and p.last_seen == at(5)


def test_coming_back_after_being_away_starts_a_new_stay():
    sightings = [seen("Pete", OUT, 0, 5), seen("Pete", OUT, 600, 602, active=True)]
    p = state(sightings, 602)
    assert p.state is State.HERE and p.since == at(600)


def test_both_cameras_count_as_home():
    sightings = [seen("Pete", OUT, 0, 5), seen("Pete", IN, 8, 20, active=True)]
    p = state(sightings, 20)
    assert p.state is State.HERE and p.since == at(0)  # one stay: never away in between


def test_unidentified_cats_say_nothing_about_a_named_cat():
    assert state([seen(None, IN, 0, 30, active=True)], 30).state is State.UNKNOWN


def test_cats_are_independent_and_names_ignore_case():
    sightings = [seen("pete", IN, 0, 30, active=True), seen("Pedro", OUT, 0, 5)]
    result = {p.cat: p.state for p in presence_all(["Pete", "Pedro"], sightings, at(60))}
    assert result == {"Pete": State.HERE, "Pedro": State.AWAY}
