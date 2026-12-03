import difflib
import logging

from .config import Settings
from .frigate import FrigateClient

log = logging.getLogger(__name__)


async def check_cameras(settings: Settings, frigate: FrigateClient | None) -> dict[str, dict]:
    """Compare the configured camera names with the ones Frigate actually has.

    A typo here fails silently otherwise: streams get 403s and sightings are ignored.
    `found` is None when we can't tell (mock mode, Frigate unreachable).
    """
    names: list[str] | None = None
    if frigate is not None:
        try:
            names = await frigate.camera_names()
        except Exception:
            log.warning("could not read the camera list from Frigate")

    report = {}
    for role in ("outside", "inside"):
        name = settings.camera_for(role)
        found = None if names is None or name is None else name in names
        close = difflib.get_close_matches(name or "", names or [], n=1)
        report[role] = {
            "name": name,
            "found": found,
            "did_you_mean": close[0] if found is False and close else None,
        }
    return report


def warn_about_problems(report: dict[str, dict]) -> None:
    for role, info in report.items():
        if info["name"] is None:
            log.warning("no %s camera is configured (set KITTY_CAM_%s)", role, role.upper())
        elif info["found"] is False:
            hint = f", did you mean '{info['did_you_mean']}'?" if info["did_you_mean"] else ""
            log.warning("%s camera '%s' is not a camera in Frigate%s", role, info["name"], hint)
