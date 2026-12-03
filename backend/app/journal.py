"""The cat journal: automatic entries from sightings, plus a daily summary.

Automatic entries are *derived*, not logged as they happen. Every time
sightings change we recompute which arrivals and departures they imply and
reconcile the stored entries. That keeps the journal right when Frigate
corrects itself later (for example naming a cat a few seconds into an event).
"""

from collections.abc import Iterable
from datetime import datetime

from .models import JournalEntry, Sighting, Where

MANUAL_KINDS = ("fed", "treats", "water", "played", "cuddles")
AUTO_KINDS = ("arrived", "left")


def derive(sightings: Iterable[Sighting], cats: Iterable[str]) -> list[tuple[datetime, str, str]]:
    """Arrivals and departures implied by the sightings, as (time, kind, cat).

    A change from one side of the cat house to the other is a transition. The very first
    sighting of a cat just sets the starting side: we don't know it arrived. Cats Frigate
    couldn't identify never produce entries.
    """
    sightings = list(sightings)
    wanted: list[tuple[datetime, str, str]] = []
    for cat in cats:
        mine = sorted(
            (s for s in sightings if s.cat and s.cat.lower() == cat.lower()),
            key=lambda s: (s.started or s.at, s.at),
        )
        side: Where | None = None
        for s in mine:
            if side is not None and s.where is not side:
                kind = "arrived" if s.where is Where.INSIDE else "left"
                wanted.append((s.started or s.at, kind, cat))
            side = s.where
    return sorted(wanted)


def summarize(
    entries: Iterable[JournalEntry],
    cats: Iterable[str],
    start: datetime,
    end: datetime,
    now: datetime,
    before: dict[str, str | None],
) -> dict:
    """Per-cat trips and time outside, plus counts of tapped entries.

    `before` says each cat's last automatic entry before `start`, so a cat that
    left yesterday evening and came back this morning is counted as out from midnight.
    """
    entries = list(entries)
    per_cat = {}
    for cat in cats:
        mine = [e for e in entries if e.cat == cat and e.kind in AUTO_KINDS]
        out_since = start if before.get(cat) == "left" else None
        seconds = 0.0
        for e in mine:
            if e.kind == "left" and out_since is None:
                out_since = e.at
            elif e.kind == "arrived" and out_since is not None:
                seconds += (e.at - out_since).total_seconds()
                out_since = None
        if out_since is not None:
            seconds += max(0.0, (min(end, now) - out_since).total_seconds())
        per_cat[cat] = {
            "left": sum(e.kind == "left" for e in mine),
            "arrived": sum(e.kind == "arrived" for e in mine),
            "out_seconds": round(seconds),
        }

    manual: dict[str, int] = {}
    for e in entries:
        if e.source == "manual":
            manual[e.kind] = manual.get(e.kind, 0) + 1
    return {"cats": per_cat, "manual": manual}
