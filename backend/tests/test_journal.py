from datetime import UTC, datetime, timedelta

from app.journal import derive, summarize
from app.models import JournalEntry, Sighting, Where

T0 = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)


def at(minutes: float) -> datetime:
    return T0 + timedelta(minutes=minutes)


def seen(cat, where, minutes, started=None):
    return Sighting(cat, where, at(minutes), False, f"e{minutes}-{cat}", started and at(started))


def test_the_first_sighting_only_sets_the_starting_side():
    assert derive([seen("Pete", Where.INSIDE, 0)], ["Pete"]) == []


def test_changing_sides_creates_departures_and_arrivals():
    sightings = [
        seen("Pete", Where.INSIDE, 0),
        seen("Pete", Where.OUTSIDE, 10),
        seen("Pete", Where.OUTSIDE, 20),  # still outside: nothing new
        seen("Pete", Where.INSIDE, 30),
    ]
    assert derive(sightings, ["Pete"]) == [(at(10), "left", "Pete"), (at(30), "arrived", "Pete")]


def test_arrivals_are_timed_by_when_the_event_started_not_when_it_was_last_seen():
    # Pete walks in at minute 30 and then sleeps in view for hours (last seen at minute 300).
    sightings = [seen("Pete", Where.OUTSIDE, 20), seen("Pete", Where.INSIDE, 300, started=30)]
    assert derive(sightings, ["Pete"]) == [(at(30), "arrived", "Pete")]


def test_cats_are_independent_and_unidentified_cats_are_ignored():
    sightings = [
        seen("Pete", Where.INSIDE, 0),
        seen("Pedro", Where.OUTSIDE, 1),
        seen(None, Where.OUTSIDE, 2),  # some cat we couldn't name
        seen("Pete", Where.OUTSIDE, 5),
    ]
    assert derive(sightings, ["Pete", "Pedro"]) == [(at(5), "left", "Pete")]


def test_names_match_case_insensitively_but_entries_use_the_configured_spelling():
    sightings = [seen("pete", Where.INSIDE, 0), seen("PETE", Where.OUTSIDE, 5)]
    assert derive(sightings, ["Pete"]) == [(at(5), "left", "Pete")]


def entry(minutes, kind, cat="Pete", source="auto", i=[0]):  # noqa: B006
    i[0] += 1
    return JournalEntry(i[0], at(minutes), kind, cat, source)


DAY_START, DAY_END, NOW = at(-60), at(600), at(300)


def summary(entries, before=None):
    return summarize(entries, ["Pete", "Pedro"], DAY_START, DAY_END, NOW, before or {})


def test_summary_counts_trips_and_adds_up_time_outside():
    entries = [
        entry(0, "left"),
        entry(30, "arrived"),  # 30 min out
        entry(100, "left"),
        entry(160, "arrived"),  # 60 min out
    ]
    pete = summary(entries)["cats"]["Pete"]
    assert pete == {"left": 2, "arrived": 2, "out_seconds": 90 * 60}
    assert summary(entries)["cats"]["Pedro"] == {"left": 0, "arrived": 0, "out_seconds": 0}


def test_a_cat_still_outside_counts_up_to_now_not_to_the_end_of_the_day():
    pete = summary([entry(200, "left")])["cats"]["Pete"]
    assert pete["out_seconds"] == (300 - 200) * 60


def test_a_cat_that_left_before_the_day_began_counts_from_the_start_of_the_day():
    pete = summary([entry(0, "arrived")], before={"Pete": "left"})["cats"]["Pete"]
    assert pete["out_seconds"] == 60 * 60  # from DAY_START (-60) to the arrival at 0


def test_tapped_entries_are_counted_by_kind():
    entries = [
        entry(1, "fed", None, "manual"),
        entry(2, "fed", None, "manual"),
        entry(3, "treats", "Pete", "manual"),
    ]
    assert summary(entries)["manual"] == {"fed": 2, "treats": 1}
