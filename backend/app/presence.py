"""Best-guess presence for each cat, fused from both cameras.

Rules, kept simple on purpose:
- The most recent identified sighting decides the state: seen inside means
  inside, seen outside means outside.
- Confidence starts high and decays with the time since that sighting. An
  active sighting (Frigate is still tracking the cat) counts as "now".
- Once confidence falls below `MIN_CONFIDENCE` the state becomes UNKNOWN,
  but last-seen info is kept so the UI can say "last seen outside, 6h ago".
- Unidentified cats (no name) never change anyone's state.
"""

from collections.abc import Iterable
from datetime import datetime, timedelta

from .models import Presence, Sighting, State, Where

MIN_CONFIDENCE = 0.3

# Confidence after a fresh sighting, and how long until it has halved.
# Inside is stickier: a cat curled up in the box may go unseen for hours,
# while a cat seen outside has probably moved on.
_PROFILE = {
    Where.INSIDE: (0.95, timedelta(hours=6)),
    Where.OUTSIDE: (0.8, timedelta(hours=1)),
}


def _confidence(s: Sighting, now: datetime) -> float:
    base, half_life = _PROFILE[s.where]
    age = timedelta(0) if s.active else max(now - s.at, timedelta(0))
    return base * 0.5 ** (age / half_life)


def presence_for(cat: str, sightings: Iterable[Sighting], now: datetime) -> Presence:
    mine = [s for s in sightings if s.cat and s.cat.lower() == cat.lower() and s.at <= now]
    if not mine:
        return Presence(cat, State.UNKNOWN, 0.0, None, None)

    latest = max(mine, key=lambda s: (s.at, s.active))
    confidence = _confidence(latest, now)
    state = State(latest.where.value) if confidence >= MIN_CONFIDENCE else State.UNKNOWN
    return Presence(cat, state, round(confidence, 3), latest.at, latest.where)


def presence_all(
    cats: Iterable[str], sightings: Iterable[Sighting], now: datetime
) -> list[Presence]:
    sightings = list(sightings)
    return [presence_for(c, sightings, now) for c in cats]
