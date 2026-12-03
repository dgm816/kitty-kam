from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def make_client(mock: bool = False, static_dir: str = "/nonexistent") -> TestClient:
    settings = Settings(
        mock=mock,
        frigate_url="http://x",
        frigate_user="",
        frigate_password="",
        frigate_verify_tls=False,
        mqtt_host="x",
        mqtt_port=1883,
        cats=("Pete", "Pedro"),
        labels=("cat",),
        cam_outside="cam_out",
        cam_inside="cam_in",
        data_dir=".",
        static_dir=static_dir,
        version="abc123",
    )
    return TestClient(create_app(settings))


def test_health_reports_ok_and_mock_flag():
    assert make_client(True).get("/api/health").json() == {
        "status": "ok",
        "mock": True,
        "version": "abc123",
    }
    assert make_client(False).get("/api/health").json()["mock"] is False
