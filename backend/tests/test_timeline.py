from datetime import UTC, datetime, timedelta

from app.models import Sighting, Where
from app.timeline import Rules, covered_seconds, home_seconds, stays

T0 = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
RULES = Rules()  # 10 min outside grace, 24 h nap limit


def at(minutes: float) -> datetime:
    return T0 + timedelta(minutes=minutes)


def seen(cat, where, start, end=None, active=False):
    """A sighting from minute `start` to minute `end` (default: a 1-minute glimpse)."""
    end = start + 1 if end is None else end
    return Sighting(cat, where, at(end), active, f"{cat}-{where}-{start}", at(start))


IN, OUT = Where.INSIDE, Where.OUTSIDE


def test_no_sightings_means_no_stays():
    assert stays([], "Pete", at(0), RULES) == []


def test_a_cat_last_seen_inside_is_credited_as_home_while_it_might_be_napping():
    [stay] = stays(
        [seen("Pete", IN, 0, 60)], "Pete", at(600), RULES
    )  # 9 h later, still no sighting
    assert stay.ongoing and stay.end == at(600) and stay.last_seen == at(60)
    assert stay.seen_seconds == 3600  # only the hour we actually watched


def test_the_nap_credit_runs_out_and_the_cat_is_then_away():
    [stay] = stays([seen("Pete", IN, 0, 60)], "Pete", at(60 + 25 * 60), RULES)
    assert not stay.ongoing
    assert stay.end == at(60) + timedelta(hours=24)
    assert stay.left_at == stay.end  # we only know we lost track then, not when it left


def test_a_cat_last_seen_outside_gets_a_short_grace_then_is_away_from_when_it_was_last_seen():
    sightings = [seen("Pete", OUT, 0, 5)]
    [still_here] = stays(sightings, "Pete", at(14), RULES)
    assert still_here.ongoing  # 9 minutes after it walked out of view: within grace
    [gone] = stays(sightings, "Pete", at(60), RULES)
    assert not gone.ongoing
    assert gone.left_at == at(5)  # it left when we last saw it, not 10 minutes later
    assert gone.end == at(15)  # ...but the grace minutes still count as home


def test_a_long_gap_after_an_inside_sighting_does_not_split_the_stay():
    # Ten hours of sleep out of view between two inside sightings is one stay.
    result = stays([seen("Pete", IN, 0, 60), seen("Pete", IN, 600, 660)], "Pete", at(700), RULES)
    assert len(result) == 1 and result[0].seen_seconds == 7200


def test_a_gap_longer_than_the_nap_limit_splits_the_stay():
    sightings = [seen("Pete", IN, 0, 60), seen("Pete", IN, 60 + 26 * 60, 60 + 27 * 60)]
    result = stays(sightings, "Pete", at(60 + 28 * 60), RULES)
    assert [s.ongoing for s in result] == [False, True]


def test_a_gap_after_an_outside_sighting_beyond_the_grace_splits_the_stay():
    result = stays([seen("Pete", OUT, 0, 5), seen("Pete", IN, 30, 60)], "Pete", at(70), RULES)
    assert len(result) == 2
    assert result[0].left_at == at(5) and result[1].start == at(30)


def test_walking_in_through_the_door_within_the_grace_is_one_stay():
    result = stays([seen("Pete", OUT, 0, 5), seen("Pete", IN, 10, 60)], "Pete", at(70), RULES)
    assert len(result) == 1


def test_a_typical_day_sleeps_wanders_off_and_comes_back():
    sightings = [
        seen("Pete", IN, 0, 300),  # asleep in view
        seen("Pete", OUT, 310, 312),  # steps out and leaves
        seen("Pete", OUT, 600, 602),  # back, seen outside
        seen("Pete", IN, 605, 700),  # and settles in
    ]
    first, second = stays(sightings, "Pete", at(710), RULES)
    assert (first.start, first.left_at) == (at(0), at(312))
    assert second.start == at(600) and second.ongoing


def test_both_cameras_seeing_the_cat_at_once_is_one_unbroken_view():
    result = stays([seen("Pete", IN, 0, 100), seen("Pete", OUT, 50, 60)], "Pete", at(110), RULES)
    assert len(result) == 1
    assert result[0].last_side is IN  # it was last seen inside, so a nap is the likely story
    assert result[0].seen_seconds == 6000


def test_when_both_cameras_end_together_the_cat_is_treated_as_inside():
    [stay] = stays([seen("Pete", OUT, 0, 10), seen("Pete", IN, 5, 10)], "Pete", at(120), RULES)
    assert stay.last_side is IN and stay.ongoing


def test_a_cat_frigate_is_still_tracking_is_here_right_now():
    [stay] = stays([seen("Pete", IN, 0, 5, active=True)], "Pete", at(500), RULES)
    assert stay.ongoing and stay.last_seen == at(500)
    assert stay.seen_seconds == 500 * 60


def test_a_sleeper_who_keeps_blocking_the_camera_stays_one_stay():
    # Short sightings with 40-minute holes where the cat pressed against the lens.
    sightings = [seen("Pete", IN, m, m + 20) for m in range(0, 600, 60)]
    result = stays(sightings, "Pete", at(620), RULES)
    assert len(result) == 1 and result[0].seen_seconds == 10 * 20 * 60


def test_a_multi_day_absence_is_a_gap_between_two_stays():
    back = 3 * 24 * 60
    sightings = [seen("Pete", OUT, 0, 5), seen("Pete", OUT, back, back + 5)]
    first, second = stays(sightings, "Pete", at(back + 8), RULES)  # 3 minutes after it reappeared
    assert first.left_at == at(5)
    assert second.start - first.left_at == timedelta(days=3) - timedelta(minutes=5)  # the time away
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
    [stay] = stays([seen("Pete", IN, 0, 100)], "Pete", at(100), Rules(nap_limit=timedelta(0)))
    assert home_seconds([stay], at(50), at(200)) == 50 * 60
    assert home_seconds([stay], at(-100), at(10)) == 10 * 60
    assert home_seconds([stay], at(500), at(600)) == 0


def test_time_before_the_first_sighting_is_unknown_not_away():
    now = at(24 * 60)
    assert covered_seconds(None, at(0), now, now) == 0
    assert covered_seconds(at(600), at(0), at(1440), now) == 14 * 3600  # from first sighting to now
    assert covered_seconds(at(0), at(0), at(2880), now) == 24 * 3600  # never beyond now
    assert covered_seconds(at(5000), at(0), at(1440), now) == 0
