"""When was each cat with us? Turns sightings into home stays.

A cat is HOME when we can see it on either camera. We can't always see it, though:
a sleeping cat may curl up behind the box or press against the lens. So the gaps
between sightings are decided by where the cat was last seen:

- Last seen INSIDE the cat house: it can only leave through the door, and the outside
  camera watches that. No sighting since means it is most likely napping out of view, so
  the gap counts as home, up to `nap_limit` (after that we've lost track).
- Last seen OUTSIDE: it has probably wandered off. We allow a short `outside_grace`
  (out of frame, but still around), then it is AWAY, from the moment we last saw it.

A *stay* is one unbroken stretch at home. Between stays the cat was away.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta

from .models import Sighting, Where


@dataclass(frozen=True)
class Rules:
    outside_grace: timedelta = timedelta(minutes=10)
    nap_limit: timedelta = timedelta(hours=24)
    # A sighting that ended this recently still counts as "here, in view right now".
    here_window: timedelta = timedelta(minutes=2)

    def credit(self, last_side: Where) -> timedelta:
        return self.nap_limit if last_side is Where.INSIDE else self.outside_grace


DEFAULT_RULES = Rules()


@dataclass(frozen=True)
class Stay:
    cat: str
    start: datetime
    end: datetime  # includes any credited time at the end; "now" while ongoing
    left_at: datetime | None  # when the cat left; None while the stay is ongoing
    last_seen: datetime
    last_side: Where
    seen_seconds: float  # the part of the stay we actually watched

    @property
    def ongoing(self) -> bool:
        return self.left_at is None


@dataclass
class _Chunk:
    start: datetime
    end: datetime
    side: Where  # where the cat was when this chunk ended


def _chunks(sightings: Iterable[Sighting], cat: str, now: datetime) -> list[_Chunk]:
    """Merge a cat's sightings into stretches during which we could see it."""
    spans = []
    for s in sightings:
        if not s.cat or s.cat.lower() != cat.lower():
            continue
        start = s.started or s.at
        if start > now or s.at > now:
            continue
        end = now if s.active else s.at  # a cat Frigate is still tracking is here right now
        spans.append((start, max(end, start), s.where))
    spans.sort(key=lambda span: span[0])

    chunks: list[_Chunk] = []
    for start, end, side in spans:
        if chunks and start <= chunks[-1].end:
            last = chunks[-1]
            # The side that matters is where the cat was when it was last seen.
            if end > last.end or (end == last.end and side is Where.INSIDE):
                last.side = side
            last.end = max(last.end, end)
        else:
            chunks.append(_Chunk(start, end, side))
    return chunks


def stays(
    sightings: Iterable[Sighting], cat: str, now: datetime, rules: Rules = DEFAULT_RULES
) -> list[Stay]:
    """The cat's stays at home, oldest first. The last one is ongoing if it is still home."""
    chunks = _chunks(sightings, cat, now)
    if not chunks:
        return []

    result: list[Stay] = []

    def close(first: _Chunk, last: _Chunk, seen: float) -> None:
        credit = rules.credit(last.side)
        end = last.end + credit
        if end >= now:
            result.append(Stay(cat, first.start, now, None, last.end, last.side, seen))
            return
        # An outside exit happened when we last saw it; an inside one only when we gave up.
        left_at = last.end if last.side is Where.OUTSIDE else end
        result.append(Stay(cat, first.start, end, left_at, last.end, last.side, seen))

    first = last = chunks[0]
    seen = (first.end - first.start).total_seconds()
    for chunk in chunks[1:]:
        if chunk.start - last.end <= rules.credit(last.side):
            seen += (chunk.end - chunk.start).total_seconds()  # the gap is covered: same stay
        else:
            close(first, last, seen)
            first, seen = chunk, (chunk.end - chunk.start).total_seconds()
        last = chunk
    close(first, last, seen)
    return result


def overlap_seconds(
    start: datetime, end: datetime, window_start: datetime, window_end: datetime
) -> float:
    return max(0.0, (min(end, window_end) - max(start, window_start)).total_seconds())


def home_seconds(cat_stays: Iterable[Stay], start: datetime, end: datetime) -> float:
    """Time at home inside [start, end)."""
    return sum(overlap_seconds(s.start, s.end, start, end) for s in cat_stays)


def covered_seconds(
    known_from: datetime | None, start: datetime, end: datetime, now: datetime
) -> float:
    """How much of [start, end) we can speak about: after the first sighting, up to now.

    Time before we ever saw a cat is neither home nor away; it is unknown.
    """
    if known_from is None:
        return 0.0
    return overlap_seconds(known_from, now, start, end)
