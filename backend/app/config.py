import os
from dataclasses import dataclass


def _flag(name: str, default: bool = False) -> bool:
    return os.environ.get(name, str(int(default))).lower() in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class Settings:
    # Run without Frigate/MQTT, using fake data.
    mock: bool
    frigate_url: str
    mqtt_host: str
    mqtt_port: int
    data_dir: str
    # Built frontend to serve; skipped if the directory does not exist.
    static_dir: str
    # Build identifier (git short SHA), shown in /api/health so the kiosk can auto-reload.
    version: str

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            mock=_flag("KITTY_MOCK"),
            frigate_url=os.environ.get("FRIGATE_URL", "http://frigate:5000"),
            mqtt_host=os.environ.get("MQTT_HOST", "mqtt"),
            mqtt_port=int(os.environ.get("MQTT_PORT", "1883")),
            data_dir=os.environ.get("KITTY_DATA_DIR", "./data"),
            static_dir=os.environ.get("KITTY_STATIC_DIR", "../frontend/dist"),
            version=os.environ.get("KITTY_VERSION", "dev"),
        )
