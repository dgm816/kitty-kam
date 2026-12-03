"""Turn Frigate events into Sightings.

Handles both shapes Frigate produces:
- REST (`/api/events`): `sub_label` is a string, `end_time` is null while tracked.
- MQTT (`frigate/events`, the `after` object): `sub_label` may be `[name, score]`,
  and `frame_time` is the last frame processed.
"""

from datetime import UTC, datetime
from typing import Any

from .config import Settings
from .models import Sighting, Where


def _sub_label(raw: Any) -> str | None:
    if isinstance(raw, (list, tuple)):
        raw = raw[0] if raw else None
    return raw if isinstance(raw, str) and raw else None


def _where(camera: str, settings: Settings) -> Where | None:
    if camera and camera == settings.cam_outside:
        return Where.OUTSIDE
    if camera and camera == settings.cam_inside:
        return Where.INSIDE
    return None


def _to_dt(ts: float) -> datetime:
    return datetime.fromtimestamp(ts, tz=UTC)


def normalize_event(event: dict, settings: Settings) -> Sighting | None:
    """Return a Sighting, or None if the event is not about a cat on our cameras."""
    if event.get("label") not in settings.labels:
        return None
    if event.get("false_positive"):
        return None
    where = _where(event.get("camera", ""), settings)
    if where is None:
        return None

    ended = event.get("end_time")
    last = ended or event.get("frame_time") or event.get("start_time")
    if last is None:
        return None

    # Only a configured cat name counts as identified; anything else is "a cat".
    known = {c.lower(): c for c in settings.cats}
    cat = known.get((_sub_label(event.get("sub_label")) or "").lower())

    return Sighting(
        cat=cat,
        where=where,
        at=_to_dt(last),
        active=ended is None,
        event_id=event.get("id"),
        started=_to_dt(event["start_time"]) if event.get("start_time") else None,
    )
