from datetime import UTC, datetime, timedelta

from app.journal import derive, summarize
from app.models import JournalEntry, Sighting, Where
from app.timeline import stays

T0 = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
IN, OUT = Where.INSIDE, Where.OUTSIDE


def at(minutes: float) -> datetime:
    return T0 + timedelta(minutes=minutes)


def seen(cat, where, start, end=None, active=False):
    end = start + 1 if end is None else end
    return Sighting(cat, where, at(end), active, f"{cat}-{where}-{start}", at(start))


def entries(sightings, now_minutes, cats=("Pete",)):
    return derive(sightings, list(cats), at(now_minutes))


def test_a_cat_that_has_only_ever_been_home_makes_no_entries():
    assert entries([seen("Pete", IN, 0, 60)], 90) == []


def test_wandering_off_is_a_departure_timed_when_it_was_last_seen():
    assert entries([seen("Pete", IN, 0, 60), seen("Pete", OUT, 70, 75)], 200) == [
        (at(75), "left", "Pete")
    ]


def test_a_departure_waits_for_the_grace_period_to_pass():
    sightings = [seen("Pete", OUT, 0, 5)]
    assert entries(sightings, 8) == []  # may still be right there
    assert entries(sightings, 30) == [(at(5), "left", "Pete")]  # time passing created it


def test_coming_back_is_an_arrival_when_it_is_seen_again():
    sightings = [seen("Pete", OUT, 0, 5), seen("Pete", IN, 100, 160)]
    assert entries(sightings, 170) == [(at(5), "left", "Pete"), (at(100), "arrived", "Pete")]


def test_napping_out_of_view_is_not_leaving():
    sightings = [seen("Pete", IN, 0, 60), seen("Pete", IN, 600, 660)]
    assert entries(sightings, 700) == []  # ten hours unseen, but last seen inside


def test_losing_track_after_the_nap_limit_is_a_departure_at_that_moment():
    now = 60 + 25 * 60
    assert entries([seen("Pete", IN, 0, 60)], now) == [
        (at(60) + timedelta(hours=24), "left", "Pete")
    ]


def test_walking_through_the_door_does_not_count_as_leaving_and_returning():
    sightings = [seen("Pete", IN, 0, 60), seen("Pete", OUT, 61, 63), seen("Pete", IN, 66, 120)]
    assert entries(sightings, 130) == []


def test_each_cat_has_its_own_entries_and_unnamed_cats_have_none():
    sightings = [
        seen("Pete", OUT, 0, 5),
        seen("Pedro", IN, 0, 60),
        seen(None, OUT, 0, 5),
    ]
    assert entries(sightings, 100, ("Pete", "Pedro")) == [(at(5), "left", "Pete")]


def test_entries_use_the_configured_spelling_of_the_name():
    assert entries([seen("pete", OUT, 0, 5)], 60) == [(at(5), "left", "Pete")]


# --- the day summary ---------------------------------------------------------

DAY_START, DAY_END, NOW = at(0), at(24 * 60), at(12 * 60)


def day(sightings, cats=("Pete",), now=NOW, known=None):
    cat_stays = {c: stays(sightings, c, now) for c in cats}
    first = {
        c: min((s.started or s.at for s in sightings if s.cat == c), default=None) for c in cats
    }
    return summarize([], cat_stays, known or first, list(cats), DAY_START, DAY_END, now)["cats"]


def test_time_with_us_and_away_add_up_to_the_time_we_know_about():
    # Home from midnight to 04:00 (inside, then 10 min grace after stepping out), then away.
    sightings = [seen("Pete", IN, 0, 200), seen("Pete", OUT, 235, 240)]
    pete = day(sightings)["Pete"]
    assert pete["home_seconds"] == (250) * 60  # 00:00 to 04:10, grace included
    assert pete["away_seconds"] == (12 * 60 - 250) * 60  # the rest of the morning up to now
    assert pete["home_seconds"] + pete["away_seconds"] == 12 * 3600


def test_a_cat_seen_asleep_all_day_is_home_all_day():
    pete = day([seen("Pete", IN, 0, 5)])["Pete"]  # then out of view: napping
    assert pete["home_seconds"] == 12 * 3600 and pete["away_seconds"] == 0


def test_time_that_has_not_happened_yet_is_not_counted():
    pete = day([seen("Pete", IN, 0, 5)], now=at(6 * 60))["Pete"]
    assert pete["home_seconds"] + pete["away_seconds"] == 6 * 3600


def test_time_before_the_first_sighting_is_left_out_not_counted_as_away():
    pete = day([seen("Pete", IN, 8 * 60, 9 * 60)])["Pete"]  # first seen at 08:00
    assert pete["home_seconds"] == 4 * 3600  # 08:00 to 12:00
    assert pete["away_seconds"] == 0


def test_a_cat_never_seen_has_nothing_to_report():
    assert day([])["Pete"] == {"left": 0, "arrived": 0, "home_seconds": 0, "away_seconds": 0}


def test_a_stay_from_the_night_before_counts_for_the_morning():
    # Slept in view until 23:00 the night before: still credited as home into this morning.
    sightings = [seen("Pete", IN, -300, -60)]
    pete = day(sightings)["Pete"]
    assert pete["home_seconds"] == 12 * 3600


def entry(minutes, kind, cat="Pete", source="auto", i=[0]):  # noqa: B006
    i[0] += 1
    return JournalEntry(i[0], at(minutes), kind, cat, source)


def test_the_summary_counts_departures_returns_and_tapped_entries():
    listed = [
        entry(10, "left"),
        entry(100, "arrived"),
        entry(200, "left"),
        entry(5, "fed", None, "manual"),
        entry(6, "fed", None, "manual"),
        entry(7, "treats", "Pete", "manual"),
    ]
    summary = summarize(listed, {"Pete": []}, {"Pete": None}, ["Pete"], DAY_START, DAY_END, NOW)
    assert (summary["cats"]["Pete"]["left"], summary["cats"]["Pete"]["arrived"]) == (2, 1)
    assert summary["manual"] == {"fed": 2, "treats": 1}
