from datetime import UTC, datetime, timedelta

import pytest

from app.models import Sighting, Where
from app.timeline import Rules, covered_seconds, home_seconds, stays

T0 = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
RULES = Rules()  # a 10 minute gap
IN, OUT = Where.INSIDE, Where.OUTSIDE


def at(minutes: float) -> datetime:
    return T0 + timedelta(minutes=minutes)


def seen(cat, where, start, end=None, active=False):
    """A sighting from minute `start` to minute `end` (default: a 1-minute glimpse)."""
    end = start + 1 if end is None else end
    return Sighting(cat, where, at(end), active, f"{cat}-{where}-{start}", at(start))


def test_no_sightings_means_no_stays():
    assert stays([], "Pete", at(0), RULES) == []


def test_a_cat_in_view_right_now_is_here_for_as_long_as_it_is_tracked():
    [stay] = stays([seen("Pete", IN, 0, 5, active=True)], "Pete", at(500), RULES)
    assert stay.ongoing and stay.last_seen == at(500)
    assert stay.seen_seconds == 500 * 60


def test_out_of_view_it_still_counts_as_here_for_the_gap_and_then_it_is_away():
    sightings = [seen("Pete", OUT, 0, 5)]
    [still_here] = stays(sightings, "Pete", at(14), RULES)
    assert still_here.ongoing  # nine minutes out of view
    [gone] = stays(sightings, "Pete", at(60), RULES)
    assert not gone.ongoing
    assert gone.end == at(15)  # last seen + 10 minutes
    assert gone.left_at == at(15)  # the away clock starts there
    assert gone.last_seen == at(5)


def test_wandering_in_and_out_of_view_for_less_than_the_gap_all_counts_as_here():
    # Seen, gone 7 minutes, seen, gone 7 minutes, seen: the cat never really left.
    sightings = [seen("Pete", OUT, 0, 5), seen("Pete", IN, 12, 15), seen("Pete", OUT, 22, 30)]
    [stay] = stays(sightings, "Pete", at(35), RULES)
    assert stay.seen_seconds == (5 + 3 + 8) * 60  # what we actually watched
    assert home_seconds([stay], at(0), at(35)) == 35 * 60  # but all of it counts as here


def test_a_gap_of_exactly_the_limit_still_counts_a_hair_over_does_not():
    just_inside = stays([seen("Pete", IN, 0, 5), seen("Pete", IN, 15, 20)], "Pete", at(21), RULES)
    assert len(just_inside) == 1
    over = [
        seen("Pete", IN, 0, 5),
        Sighting("Pete", IN, at(20), False, "x", at(15) + timedelta(seconds=1)),
    ]
    assert len(stays(over, "Pete", at(21), RULES)) == 2


def test_after_the_gap_away_time_starts_so_a_short_trip_gets_no_extra_credit():
    sightings = [seen("Pete", IN, 0, 5), seen("Pete", IN, 16, 20)]  # 11 minutes unseen
    first, second = stays(sightings, "Pete", at(21), RULES)
    assert first.left_at == at(15) and second.start == at(16)  # one minute counted away


def test_a_cat_that_wanders_through_once_and_leaves_for_hours_earns_one_gap_of_credit():
    [stay] = stays([seen("Pete", OUT, 0, 3)], "Pete", at(600), RULES)
    assert stay.seen_seconds == 3 * 60
    assert home_seconds([stay], at(0), at(600)) == 13 * 60  # 3 minutes seen + the 10 minute gap


@pytest.mark.parametrize("where", [IN, OUT])
def test_inside_and_outside_are_treated_the_same(where):
    [stay] = stays([seen("Pete", where, 0, 5)], "Pete", at(600), RULES)
    assert stay.end == at(15) and stay.left_at == at(15)


def test_a_departure_remembers_where_the_cat_was_last_seen_so_a_nap_is_detectable():
    # A cat can't leave through the inside camera: this one most likely curled up out of view.
    [stay] = stays([seen("Pete", IN, 0, 60)], "Pete", at(600), RULES)
    assert stay.left_at == at(70) and stay.last_side is IN


def test_a_longer_gap_setting_keeps_a_cat_here_longer():
    patient = Rules(gap=timedelta(minutes=45))
    [stay] = stays([seen("Pete", IN, 0, 5), seen("Pete", IN, 40, 45)], "Pete", at(46), patient)
    assert (
        stay.seen_seconds == 10 * 60
        and len(stays([seen("Pete", IN, 0, 5), seen("Pete", IN, 40, 45)], "Pete", at(46), RULES))
        == 2
    )


def test_both_cameras_seeing_the_cat_at_once_is_one_unbroken_view():
    result = stays([seen("Pete", IN, 0, 100), seen("Pete", OUT, 50, 60)], "Pete", at(110), RULES)
    assert len(result) == 1 and result[0].seen_seconds == 6000
    assert result[0].last_side is IN  # it was last seen on the inside camera


def test_when_both_cameras_end_together_the_last_side_is_inside():
    [stay] = stays([seen("Pete", OUT, 0, 10), seen("Pete", IN, 5, 10)], "Pete", at(120), RULES)
    assert stay.last_side is IN


def test_a_typical_day_comes_and_goes():
    sightings = [
        seen("Pete", IN, 0, 300),  # asleep in view
        seen("Pete", OUT, 310, 312),  # steps out and leaves
        seen("Pete", OUT, 600, 602),  # back, seen outside
        seen("Pete", IN, 605, 700),  # and settles in
    ]
    first, second = stays(sightings, "Pete", at(710), RULES)
    assert (first.start, first.left_at) == (at(0), at(322))
    assert second.start == at(600) and second.ongoing


def test_a_multi_day_absence_is_a_long_gap_between_two_stays():
    back = 3 * 24 * 60
    sightings = [seen("Pete", OUT, 0, 5), seen("Pete", OUT, back, back + 5)]
    first, second = stays(sightings, "Pete", at(back + 8), RULES)
    assert first.left_at == at(15)
    assert second.start - first.left_at == timedelta(days=3) - timedelta(
        minutes=15
    )  # the time away
    assert second.ongoing


def test_other_cats_unnamed_cats_and_future_sightings_are_ignored_and_names_ignore_case():
    sightings = [
        seen("Pedro", IN, 0, 60),
        seen(None, IN, 0, 60),
        seen("pete", IN, 10, 20),
        seen("Pete", IN, 500, 600),  # in the future relative to now
    ]
    [stay] = stays(sightings, "PETE", at(30), RULES)
    assert stay.start == at(10) and stay.seen_seconds == 600


def test_a_sighting_without_a_start_time_uses_its_last_seen_time():
    s = Sighting("Pete", IN, at(10), False, "e1", None)
    [stay] = stays([s], "Pete", at(20), RULES)
    assert stay.start == at(10)


def test_home_seconds_counts_only_the_part_inside_the_window():
    [stay] = stays([seen("Pete", IN, 0, 90)], "Pete", at(500), RULES)  # here from 0 to 100
    assert home_seconds([stay], at(50), at(200)) == 50 * 60
    assert home_seconds([stay], at(-100), at(10)) == 10 * 60
    assert home_seconds([stay], at(500), at(600)) == 0


def test_time_before_the_first_sighting_is_unknown_not_away():
    now = at(24 * 60)
    assert covered_seconds(None, at(0), now, now) == 0
    assert covered_seconds(at(600), at(0), at(1440), now) == 14 * 3600  # from first sighting to now
    assert covered_seconds(at(0), at(0), at(2880), now) == 24 * 3600  # never beyond now
    assert covered_seconds(at(5000), at(0), at(1440), now) == 0
