"""Fake but believable sightings so the app runs without Frigate or cameras."""

import random
from datetime import datetime, timedelta

from .models import Sighting, Where
from .store import Store

IN, OUT = Where.INSIDE, Where.OUTSIDE


def seed(store: Store, cats: tuple[str, ...], now: datetime, days: int = 30) -> None:
    """Fill the store with a month of cats at home, with a plausible 'now'.

    Cats sleep in the cat house, step out, wander off for a few hours, and come back. The
    second cat disappears for two days once. Deterministic, so screenshots and tests are
    repeatable.
    """
    rng = random.Random(42)
    n = 0
    # Local time, so "out at 7 AM" reads as 7 AM on the screen. (Set TZ on the container for yours.)
    now = now.astimezone()

    # The "right now" scene below owns the time after these cutoffs. History that would run into
    # it (say, yesterday evening's sleep when it is just past midnight) is trimmed, or it would
    # contradict the scene: a cat that wandered off an hour ago also asleep in the cat house.
    cutoff = {cat: now - timedelta(hours=2 if i == 0 else 9) for i, cat in enumerate(cats)}

    def add(cat: str, where: Where, start: datetime, end: datetime, active: bool = False) -> None:
        nonlocal n
        n += 1
        store.upsert(Sighting(cat, where, end, active, f"mock-{n}", start))

    def add_history(cat: str, where: Where, start: datetime, end: datetime) -> None:
        if start < cutoff[cat]:
            add(cat, where, start, min(end, cutoff[cat]))

    def watched(cat: str, where: Where, start: float, end: float, midnight: datetime) -> None:
        """A long stretch in view. Frigate breaks it into several events with brief gaps."""
        t = start
        while t < end:
            stop = t + rng.randint(60, 95)
            if stop + 8 >= end:  # the last event runs right up to the end of the stretch
                stop = end
            add_history(
                cat, where, midnight + timedelta(minutes=t), midnight + timedelta(minutes=stop)
            )
            t = stop + rng.randint(2, 7)

    for i, cat in enumerate(cats):
        # Days (counted back from today) this cat is away entirely, if any.
        gone = {days - 18, days - 19} if i == 1 and days > 22 else set()
        for d in range(
            days, -1, -1
        ):  # down to 0: today, up to where the "right now" scene takes over
            if d in gone:
                continue
            midnight = (now - timedelta(days=d)).replace(hour=0, minute=0, second=0, microsecond=0)

            def at(minutes: float, midnight: datetime = midnight) -> datetime:
                return midnight + timedelta(minutes=minutes)

            weekend = midnight.weekday() >= 5
            returning = (d + 1) in gone  # first day back: starts with a glimpse outside
            leaving = (d - 1) in gone  # the evening before: last seen walking out
            wake = 420 + 45 * i + rng.randint(0, 60) + (120 if weekend else 0)

            if returning:
                back = 600 + rng.randint(0, 120)
            else:
                watched(cat, IN, 0, wake, midnight)  # asleep in the cat house
                add_history(cat, OUT, at(wake + 5), at(wake + 7))  # steps out and wanders off
                back = wake + 7 + rng.randint(120, 210)
            add_history(cat, OUT, at(back), at(back + 2))
            settle = back + 4

            if leaving:
                watched(cat, IN, settle, 1077, midnight)
                add_history(cat, OUT, at(1080), at(1082))  # last seen leaving; gone for two days
                continue
            if rng.random() > 1 / 6:  # evening outing (skipped about one day in six)
                leave = 1020 + rng.randint(0, 60)
                watched(cat, IN, settle, leave - 3, midnight)
                add_history(cat, OUT, at(leave), at(leave + 2))
                home = leave + 2 + rng.randint(90, 150)
                add_history(cat, OUT, at(home), at(home + 2))
                watched(cat, IN, home + 4, 1439, midnight)
            else:
                watched(cat, IN, settle, 1439, midnight)

    # Right now: the first cat is asleep in view, the others wandered off a little while ago.
    for i, cat in enumerate(cats):
        if i == 0:
            add(cat, IN, now - timedelta(hours=2), now, active=True)
        else:
            add(cat, IN, now - timedelta(hours=9), now - timedelta(minutes=70))
            add(cat, OUT, now - timedelta(minutes=65), now - timedelta(minutes=62))

    # A few days of tapped entries, so the journal looks lived in.
    for d in range(days, 0, -1):
        day = (now - timedelta(days=d)).replace(hour=0, minute=0, second=0, microsecond=0)
        store.journal_add(day + timedelta(hours=7, minutes=30), "fed", None, "manual")
        store.journal_add(day + timedelta(hours=17, minutes=45), "fed", None, "manual")
        if d % 2:
            store.journal_add(day + timedelta(hours=19, minutes=10), "treats", None, "manual")
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if now - today > timedelta(hours=8):
        store.journal_add(today + timedelta(hours=7, minutes=40), "fed", None, "manual")


_AVATAR_COLOURS = ("#ffb454", "#6fd08c", "#8e99c4", "#e88aa0")


def avatar(cat: str, cats: tuple[str, ...]) -> str:
    """A drawn stand-in for a cat's photo in demo mode: a paw print, one colour per cat."""
    colour = (
        _AVATAR_COLOURS[list(cats).index(cat) % len(_AVATAR_COLOURS)] if cat in cats else "#ffb454"
    )
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">'
        '<rect width="512" height="512" fill="#1d2230"/>'
        f'<g fill="{colour}">'
        '<path d="M256 296c-58 0-108 46-108 98 0 38 32 58 66 54 18-2 28-6 42-6'
        's24 4 42 6c34 4 66-16 66-54 0-52-50-98-108-98z"/>'
        '<ellipse cx="148" cy="258" rx="38" ry="52" transform="rotate(-22 148 258)"/>'
        '<ellipse cx="214" cy="190" rx="40" ry="56" transform="rotate(-8 214 190)"/>'
        '<ellipse cx="298" cy="190" rx="40" ry="56" transform="rotate(8 298 190)"/>'
        '<ellipse cx="364" cy="258" rx="38" ry="52" transform="rotate(22 364 258)"/>'
        "</g></svg>"
    )
