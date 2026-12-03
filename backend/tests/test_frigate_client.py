import httpx
import pytest

from app.frigate import FrigateClient, FrigateError
from tests.test_health import make_client


def client_with(handler):
    settings = make_client().app.state.settings
    return FrigateClient(settings, transport=httpx.MockTransport(handler))


async def test_logs_in_once_then_reuses_session():
    calls = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(f"{req.method} {req.url.path}")
        if req.url.path == "/api/login":
            return httpx.Response(200)
        return httpx.Response(200, text="0.18.3")

    c = client_with(handler)
    assert await c.version() == "0.18.3"
    assert await c.version() == "0.18.3"
    assert calls == ["POST /api/login", "GET /api/version", "GET /api/version"]


async def test_relogs_in_when_session_expires():
    state = {"expired": True}

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/api/login":
            state["expired"] = False
            return httpx.Response(200)
        return httpx.Response(401) if state["expired"] else httpx.Response(200, json=[])

    c = client_with(handler)
    c._logged_in = True  # pretend an old session
    assert await c.events() == []


async def test_failed_login_raises():
    c = client_with(lambda req: httpx.Response(401))
    with pytest.raises(FrigateError):
        await c.version()
