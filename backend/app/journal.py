"""The cat journal: automatic entries from sightings, plus a daily summary.

Automatic entries are *derived*, not logged as they happen. Every time sightings
change (and as time passes) we recompute which departures and returns they imply
and reconcile the stored entries. That keeps the journal right when Frigate
corrects itself later, and lets a departure appear once the grace period has run out.

"left" means a cat is no longer with us (out of sight for longer than the gap); "arrived"
means it is back.
"""

from collections.abc import Iterable
from datetime import datetime

from .models import JournalEntry, Sighting
from .timeline import DEFAULT_RULES, Rules, Stay, covered_seconds, home_seconds, stays

MANUAL_KINDS = ("fed", "treats", "water", "played", "cuddles")
AUTO_KINDS = ("arrived", "left")


def derive(
    sightings: Iterable[Sighting], cats: Iterable[str], now: datetime, rules: Rules = DEFAULT_RULES
) -> list[tuple[datetime, str, str]]:
    """Departures and returns implied by the sightings, as (time, kind, cat).

    Each stay at home ends with a departure, stamped when the away clock starts (the gap
    after the cat was last seen), and the next stay begins with a return. A cat's very first
    stay has no "arrived": we don't know when it got here.
    """
    sightings = list(sightings)
    wanted: list[tuple[datetime, str, str]] = []
    for cat in cats:
        cat_stays = stays(sightings, cat, now, rules)
        for i, stay in enumerate(cat_stays):
            if stay.left_at is not None:
                wanted.append((stay.left_at, "left", cat))
            if i + 1 < len(cat_stays):
                wanted.append((cat_stays[i + 1].start, "arrived", cat))
    return sorted(wanted)


def summarize(
    entries: Iterable[JournalEntry],
    cat_stays: dict[str, list[Stay]],
    known_from: dict[str, datetime | None],
    cats: Iterable[str],
    start: datetime,
    end: datetime,
    now: datetime,
) -> dict:
    """Per-cat time with us and away, plus counts of tapped entries, for [start, end).

    Time before we first saw a cat, and time that hasn't happened yet, is left out of both.
    """
    entries = list(entries)
    per_cat = {}
    for cat in cats:
        home = home_seconds(cat_stays.get(cat, []), start, min(end, now))
        covered = covered_seconds(known_from.get(cat), start, end, now)
        mine = [e for e in entries if e.cat == cat and e.kind in AUTO_KINDS]
        per_cat[cat] = {
            "left": sum(e.kind == "left" for e in mine),
            "arrived": sum(e.kind == "arrived" for e in mine),
            "home_seconds": round(home),
            "away_seconds": round(max(0.0, covered - home)),
        }

    manual: dict[str, int] = {}
    for e in entries:
        if e.source == "manual":
            manual[e.kind] = manual.get(e.kind, 0) + 1
    return {"cats": per_cat, "manual": manual}
