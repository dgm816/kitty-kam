import os
from dataclasses import dataclass


def _flag(name: str, default: bool = False) -> bool:
    return os.environ.get(name, str(int(default))).lower() in ("1", "true", "yes", "on")


def _csv(name: str, default: str) -> tuple[str, ...]:
    return tuple(p.strip() for p in os.environ.get(name, default).split(",") if p.strip())


@dataclass(frozen=True)
class Settings:
    # Run without Frigate/MQTT, using fake data.
    mock: bool
    frigate_url: str
    frigate_user: str
    frigate_password: str
    frigate_verify_tls: bool
    mqtt_host: str
    mqtt_port: int
    mqtt_user: str
    mqtt_password: str
    mqtt_topic_prefix: str
    # Names of the cats, as Frigate reports them in sub_label.
    cats: tuple[str, ...]
    # Frigate object labels that count as a cat (add "dog" to test with dogs).
    labels: tuple[str, ...]
    # Frigate camera name for each side of the cat house.
    cam_outside: str
    cam_inside: str
    # go2rtc stream to play for each camera; defaults to the camera name. Point these
    # at a lighter H.264 sub-stream if the main stream is too heavy for the kiosk.
    stream_outside: str
    stream_inside: str
    # Login. Auth is off when no password is set. LAN clients (no proxy headers) skip it.
    auth_user: str
    auth_password: str
    lan_nets: tuple[str, ...]
    secret: str  # signs session cookies; generated and stored in the data dir if empty
    data_dir: str
    # Built frontend to serve; skipped if the directory does not exist.
    static_dir: str
    # Build identifier (git short SHA), shown in /api/health so the kiosk can auto-reload.
    version: str

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            mock=_flag("KITTY_MOCK"),
            frigate_url=os.environ.get("FRIGATE_URL", "https://frigate:8971").rstrip("/"),
            frigate_user=os.environ.get("FRIGATE_USER", ""),
            frigate_password=os.environ.get("FRIGATE_PASSWORD", ""),
            frigate_verify_tls=_flag("FRIGATE_VERIFY_TLS", False),
            mqtt_host=os.environ.get("MQTT_HOST", "mqtt"),
            mqtt_port=int(os.environ.get("MQTT_PORT", "1883")),
            mqtt_user=os.environ.get("MQTT_USER", ""),
            mqtt_password=os.environ.get("MQTT_PASSWORD", ""),
            mqtt_topic_prefix=os.environ.get("MQTT_TOPIC_PREFIX", "frigate"),
            cats=_csv("KITTY_CATS", "Pete,Pedro"),
            labels=_csv("KITTY_LABELS", "cat"),
            cam_outside=os.environ.get("KITTY_CAM_OUTSIDE", ""),
            cam_inside=os.environ.get("KITTY_CAM_INSIDE", ""),
            stream_outside=os.environ.get("KITTY_STREAM_OUTSIDE", ""),
            stream_inside=os.environ.get("KITTY_STREAM_INSIDE", ""),
            auth_user=os.environ.get("KITTY_USER", "kitty"),
            auth_password=os.environ.get("KITTY_PASSWORD", ""),
            lan_nets=_csv(
                "KITTY_LAN_NETS", "127.0.0.0/8,::1/128,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16"
            ),
            secret=os.environ.get("KITTY_SECRET", ""),
            data_dir=os.environ.get("KITTY_DATA_DIR", "./data"),
            static_dir=os.environ.get("KITTY_STATIC_DIR", "../frontend/dist"),
            version=os.environ.get("KITTY_VERSION", "dev"),
        )

    def camera_for(self, role: str) -> str | None:
        configured = {"outside": self.cam_outside, "inside": self.cam_inside}.get(role)
        if configured:
            return configured
        # Demo mode works with zero setup: stand-in names, since there is no Frigate to ask.
        return f"mock-{role}" if self.mock and role in ("outside", "inside") else None

    def stream_for(self, role: str) -> str | None:
        override = {"outside": self.stream_outside, "inside": self.stream_inside}.get(role)
        return override or self.camera_for(role)
