"""When was each cat with us? Turns sightings into home stays.

The rule is deliberately simple. A cat is HERE while a camera can see it, and for `gap` after
it was last seen, so wandering in and out of view for less than that never breaks a stay.
After the gap with no sighting it is AWAY, and away time accrues until it is seen again.

A *stay* is one unbroken stretch at home; between stays the cat was away. Both cameras count
the same: seen inside or outside is "here".

This knows nothing about naps or doors on purpose. If a cat that curls up out of view or
presses against the lens gets counted away, that shows up as departures whose last sighting
was inside (a cat can't leave through the inside camera); see `Stay.last_side`.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta

from .models import Sighting, Where


@dataclass(frozen=True)
class Rules:
    # How long a cat can be out of view and still count as here.
    gap: timedelta = timedelta(minutes=10)
    # A sighting that ended this recently still counts as "in view right now".
    here_window: timedelta = timedelta(minutes=2)


DEFAULT_RULES = Rules()


@dataclass(frozen=True)
class Stay:
    cat: str
    start: datetime
    end: datetime  # last seen + gap; "now" while ongoing
    left_at: datetime | None  # when the away clock started; None while the stay is ongoing
    last_seen: datetime
    last_side: Where  # where it was last seen: a departure after "inside" is suspect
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
        end = last.end + rules.gap
        if end >= now:
            result.append(Stay(cat, first.start, now, None, last.end, last.side, seen))
        else:
            result.append(Stay(cat, first.start, end, end, last.end, last.side, seen))

    first = last = chunks[0]
    seen = (first.end - first.start).total_seconds()
    for chunk in chunks[1:]:
        if chunk.start - last.end <= rules.gap:
            seen += (chunk.end - chunk.start).total_seconds()  # back within the gap: same stay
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
