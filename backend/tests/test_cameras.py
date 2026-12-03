import json
from dataclasses import replace

import httpx
from fastapi.testclient import TestClient

from app.cameras import check_cameras
from app.frigate import FrigateClient
from app.main import create_app
from app.store import Store
from tests.test_health import make_client


def frigate_with(cameras: list[str], settings) -> FrigateClient:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/login":
            return httpx.Response(200)
        return httpx.Response(200, content=json.dumps({"cameras": {c: {} for c in cameras}}))

    return FrigateClient(settings, transport=httpx.MockTransport(handler))


async def test_finds_configured_cameras():
    settings = make_client().app.state.settings  # cam_out / cam_in
    report = await check_cameras(settings, frigate_with(["cam_out", "cam_in", "other"], settings))
    assert report["outside"] == {"name": "cam_out", "found": True, "did_you_mean": None}
    assert report["inside"]["found"] is True


async def test_typo_is_reported_with_a_suggestion():
    settings = replace(make_client().app.state.settings, cam_inside="test_cam_-_ankee_i91by")
    real = ["cam_out", "test_cam_-_ankke_i91by"]
    report = await check_cameras(settings, frigate_with(real, settings))
    assert report["inside"]["found"] is False
    assert report["inside"]["did_you_mean"] == "test_cam_-_ankke_i91by"


async def test_unknown_when_frigate_or_config_is_missing():
    settings = replace(make_client().app.state.settings, cam_outside="")
    report = await check_cameras(settings, None)
    assert report["inside"]["found"] is None
    assert report["outside"]["name"] is None


def test_status_endpoint_includes_the_camera_report():
    settings = make_client().app.state.settings
    frigate = frigate_with(["cam_out"], settings)  # cam_in is missing
    client = TestClient(create_app(settings, store=Store(":memory:"), frigate=frigate))
    cameras = client.get("/api/status").json()["cameras"]
    assert cameras["outside"]["found"] is True
    assert cameras["inside"]["found"] is False
