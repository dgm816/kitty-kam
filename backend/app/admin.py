"""The admin page: who is signed in, sign people out, let someone in. Home network only.

It is deliberately not part of the app. There is no link to it anywhere, and the auth middleware
only lets it be reached directly from the LAN (never through the reverse proxy), so it works
from the home network and nowhere else. `/admin/stats.json` is for a monitor like Uptime Kuma.
"""

from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

import segno
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from .auth import Auth
from .config import Settings

PAGE = (Path(__file__).parent / "admin.html").read_text()
GUEST_MIN, GUEST_MAX = timedelta(minutes=1), timedelta(days=30)


class Revoke(BaseModel):
    id: str = Field(min_length=10, max_length=100)


class NewInvite(BaseModel):
    kind: Literal["device", "guest"]
    duration_seconds: int = Field(default=0, ge=0)
    readonly: bool = True
    label: str = Field(default="", max_length=40)


def _check_not_forged(request: Request) -> None:
    """Admin actions need a header and a matching Origin, which another website can't supply.

    The admin page is trusted because it is on the LAN, so without this a malicious page in your
    browser could fire requests at it ("sign everyone out") without any login to stop it.
    """
    if request.headers.get("content-type", "").split(";")[0] != "application/json":
        raise HTTPException(415, "send JSON")
    if request.headers.get("x-kitty-admin") != "1":
        raise HTTPException(403, "missing admin header")
    origin = request.headers.get("origin")
    if origin and urlparse(origin).netloc.lower() != request.headers.get("host", "").lower():
        raise HTTPException(403, "cross-site request refused")


def router(
    auth: Auth, settings: Settings, camera_health: Callable[[], dict] | None = None
) -> APIRouter:
    admin = APIRouter(prefix="/admin")
    post_guard = [Depends(_check_not_forged)]

    def stats() -> dict:
        now = auth.now()
        sessions = auth.store.session_list(now)
        recent = [e for e in auth.store.event_recent(50) if e[1] in ("login", "join")]
        return {
            "sessions_active": len(sessions),
            "guests_active": sum(s.kind == "guest" for s in sessions),
            "new_logins_1h": auth.store.event_count(("login", "join"), now - timedelta(hours=1)),
            "new_logins_24h": auth.store.event_count(("login", "join"), now - timedelta(hours=24)),
            "failed_logins_24h": auth.store.event_count(("failed",), now - timedelta(hours=24)),
            "last_login_at": recent[0][0].isoformat() if recent else None,
        }

    @admin.get("", response_class=HTMLResponse)
    def page() -> str:
        return PAGE

    @admin.get("/stats.json")
    def monitoring() -> dict:
        """Numbers for an uptime monitor: alert if new_logins_1h is ever above 0, or if
        cameras_ok is not true (a camera's video stopped; see camwatch.py)."""
        return {**stats(), **(camera_health() if camera_health else {})}

    @admin.get("/api/state")
    def state(request: Request) -> dict:
        now = auth.now()
        return {
            "stats": stats(),
            "sessions": [
                {
                    "id": s.id_hash,
                    "label": s.label,
                    "kind": s.kind,
                    "readonly": s.readonly,
                    "ip": s.ip,
                    "created": s.created.isoformat(),
                    "last_used": s.last_used.isoformat(),
                    "expires": min(s.idle_expires, s.hard_expires).isoformat(),
                }
                for s in auth.store.session_list(now)
            ],
            "events": [
                {"at": at.isoformat(), "kind": kind, "ip": ip, "label": label}
                for at, kind, ip, label in auth.store.event_recent(20)
            ],
            "public_url": settings.public_url,
            "link_base": settings.public_url or str(request.base_url).rstrip("/"),
        }

    @admin.post("/api/revoke", dependencies=post_guard)
    def revoke(body: Revoke) -> dict:
        if not auth.revoke(body.id):
            raise HTTPException(404, "that session is already gone")
        auth.record("revoked", "", "one session signed out")
        return {"ok": True}

    @admin.post("/api/revoke-all", dependencies=post_guard)
    def revoke_all() -> dict:
        return {"ok": True, "ended": auth.revoke_all()}

    @admin.post("/api/invite", dependencies=post_guard)
    def invite(body: NewInvite, request: Request) -> dict:
        if body.kind == "guest":
            length = timedelta(seconds=body.duration_seconds)
            if not GUEST_MIN <= length <= GUEST_MAX:
                raise HTTPException(422, "a guest link must last between 1 minute and 30 days")
            token, made = auth.create_invite(
                "guest", body.readonly, body.label, length.total_seconds()
            )
        else:
            token, made = auth.create_invite("device", False, body.label)
        base = settings.public_url or str(request.base_url).rstrip("/")
        url = f"{base}/?join={token}"
        qr = segno.make(url, error="m").svg_inline(scale=5, border=3, dark="#000", light="#fff")
        return {
            "url": url,
            "qr_svg": qr,
            "expires_at": made.expires.isoformat(),
            "uses_public_url": bool(settings.public_url),
        }

    return admin
