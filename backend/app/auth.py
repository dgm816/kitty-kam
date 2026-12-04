"""Sign-in: devices on the home network connect directly and are trusted; everyone else signs in.

How it works:
- Anything that arrives through a reverse proxy (it carries X-Forwarded-For and friends) is
  NEVER treated as home network, even though the proxy itself is on the LAN. That fails closed
  if the proxy is misconfigured.
- Sessions live on the server. The cookie is a random token and only its hash is stored, so a
  copy of the database can't sign anyone in. That is what makes them revocable: delete the row
  and the device is signed out at once. Changing the password signs everyone out.
- A device session slides forward each time it is used (30 days idle by default) up to a hard
  cap (a year). A guest session has a fixed end that is never extended, and is view-only by default.
- Sessions are created by the password, or by a one-time link / QR code (an invite).
"""

import hashlib
import hmac
import ipaddress
import logging
import secrets
from collections import defaultdict, deque
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field
from starlette.responses import JSONResponse

from .config import Settings
from .models import Invite, Session
from .store import Store

log = logging.getLogger(__name__)

COOKIE = "kitty_session"
COOKIE_DAYS = 400  # browsers cap cookies at about this; the server decides whether it is still good
OPEN_PATHS = {"/api/health", "/api/login", "/api/logout", "/api/me", "/api/join"}
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
TOUCH_EVERY = timedelta(hours=1)  # how often "last used" is updated, to avoid a write per request
DEVICE_INVITE_TTL = timedelta(minutes=10)  # an "add my device" QR code works for this long
GUEST_INVITE_TTL = timedelta(hours=24)  # a guest link must be opened within this
EVENT_KEEP = timedelta(days=90)
_PROXY_HEADERS = (b"x-forwarded-for", b"x-real-ip", b"forwarded", b"x-forwarded-host")
_MAX_FAILURES, _WINDOW = 5, 300  # failed attempts allowed per client per 5 minutes


def _headers(scope) -> dict[bytes, bytes]:
    return {k.lower(): v for k, v in scope.get("headers", [])}


def hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def device_label(user_agent: str) -> str:
    """A short, readable name for a device from its User-Agent: "iPhone, Safari"."""
    ua = user_agent or ""
    device = next(
        (
            name
            for key, name in (
                ("iPhone", "iPhone"),
                ("iPad", "iPad"),
                ("Android", "Android"),
                ("Windows", "Windows"),
                ("Macintosh", "Mac"),
                ("CrOS", "Chromebook"),
                ("Linux", "Linux"),
            )
            if key in ua
        ),
        "Unknown device",
    )
    browser = next(
        (
            name
            for key, name in (
                ("Edg/", "Edge"),
                ("OPR/", "Opera"),
                ("Firefox/", "Firefox"),
                ("FxiOS", "Firefox"),
                ("CriOS", "Chrome"),
                ("Chrome/", "Chrome"),
                ("Safari/", "Safari"),
            )
            if key in ua
        ),
        "browser",
    )
    return f"{device}, {browser}"


@dataclass(frozen=True)
class Access:
    via: str  # "open" (auth is off), "lan" (home network), or "session"
    session: Session | None = None

    @property
    def readonly(self) -> bool:
        return bool(self.session and self.session.readonly)


class Auth:
    def __init__(self, settings: Settings, store: Store):
        self.enabled = bool(settings.auth_password)
        self.store = store
        self._user = settings.auth_user
        self._password = settings.auth_password
        self._idle = timedelta(days=settings.session_idle_days)
        self._max = timedelta(days=settings.session_max_days)
        self._admin_hosts = {h.lower() for h in settings.admin_hosts}
        self._nets = [ipaddress.ip_network(n, strict=False) for n in settings.lan_nets]
        self._failures: dict[str, deque[float]] = defaultdict(deque)
        if self.enabled:
            self._sign_everyone_out_if_the_password_changed()
        else:
            log.warning("authentication is DISABLED (set KITTY_PASSWORD to turn it on)")

    @staticmethod
    def now() -> datetime:
        return datetime.now(UTC)

    def _sign_everyone_out_if_the_password_changed(self) -> None:
        """Changing the password is the "someone has it" button: every session and link dies."""
        salt = self.store.meta_get("password_salt")
        if salt is None:
            salt = secrets.token_hex(16)
            self.store.meta_set("password_salt", salt)
        fingerprint = hashlib.sha256((salt + self._password).encode()).hexdigest()
        previous = self.store.meta_get("password_fingerprint")
        if previous is not None and previous != fingerprint:
            ended = self.store.session_delete_all()
            self.store.invite_delete_all()
            self.record("password_changed", "", f"{ended} sessions ended")
            log.warning("the password changed: %d sessions signed out", ended)
        self.store.meta_set("password_fingerprint", fingerprint)

    # --- who is asking -------------------------------------------------

    def is_proxied(self, scope) -> bool:
        headers = _headers(scope)
        return any(h in headers for h in _PROXY_HEADERS)

    def client_ip(self, scope) -> str:
        """Best guess at the real client, for throttling. The rightmost X-Forwarded-For
        entry is the one our own proxy appended; earlier ones can be forged."""
        forwarded = _headers(scope).get(b"x-forwarded-for", b"").decode()
        if forwarded:
            return forwarded.split(",")[-1].strip()
        client = scope.get("client")
        return client[0] if client else "unknown"

    def is_lan(self, scope) -> bool:
        if self.is_proxied(scope):
            return False
        client = scope.get("client")
        try:
            ip = ipaddress.ip_address(client[0]) if client else None
        except ValueError:
            return False
        return ip is not None and any(ip in net for net in self._nets)

    def host_ok(self, scope) -> bool:
        """Is the page being opened by a name only the home network would use?

        The admin page is trusted because it is on the LAN, so a web page elsewhere must not be
        able to point its own domain at the server's address and talk to it (DNS rebinding).
        IP addresses, localhost and plain names like "tower" can't be someone else's domain.
        """
        host = _headers(scope).get(b"host", b"").decode().lower()
        host = (
            host.rsplit(":", 1)[0] if not host.startswith("[") else host.split("]")[0].lstrip("[")
        )
        if not host:
            return False
        try:
            ipaddress.ip_address(host)
            return True
        except ValueError:
            pass
        return host == "localhost" or "." not in host or host in self._admin_hosts

    def cookie_token(self, scope) -> str | None:
        for part in _headers(scope).get(b"cookie", b"").decode().split(";"):
            name, _, value = part.strip().partition("=")
            if name == COOKIE and value:
                return value
        return None

    def access(self, scope) -> Access | None:
        """How this request is allowed in, or None if it isn't."""
        if not self.enabled:
            return Access("open")
        if self.is_lan(scope):
            return Access("lan")
        token = self.cookie_token(scope)
        session = self._lookup(token) if token else None
        return Access("session", session) if session else None

    # --- sessions ------------------------------------------------------

    def _lookup(self, token: str) -> Session | None:
        key = hash_token(token)
        session = self.store.session_get(key)
        now = self.now()
        if session is None:
            return None
        if now >= session.idle_expires or now >= session.hard_expires:
            self.store.session_delete(key)
            return None
        if now - session.last_used > TOUCH_EVERY:
            # Using a device session pushes its end out again; a guest's end is fixed.
            idle = (
                session.hard_expires
                if session.kind == "guest"
                else min(now + self._idle, session.hard_expires)
            )
            self.store.session_touch(key, now, idle)
            session = replace(session, last_used=now, idle_expires=idle)
        return session

    def start_session(
        self, kind: str, readonly: bool, label: str, ip: str, seconds: float | None = None
    ) -> tuple[str, Session]:
        """Create a session. Returns the cookie value (the only time it exists) and the session."""
        now = self.now()
        token = secrets.token_urlsafe(32)
        if kind == "guest":
            hard = now + timedelta(seconds=seconds or 3600)
            idle = hard
        else:
            hard, idle = now + self._max, now + min(self._idle, self._max)
        session = Session(hash_token(token), kind, readonly, label, now, now, idle, hard, ip)
        self.store.session_create(session)
        return token, session

    def revoke(self, id_hash: str) -> bool:
        return self.store.session_delete(id_hash)

    def revoke_all(self) -> int:
        ended = self.store.session_delete_all()
        self.record("signed_out_everywhere", "", f"{ended} sessions ended")
        return ended

    # --- invites (one-time links and QR codes) ----------------------------

    def create_invite(
        self, kind: str, readonly: bool, label: str, session_seconds: float = 0
    ) -> tuple[str, Invite]:
        now = self.now()
        ttl = GUEST_INVITE_TTL if kind == "guest" else DEVICE_INVITE_TTL
        token = secrets.token_urlsafe(24)
        invite = Invite(hash_token(token), kind, readonly, label, session_seconds, now, now + ttl)
        self.store.invite_create(invite)
        return token, invite

    def join(self, token: str, ip: str, user_agent: str) -> tuple[str, Session] | None:
        invite = self.store.invite_consume(hash_token(token), self.now())
        if invite is None:
            return None
        label = device_label(user_agent) + (f" ({invite.label})" if invite.label else "")
        return self.start_session(invite.kind, invite.readonly, label, ip, invite.session_seconds)

    # --- throttling and the sign-in log -------------------------------------

    def throttled(self, ip: str) -> bool:
        recent = self._failures[ip]
        cutoff = self.now().timestamp() - _WINDOW
        while recent and recent[0] < cutoff:
            recent.popleft()
        return len(recent) >= _MAX_FAILURES

    def failed(self, ip: str, label: str) -> None:
        self._failures[ip].append(self.now().timestamp())
        self.record("failed", ip, label)

    def succeeded(self, ip: str) -> None:
        self._failures.pop(ip, None)

    def check_password(self, user: str, password: str) -> bool:
        # Compare both fields every time so timing doesn't reveal which was wrong.
        return bool(
            hmac.compare_digest(user.encode(), self._user.encode())
            & hmac.compare_digest(password.encode(), self._password.encode())
        )

    def record(self, kind: str, ip: str, label: str) -> None:
        self.store.event_add(self.now(), kind, ip, label)

    def housekeeping(self) -> None:
        now = self.now()
        self.store.session_prune(now)
        self.store.event_prune(now - EVENT_KEEP)


class AuthMiddleware:
    """Pure ASGI so it covers WebSockets (live video) as well as HTTP."""

    def __init__(self, app, auth: Auth):
        self.app = app
        self.auth = auth

    async def __call__(self, scope, receive, send):
        kind = scope["type"]
        path = scope.get("path", "")

        # The admin page and its API exist only for the home network, reached directly. Anywhere
        # else they simply aren't there, even for someone signed in.
        if kind in ("http", "websocket") and (path == "/admin" or path.startswith("/admin/")):
            if self.auth.is_lan(scope) and self.auth.host_ok(scope):
                return await self.app(scope, receive, send)
            if kind == "websocket":
                return await send({"type": "websocket.close", "code": 4404})
            return await JSONResponse({"detail": "Not Found"}, status_code=404)(
                scope, receive, send
            )

        guarded = kind == "websocket" or (kind == "http" and path.startswith("/api/"))
        if not guarded or path in OPEN_PATHS:
            return await self.app(scope, receive, send)

        access = self.auth.access(scope)
        if access is None:
            if kind == "websocket":
                return await send({"type": "websocket.close", "code": 4401})
            return await JSONResponse({"detail": "login required"}, status_code=401)(
                scope, receive, send
            )
        if kind == "http" and access.readonly and scope["method"] not in SAFE_METHODS:
            response = JSONResponse({"detail": "This access is view-only."}, status_code=403)
            return await response(scope, receive, send)
        await self.app(scope, receive, send)


class Credentials(BaseModel):
    user: str
    password: str


class Join(BaseModel):
    token: str = Field(min_length=10, max_length=200)


def _set_cookie(response: Response, request: Request, token: str, seconds: int) -> None:
    secure = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
    response.set_cookie(
        COOKIE, token, max_age=seconds, httponly=True, secure=secure, samesite="lax"
    )


def router(auth: Auth) -> APIRouter:
    api = APIRouter(prefix="/api")

    @api.get("/me")
    def me(request: Request) -> dict:
        access = auth.access(request.scope)
        session = access.session if access else None
        return {
            "required": auth.enabled,
            "authenticated": access is not None,
            "via": access.via if access else None,
            "readonly": bool(access and access.readonly),
            # What the server sees of this connection: why am I (not) asked to sign in?
            "client_ip": auth.client_ip(request.scope) if access else None,
            "proxied": auth.is_proxied(request.scope),
            # Only a guest has a fixed end worth showing; a device's just keeps sliding.
            "expires_at": session.hard_expires.isoformat()
            if session and session.kind == "guest"
            else None,
        }

    @api.post("/login")
    def login(creds: Credentials, request: Request, response: Response) -> dict:
        if not auth.enabled:
            return {"ok": True}
        ip = auth.client_ip(request.scope)
        if auth.throttled(ip):
            raise HTTPException(429, "Too many attempts. Try again in a few minutes.")
        if not auth.check_password(creds.user, creds.password):
            auth.failed(ip, "wrong password")
            raise HTTPException(401, "Wrong username or password.")
        auth.succeeded(ip)
        label = device_label(request.headers.get("user-agent", ""))
        token, session = auth.start_session("device", False, label, ip)
        auth.record("login", ip, label)
        _set_cookie(response, request, token, COOKIE_DAYS * 86400)
        return {"ok": True}

    @api.post("/join")
    def join(body: Join, request: Request, response: Response) -> dict:
        """Turn a one-time link or QR code into a signed-in session."""
        ip = auth.client_ip(request.scope)
        if auth.throttled(ip):
            raise HTTPException(429, "Too many attempts. Try again in a few minutes.")
        joined = auth.join(body.token, ip, request.headers.get("user-agent", ""))
        if joined is None:
            auth.failed(ip, "bad or used link")
            raise HTTPException(401, "This link has expired or was already used.")
        auth.succeeded(ip)
        token, session = joined
        auth.record("join", ip, session.label)
        seconds = (
            int((session.hard_expires - auth.now()).total_seconds())
            if session.kind == "guest"
            else COOKIE_DAYS * 86400
        )
        _set_cookie(response, request, token, max(seconds, 1))
        return {"ok": True, "readonly": session.readonly}

    @api.post("/logout")
    def logout(request: Request, response: Response) -> dict:
        token = auth.cookie_token(request.scope)
        if token:
            auth.revoke(hash_token(token))
        response.delete_cookie(COOKIE)
        return {"ok": True}

    return api
