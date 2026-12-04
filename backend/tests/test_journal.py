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


def test_a_cat_still_here_makes_no_entries():
    assert entries([seen("Pete", IN, 0, 60, active=True)], 90) == []


def test_a_departure_is_stamped_when_the_away_clock_starts():
    # Seen inside until 60, outside 70-75: the ten minute hole between them is within the gap, so
    # it is one stay. Last seen at 75, so the away clock starts at 85.
    sightings = [seen("Pete", IN, 0, 60), seen("Pete", OUT, 70, 75)]
    assert entries(sightings, 200) == [(at(85), "left", "Pete")]


def test_nothing_is_decided_until_the_gap_has_passed():
    sightings = [seen("Pete", OUT, 0, 5)]
    assert entries(sightings, 12) == []  # may be back any moment
    assert entries(sightings, 30) == [(at(15), "left", "Pete")]  # time passing created it


def test_coming_back_is_an_arrival_when_it_is_seen_again():
    sightings = [seen("Pete", OUT, 0, 5), seen("Pete", IN, 100, 160)]
    assert entries(sightings, 170) == [(at(15), "left", "Pete"), (at(100), "arrived", "Pete")]


def test_wandering_in_and_out_of_view_within_the_gap_is_not_leaving():
    sightings = [seen("Pete", OUT, 0, 5), seen("Pete", IN, 12, 15), seen("Pete", OUT, 22, 25)]
    assert entries(sightings, 30) == []


def test_a_departure_after_an_inside_sighting_looks_just_the_same():
    assert entries([seen("Pete", IN, 0, 60)], 200) == [(at(70), "left", "Pete")]


def test_each_cat_has_its_own_entries_and_unnamed_cats_have_none():
    sightings = [
        seen("Pete", OUT, 0, 5),
        seen("Pedro", IN, 0, 60, active=True),
        seen(None, OUT, 0, 5),
    ]
    assert entries(sightings, 100, ("Pete", "Pedro")) == [(at(15), "left", "Pete")]


def test_entries_use_the_configured_spelling_of_the_name():
    assert entries([seen("pete", OUT, 0, 5)], 60) == [(at(15), "left", "Pete")]


# --- the day summary ---------------------------------------------------------

DAY_START, DAY_END, NOW = at(0), at(24 * 60), at(12 * 60)


def day(sightings, cats=("Pete",), now=NOW, known=None):
    cat_stays = {c: stays(sightings, c, now) for c in cats}
    first = {
        c: min((s.started or s.at for s in sightings if s.cat == c), default=None) for c in cats
    }
    return summarize([], cat_stays, known or first, list(cats), DAY_START, DAY_END, now)["cats"]


def test_time_with_us_and_away_add_up_to_the_time_we_know_about():
    # In view 00:00-03:20, then 03:55-04:00: two stays, each with its 10 minute gap on the end.
    sightings = [seen("Pete", IN, 0, 200), seen("Pete", OUT, 235, 240)]
    pete = day(sightings)["Pete"]
    assert pete["home_seconds"] == (210 + 15) * 60
    assert pete["away_seconds"] == (12 * 60 - 225) * 60
    assert pete["home_seconds"] + pete["away_seconds"] == 12 * 3600


def test_a_cat_seen_only_briefly_gets_just_the_gap_of_credit():
    pete = day([seen("Pete", IN, 0, 5)])["Pete"]
    assert pete["home_seconds"] == 15 * 60  # 5 minutes seen + 10 minute gap
    assert pete["away_seconds"] == (12 * 60 - 15) * 60


def test_a_cat_in_view_all_day_is_home_all_day():
    pete = day([seen("Pete", IN, 0, 12 * 60, active=True)])["Pete"]
    assert pete["home_seconds"] == 12 * 3600 and pete["away_seconds"] == 0


def test_time_that_has_not_happened_yet_is_not_counted():
    pete = day([seen("Pete", IN, 0, 5)], now=at(6 * 60))["Pete"]
    assert pete["home_seconds"] + pete["away_seconds"] == 6 * 3600


def test_time_before_the_first_sighting_is_left_out_not_counted_as_away():
    pete = day([seen("Pete", IN, 8 * 60, 9 * 60)])["Pete"]  # first seen at 08:00
    assert pete["home_seconds"] == 70 * 60  # an hour seen + the gap
    assert pete["away_seconds"] == (4 * 60 - 70) * 60  # 08:00 to 12:00, minus that


def test_a_cat_never_seen_has_nothing_to_report():
    assert day([])["Pete"] == {"left": 0, "arrived": 0, "home_seconds": 0, "away_seconds": 0}


def test_a_cat_last_seen_the_night_before_is_away_this_morning():
    pete = day([seen("Pete", IN, -300, -60)])["Pete"]  # last seen at 23:00 the night before
    assert pete["home_seconds"] == 0 and pete["away_seconds"] == 12 * 3600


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
