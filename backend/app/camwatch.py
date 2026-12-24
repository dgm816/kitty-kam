"""Camera health: is each camera's video actually flowing through Frigate?

Frigate's own stats only show the detect stream's frame rate, and go2rtc can keep a camera
connected while no video comes out (bytes arrive, zero video packets). The live view then
stalls and Frigate discards every recording segment, with nothing in the logs. So once a
minute we read go2rtc's stream list and Frigate's stats and judge each camera by whether
its video packet counters are still climbing.

Per stream: `ok` (video packets grew recently), `no_video` (Frigate or a viewer is using it
but no new video for NO_VIDEO_AFTER), `idle` (nobody is using it, so go2rtc isn't connected:
normal for a live-view-only stream). Per camera, the worst of its streams, or `detect_down`
when Frigate's detect frame rate is 0, `disabled` when the camera is turned off in Frigate,
or `unknown` when Frigate can't be asked. `cameras_ok` is what a monitor alerts on.
"""

import logging
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from .config import Settings
from .frigate import FrigateClient

log = logging.getLogger(__name__)

NO_VIDEO_AFTER = timedelta(minutes=2)
CONFIG_EVERY = timedelta(minutes=10)
FINE = ("ok", "idle", "disabled", "starting")
# Frigate reads go2rtc restreams as rtsp://127.0.0.1:8554/<stream>
RESTREAM = re.compile(r"^rtsp://(?:127\.0\.0\.1|localhost):8554/([^?/]+)")


def video_packets(stream: dict) -> int | None:
    """Video packets go2rtc has received for a stream, or None if it isn't connected."""
    producers = stream.get("producers") or []
    receivers = [
        r
        for p in producers
        for r in p.get("receivers") or []
        if (r.get("codec") or {}).get("codec_type") == "video"
    ]
    if not receivers:
        return None
    return sum(r.get("packets", 0) for r in receivers)


def frigate_streams(camera: dict) -> list[str]:
    """go2rtc streams a Frigate camera reads (its record and detect inputs)."""
    names = []
    for item in (camera.get("ffmpeg") or {}).get("inputs") or []:
        m = RESTREAM.match(item.get("path") or "")
        if m and m.group(1) not in names:
            names.append(m.group(1))
    return names


@dataclass
class _Seen:
    packets: int
    moved_at: datetime  # last time the counter grew (or when we first saw it)


@dataclass
class CameraWatch:
    settings: Settings
    _seen: dict[str, _Seen] = field(default_factory=dict)
    _config: dict | None = None
    _config_at: datetime | None = None
    _report: dict[str, dict] = field(default_factory=dict)
    checked_at: datetime | None = None

    def roles(self) -> dict[str, str]:
        return {
            role: name
            for role in ("outside", "inside")
            if (name := self.settings.camera_for(role)) is not None
        }

    def judge(self, config: dict | None, streams: dict | None, stats: dict | None, now: datetime):
        """Update the report from one sample. None for any input means Frigate didn't answer."""
        self.checked_at = now
        report = {}
        for role, name in self.roles().items():
            if config is None or streams is None or stats is None:
                report[role] = {"name": name, "state": "unknown", "streams": {}, "detect_fps": None}
                continue
            camera = (config.get("cameras") or {}).get(name)
            if camera is None:
                report[role] = {"name": name, "state": "unknown", "streams": {}, "detect_fps": None}
                continue
            used_by_frigate = frigate_streams(camera)
            wanted = list(used_by_frigate)
            live = self.settings.stream_for(role)
            if live and live not in wanted:
                wanted.append(live)
            states = {
                s: self._stream_state(s, streams.get(s), s in used_by_frigate, now) for s in wanted
            }
            fps = ((stats.get("cameras") or {}).get(name) or {}).get("camera_fps")
            if camera.get("enabled") is False:
                state = "disabled"
            elif bad := [v for v in states.values() if v not in FINE]:
                state = bad[0]
            elif fps is not None and fps <= 0:
                state = "detect_down"
            else:
                state = "starting" if "starting" in states.values() else "ok"
            report[role] = {"name": name, "state": state, "streams": states, "detect_fps": fps}
        self._log_changes(report)
        self._report = report

    def _stream_state(
        self, name: str, stream: dict | None, used_by_frigate: bool, now: datetime
    ) -> str:
        packets = video_packets(stream or {})
        consumers = len((stream or {}).get("consumers") or [])
        if packets is None:
            if not (used_by_frigate or consumers):
                self._seen.pop(name, None)
                return "idle"
            # Someone wants it (Frigate always reads its inputs) but go2rtc has no video
            # track: treat it as a counter that never moves, so it fails after the same grace.
            packets = -1
        seen = self._seen.get(name)
        if seen is None:
            self._seen[name] = _Seen(packets, now)
            return "starting"
        if packets != seen.packets:  # grew, or go2rtc reconnected and started counting again
            self._seen[name] = _Seen(packets, now)
            return "ok"
        return "no_video" if now - seen.moved_at >= NO_VIDEO_AFTER else "ok"

    def _log_changes(self, report: dict[str, dict]) -> None:
        for role, info in report.items():
            before = (self._report.get(role) or {}).get("state")
            state = info["state"]
            if before is None or before == state:
                continue
            if state in FINE and before not in FINE:
                log.info("%s camera %s recovered (%s)", role, info["name"], state)
            elif state not in FINE:
                log.warning("%s camera %s: %s %s", role, info["name"], state, info["streams"])

    async def sample(self, frigate: FrigateClient, now: datetime | None = None) -> None:
        now = now or datetime.now(UTC)
        try:
            if (
                self._config is None
                or self._config_at is None
                or now - self._config_at >= CONFIG_EVERY
            ):
                self._config = (await frigate.get("/api/config")).json()
                self._config_at = now
            streams = (await frigate.get("/api/go2rtc/streams")).json()
            stats = (await frigate.get("/api/stats")).json()
        except Exception as exc:
            log.warning("camera check could not reach Frigate: %s", exc)
            self.judge(None, None, None, now)
            return
        self.judge(self._config, streams, stats, now)

    def report(self) -> dict:
        """For /api/status and /admin/stats.json."""
        if self.settings.mock:
            return {"cameras_ok": None, "camera_health": {}, "camera_checked_at": None}
        cameras = self._report
        return {
            "cameras_ok": all(c["state"] in FINE for c in cameras.values()),
            "camera_health": cameras,
            "camera_checked_at": self.checked_at.isoformat() if self.checked_at else None,
        }
