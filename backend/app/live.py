"""Live video: relay go2rtc's MSE WebSocket from Frigate to the browser.

The browser only ever talks to us. We log in to Frigate ourselves and forward
messages in both directions untouched, so Frigate credentials and camera
names never reach the client. Callers pick a camera by role (outside/inside),
never by arbitrary name.
"""

import asyncio
import contextlib
import logging
import time
from urllib.parse import quote

import websockets
from fastapi import APIRouter, HTTPException, Request, Response, WebSocket
from starlette.websockets import WebSocketDisconnect
from websockets.exceptions import InvalidStatus

from .config import Settings
from .frigate import FrigateClient

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api/live")

_PLACEHOLDER = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 360">'
    '<rect width="640" height="360" fill="#1d2230"/>'
    '<text x="320" y="170" fill="#8b93a7" font-family="sans-serif" font-size="28" '
    'text-anchor="middle">{label} camera</text>'
    '<text x="320" y="210" fill="#8b93a7" font-family="sans-serif" font-size="18" '
    'text-anchor="middle">demo mode, no live video</text></svg>'
)


def _settings(request: Request) -> Settings:
    return request.app.state.settings


@router.get("/{role}/snapshot")
async def snapshot(role: str, request: Request) -> Response:
    settings = _settings(request)
    camera = settings.camera_for(role)
    if camera is None:
        raise HTTPException(404)
    headers = {"Cache-Control": "no-store"}
    frigate: FrigateClient | None = request.app.state.frigate
    if frigate is None:  # mock mode
        svg = _PLACEHOLDER.format(label=role.capitalize())
        return Response(svg, media_type="image/svg+xml", headers=headers)
    try:
        return Response(
            await frigate.latest_jpg(camera, height=480), media_type="image/jpeg", headers=headers
        )
    except Exception as exc:
        log.warning("snapshot for %s failed: %s", role, exc)
        raise HTTPException(502) from exc


@router.websocket("/{role}/ws")
async def live(ws: WebSocket, role: str) -> None:
    settings: Settings = ws.app.state.settings
    frigate: FrigateClient | None = ws.app.state.frigate
    stream = settings.stream_for(role)
    if stream is None:
        await ws.close(code=4404)
        return
    await ws.accept()
    if frigate is None:  # mock mode: tell the player, which falls back to snapshots
        await ws.send_json({"type": "error", "value": "demo mode"})
        await ws.close()
        return

    path = f"/live/mse/api/ws?src={quote(stream, safe='')}"
    try:
        upstream = await _connect(frigate, path)
    except Exception as exc:
        log.warning("live %s: could not reach Frigate: %s", role, exc)
        # 403/404 from Frigate means it does not know that camera: usually a typo in the settings.
        status = getattr(getattr(exc, "response", None), "status_code", None)
        hint = (
            "camera not found, check its name in the settings"
            if status in (403, 404)
            else "Frigate unreachable"
        )
        await ws.send_json({"type": "error", "value": hint})
        await ws.close()
        return

    sent = 0  # bytes relayed to the browser
    started = time.monotonic()
    via = "proxy" if "x-forwarded-for" in ws.headers else "direct"
    log.info("live %s: stream open (%s)", role, via)

    async def to_browser() -> None:
        nonlocal sent
        async for message in upstream:
            if isinstance(message, bytes):
                sent += len(message)
                await ws.send_bytes(message)
            else:
                await ws.send_text(message)

    async def to_frigate() -> None:
        while True:
            message = await ws.receive()
            if message["type"] == "websocket.disconnect":
                return
            if message.get("text") is not None:
                await upstream.send(message["text"])
            elif message.get("bytes") is not None:
                await upstream.send(message["bytes"])

    tasks = {
        asyncio.create_task(to_browser()): "Frigate ended the stream",
        asyncio.create_task(to_frigate()): "browser disconnected",
    }
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        first = next(iter(done))
        error = None if first.cancelled() else first.exception()
        reason = f"{tasks[first]}{f' ({type(error).__name__}: {error})' if error else ''}"
        log.info(
            "live %s: stream closed after %.0fs, %d KB sent: %s",
            role,
            time.monotonic() - started,
            sent // 1024,
            reason,
        )
    finally:
        for task in tasks:
            task.cancel()
        await upstream.close()
        with contextlib.suppress(RuntimeError, WebSocketDisconnect):  # browser already left
            await ws.close()


async def _connect(frigate: FrigateClient, path: str):
    """Open the upstream socket, logging in again once if the session expired."""
    for attempt in (0, 1):
        url, headers, context = await frigate.ws_target(path, relogin=attempt == 1)
        try:
            return await websockets.connect(
                url, additional_headers=headers, ssl=context, max_size=None, open_timeout=8
            )
        except InvalidStatus as exc:
            if exc.response.status_code != 401 or attempt == 1:
                raise
    raise RuntimeError("unreachable")
