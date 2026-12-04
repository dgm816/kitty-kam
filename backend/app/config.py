import os
from dataclasses import dataclass
from datetime import timedelta

from .timeline import Rules


def _flag(name: str, default: bool = False) -> bool:
    return os.environ.get(name, str(int(default))).lower() in ("1", "true", "yes", "on")


def _number(name: str, default: float, low: float, high: float) -> float:
    raw = os.environ.get(name, str(default))
    try:
        value = float(raw)
    except ValueError:
        raise ValueError(f"{name} must be a number, got {raw!r}") from None
    if not low <= value <= high:
        raise ValueError(f"{name} must be between {low} and {high}, got {value}")
    return value


def _hhmm(name: str, default: str) -> str:
    raw = os.environ.get(name, default).strip()
    try:
        hours, minutes = raw.split(":")
        if not (0 <= int(hours) <= 23 and 0 <= int(minutes) <= 59):
            raise ValueError
    except ValueError:
        raise ValueError(f"{name} must look like 21:30, got {raw!r}") from None
    return raw


def _contact(name: str, default: str) -> str:
    raw = os.environ.get(name, default).strip()
    if not raw.startswith(("mailto:", "https://")):
        raise ValueError(f"{name} must start with mailto: or https://, got {raw!r}")
    return raw


def _public_url(name: str) -> str:
    raw = os.environ.get(name, "").strip().rstrip("/")
    if raw and not raw.startswith(("https://", "http://")):
        raise ValueError(f"{name} must start with https:// (or http://), got {raw!r}")
    return raw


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
    # Sessions: a device stays signed in while it keeps being used, up to a hard cap.
    session_idle_days: float
    session_max_days: float
    # The address people reach the app at from outside, e.g. https://kitty-kam.example.com.
    # Used to build sign-in links and QR codes, which must work from any phone.
    public_url: str
    # Extra host names the admin page may be opened by (it always allows IP addresses and
    # plain names like tower). Protects it from DNS-rebinding tricks.
    admin_hosts: tuple[str, ...]
    # Ambient mode: dim the screen after this many idle minutes (0 turns it off).
    idle_minutes: float
    dim_level: float  # 0..1, how dark the overlay gets
    night_start: str  # HH:MM; between night_start and night_end it dims further
    night_end: str
    night_dim_level: float
    # Home/away rule (see timeline.py): how long a cat out of view still counts as here.
    gap_minutes: float
    # Who push services can contact about this sender (a mailto: or https: URL). Not personal data.
    push_contact: str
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
            session_idle_days=_number("KITTY_SESSION_IDLE_DAYS", 30, low=0.01, high=3650),
            session_max_days=_number("KITTY_SESSION_MAX_DAYS", 365, low=0.01, high=3650),
            public_url=_public_url("KITTY_PUBLIC_URL"),
            admin_hosts=_csv("KITTY_ADMIN_HOSTS", ""),
            idle_minutes=_number("KITTY_IDLE_MINUTES", 5, low=0, high=24 * 60),
            dim_level=_number("KITTY_DIM_LEVEL", 0.8, low=0, high=1),
            night_start=_hhmm("KITTY_NIGHT_START", "21:00"),
            night_end=_hhmm("KITTY_NIGHT_END", "07:00"),
            night_dim_level=_number("KITTY_NIGHT_DIM_LEVEL", 0.92, low=0, high=1),
            gap_minutes=_number("KITTY_GAP_MINUTES", 10, low=0, high=24 * 60),
            push_contact=_contact("KITTY_PUSH_CONTACT", "https://github.com/dgm816/kitty-kam"),
            data_dir=os.environ.get("KITTY_DATA_DIR", "./data"),
            static_dir=os.environ.get("KITTY_STATIC_DIR", "../frontend/dist"),
            version=os.environ.get("KITTY_VERSION", "dev"),
        )

    def rules(self) -> Rules:
        return Rules(gap=timedelta(minutes=self.gap_minutes))

    def camera_for(self, role: str) -> str | None:
        configured = {"outside": self.cam_outside, "inside": self.cam_inside}.get(role)
        if configured:
            return configured
        # Demo mode works with zero setup: stand-in names, since there is no Frigate to ask.
        return f"mock-{role}" if self.mock and role in ("outside", "inside") else None

    def stream_for(self, role: str) -> str | None:
        override = {"outside": self.stream_outside, "inside": self.stream_inside}.get(role)
        return override or self.camera_for(role)
