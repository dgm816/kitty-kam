"""Fake but believable sightings so the app runs without Frigate or cameras."""

import random
from datetime import datetime, timedelta

from .models import Sighting, Where
from .store import Store


def seed(store: Store, cats: tuple[str, ...], now: datetime, days: int = 30) -> None:
    """Fill the store with a month of comings and goings, ending in a plausible 'now'.

    Deterministic, so screenshots and tests are repeatable.
    """
    rng = random.Random(42)
    n = 0
    # Local time, so "out at 7 AM" reads as 7 AM on the screen. (Set TZ on the container for yours.)
    now = now.astimezone()

    def add(cat: str, where: Where, at: datetime, active: bool = False) -> None:
        nonlocal n
        n += 1
        store.upsert(Sighting(cat, where, at, active, event_id=f"mock-{n}"))

    for i, cat in enumerate(cats):
        for d in range(days, 0, -1):
            day = (now - timedelta(days=d)).replace(hour=0, minute=0, second=0, microsecond=0)
            weekend = day.weekday() >= 5
            # Out in the morning, back for an afternoon nap, out again in the evening.
            # Weekends start later, the second cat is a little slower, and rainy days
            # (about one in six) skip the evening trip.
            trips = [(9 if weekend else 7, 13 if weekend else 11)]
            if rng.random() > 1 / 6:
                trips.append((16, 19))
            for start_h, end_h in trips:
                out = day + timedelta(hours=start_h + i * 0.5, minutes=rng.randint(0, 75))
                back = day + timedelta(hours=end_h + i * 0.5, minutes=rng.randint(0, 75))
                add(cat, Where.INSIDE, out - timedelta(minutes=2))
                add(cat, Where.OUTSIDE, out)
                add(cat, Where.OUTSIDE, back - timedelta(minutes=1))
                add(cat, Where.INSIDE, back)

    # Right now: the first cat is curled up inside, the others were out recently.
    for i, cat in enumerate(cats):
        if i == 0:
            add(cat, Where.INSIDE, now, active=True)
        else:
            add(cat, Where.OUTSIDE, now - timedelta(minutes=10 + 15 * i))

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
