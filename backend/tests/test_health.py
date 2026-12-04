from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.store import Store


def make_client(mock: bool = False, static_dir: str = "/nonexistent") -> TestClient:
    settings = Settings(
        mock=mock,
        frigate_url="http://x",
        frigate_user="",
        frigate_password="",
        frigate_verify_tls=False,
        mqtt_host="x",
        mqtt_port=1883,
        mqtt_user="",
        mqtt_password="",
        mqtt_topic_prefix="frigate",
        cats=("Pete", "Pedro"),
        labels=("cat",),
        cam_outside="cam_out",
        cam_inside="cam_in",
        stream_outside="",
        stream_inside="",
        auth_user="kitty",
        auth_password="",
        lan_nets=("10.0.0.0/8",),
        session_idle_days=30,
        session_max_days=365,
        public_url="",
        admin_hosts=(),
        idle_minutes=5,
        dim_level=0.8,
        night_start="21:00",
        night_end="07:00",
        night_dim_level=0.92,
        gap_minutes=10,
        push_contact="https://github.com/example/kitty",
        data_dir=".",
        static_dir=static_dir,
        version="abc123",
    )
    return TestClient(create_app(settings, store=Store(":memory:")))


def test_health_reports_ok_and_mock_flag():
    assert make_client(True).get("/api/health").json() == {
        "status": "ok",
        "mock": True,
        "version": "abc123",
    }
    assert make_client(False).get("/api/health").json()["mock"] is False
