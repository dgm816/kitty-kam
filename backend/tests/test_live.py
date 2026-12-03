import asyncio
import json
import threading
from dataclasses import replace
from http import HTTPStatus

import httpx
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from websockets.asyncio.server import serve

from app.frigate import FrigateClient
from app.main import create_app
from app.store import Store
from tests.test_health import make_client


class FakeFrigate:
    """A stand-in for Frigate's go2rtc WebSocket, running in its own thread."""

    def __init__(self, reject: HTTPStatus | None = None):
        self.reject = reject
        self.cookies: list[str] = []
        self.paths: list[str] = []
        self.client_messages: list[str] = []
        self.port = 0
        self._ready = threading.Event()
        self._loop = asyncio.new_event_loop()

    async def _handler(self, ws):
        self.cookies.append(ws.request.headers.get("Cookie", ""))
        self.paths.append(ws.request.path)
        self.client_messages.append(await ws.recv())
        await ws.send(json.dumps({"type": "mse", "value": 'video/mp4; codecs="avc1.640029"'}))
        await ws.send(b"\x00\x01\x02fragment")
        await asyncio.sleep(0.3)

    async def _refuse(self, connection, request):
        if self.reject:
            return connection.respond(self.reject, "no")

    async def _run(self):
        async with serve(self._handler, "127.0.0.1", 0, process_request=self._refuse) as server:
            self.port = server.sockets[0].getsockname()[1]
            self._ready.set()
            await asyncio.Event().wait()

    def start(self):
        threading.Thread(
            target=lambda: self._loop.run_until_complete(self._run()), daemon=True
        ).start()
        assert self._ready.wait(5)
        return self


@pytest.fixture
def fake_frigate():
    return FakeFrigate().start()


def live_client(fake: FakeFrigate, **overrides) -> TestClient:
    base = make_client().app.state.settings
    settings = replace(base, frigate_url=f"http://127.0.0.1:{fake.port}", **overrides)

    def login(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers={"set-cookie": "frigate_token=secret123; Path=/"})

    frigate = FrigateClient(settings, transport=httpx.MockTransport(login))
    return TestClient(create_app(settings, store=Store(":memory:"), frigate=frigate))


def test_relays_the_stream_both_ways_with_our_session_cookie(fake_frigate):
    with live_client(fake_frigate).websocket_connect("/api/live/outside/ws") as ws:
        ws.send_text(json.dumps({"type": "mse", "value": "avc1.640029"}))
        assert json.loads(ws.receive_text())["type"] == "mse"
        assert ws.receive_bytes() == b"\x00\x01\x02fragment"
    assert "frigate_token=secret123" in fake_frigate.cookies[0]
    assert json.loads(fake_frigate.client_messages[0])["value"] == "avc1.640029"
    # The camera comes from our config for the role, not from the client.
    assert fake_frigate.paths == ["/live/mse/api/ws?src=cam_out"]


def test_logs_how_long_a_stream_ran_and_who_ended_it(fake_frigate, caplog):
    caplog.set_level("INFO", logger="app.live")
    with live_client(fake_frigate).websocket_connect("/api/live/outside/ws") as ws:
        ws.send_text("{}")
        ws.receive_text()
        ws.receive_bytes()
    messages = " | ".join(r.getMessage() for r in caplog.records)
    assert "live outside: stream open (direct)" in messages
    assert "stream closed after" in messages and "KB sent" in messages


def test_stream_override_is_used_instead_of_the_camera_name(fake_frigate):
    client = live_client(fake_frigate, stream_inside="cam_in_sub")
    with client.websocket_connect("/api/live/inside/ws") as ws:
        ws.send_text("{}")
        ws.receive_text()
    assert fake_frigate.paths == ["/live/mse/api/ws?src=cam_in_sub"]


def test_unknown_role_is_rejected_and_never_reaches_frigate(fake_frigate):
    client = live_client(fake_frigate)
    with pytest.raises(WebSocketDisconnect) as exc, client.websocket_connect("/api/live/garage/ws"):
        pass
    assert exc.value.code == 4404
    assert client.get("/api/live/garage/snapshot").status_code == 404
    assert fake_frigate.paths == []


def test_unreachable_frigate_tells_the_player_instead_of_hanging():
    settings = replace(make_client().app.state.settings, frigate_url="http://127.0.0.1:9")
    frigate = FrigateClient(settings, transport=httpx.MockTransport(lambda r: httpx.Response(200)))
    client = TestClient(create_app(settings, store=Store(":memory:"), frigate=frigate))
    with client.websocket_connect("/api/live/outside/ws") as ws:
        assert ws.receive_json() == {"type": "error", "value": "Frigate unreachable"}


def test_unknown_camera_is_explained_not_just_unavailable():
    # Frigate answers 403 for a camera it does not have, e.g. a typo in the settings.
    fake = FakeFrigate(reject=HTTPStatus.FORBIDDEN).start()
    with live_client(fake).websocket_connect("/api/live/inside/ws") as ws:
        message = ws.receive_json()
    assert message["type"] == "error" and "check its name" in message["value"]


def test_mock_mode_serves_a_placeholder_and_a_player_friendly_error():
    settings = make_client(mock=True).app.state.settings
    client = TestClient(create_app(settings, store=Store(":memory:")))
    res = client.get("/api/live/inside/snapshot")
    assert res.headers["content-type"] == "image/svg+xml" and "Inside camera" in res.text
    with client.websocket_connect("/api/live/inside/ws") as ws:
        assert ws.receive_json()["type"] == "error"


def test_mock_mode_works_with_no_cameras_configured():
    base = make_client(mock=True).app.state.settings
    settings = replace(base, cam_outside="", cam_inside="")
    client = TestClient(create_app(settings, store=Store(":memory:")))
    assert client.get("/api/live/outside/snapshot").status_code == 200
    with client.websocket_connect("/api/live/inside/ws") as ws:
        assert ws.receive_json()["value"] == "demo mode"
    assert client.get("/api/live/garage/snapshot").status_code == 404
