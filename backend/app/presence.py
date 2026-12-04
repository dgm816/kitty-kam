"""Where is each cat right now? Built on the home stays in timeline.py.

HERE     in view on either camera right now
RESTING  out of view, but last seen in the cat house: most likely napping
NEARBY   just out of view outside; still counted as home for a few minutes
AWAY     gone: last seen outside and not seen since
UNKNOWN  never seen
"""

from collections.abc import Iterable
from datetime import datetime

from .models import Presence, Sighting, State, Where
from .timeline import DEFAULT_RULES, Rules, stays


def presence_for(
    cat: str, sightings: Iterable[Sighting], now: datetime, rules: Rules = DEFAULT_RULES
) -> Presence:
    mine = [s for s in sightings if s.cat and s.cat.lower() == cat.lower()]
    cat_stays = stays(mine, cat, now, rules)
    if not cat_stays:
        return Presence(cat, State.UNKNOWN, None, None, None)

    last = cat_stays[-1]
    if not last.ongoing:
        return Presence(cat, State.AWAY, last.left_at, last.last_seen, last.last_side)
    if now - last.last_seen <= rules.here_window:
        state = State.HERE
    elif last.last_side is Where.INSIDE:
        state = State.RESTING
    else:
        state = State.NEARBY
    return Presence(cat, state, last.start, last.last_seen, last.last_side)


def presence_all(
    cats: Iterable[str], sightings: Iterable[Sighting], now: datetime, rules: Rules = DEFAULT_RULES
) -> list[Presence]:
    sightings = list(sightings)
    return [presence_for(c, sightings, now, rules) for c in cats]
