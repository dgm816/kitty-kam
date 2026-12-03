"""Simple login: LAN clients skip it, everyone else signs in with one shared user.

Design notes:
- The kiosk and anything on the home network connect directly and are trusted.
- Anything that arrives through a reverse proxy (it carries X-Forwarded-For and
  friends) is NEVER treated as LAN, even though the proxy itself is on the LAN.
  That fails closed if the proxy is misconfigured.
- Sessions are an HMAC-signed cookie, valid for weeks, so nobody types a
  password daily. No database, no extra dependencies.
"""

import base64
import hashlib
import hmac
import ipaddress
import logging
import secrets
import time
from collections import defaultdict, deque
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel
from starlette.responses import JSONResponse

from .config import Settings

log = logging.getLogger(__name__)

COOKIE = "kitty_session"
SESSION_DAYS = 60
OPEN_PATHS = {"/api/health", "/api/login", "/api/logout", "/api/me"}
_PROXY_HEADERS = (b"x-forwarded-for", b"x-real-ip", b"forwarded", b"x-forwarded-host")
_MAX_FAILURES, _WINDOW = 5, 300  # failed logins allowed per client per 5 minutes


def _headers(scope) -> dict[bytes, bytes]:
    return {k.lower(): v for k, v in scope.get("headers", [])}


class Auth:
    def __init__(self, settings: Settings):
        self.enabled = bool(settings.auth_password)
        self._user = settings.auth_user
        self._password = settings.auth_password
        self._nets = [ipaddress.ip_network(n, strict=False) for n in settings.lan_nets]
        self._key = self._load_key(settings) if self.enabled else b""
        self._failures: dict[str, deque[float]] = defaultdict(deque)
        if not self.enabled:
            log.warning("authentication is DISABLED (set KITTY_PASSWORD to turn it on)")

    @staticmethod
    def _load_key(settings: Settings) -> bytes:
        if settings.secret:
            return settings.secret.encode()
        path = Path(settings.data_dir) / "secret.key"
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(secrets.token_hex(32))
            path.chmod(0o600)
        return path.read_text().strip().encode()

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

    def via(self, scope) -> str | None:
        """How this request is allowed in: 'open', 'lan', 'session', or None (denied)."""
        if not self.enabled:
            return "open"
        if self.is_lan(scope):
            return "lan"
        cookies = _headers(scope).get(b"cookie", b"").decode()
        for part in cookies.split(";"):
            name, _, value = part.strip().partition("=")
            if name == COOKIE and self._verify(value):
                return "session"
        return None

    # --- sessions ------------------------------------------------------

    def _sign(self, payload: str) -> str:
        return hmac.new(self._key, payload.encode(), hashlib.sha256).hexdigest()

    def make_token(self) -> str:
        expires = int(time.time()) + SESSION_DAYS * 86400
        # No "=" padding: "=" isn't legal in a cookie value and gets the whole value quoted.
        payload = base64.urlsafe_b64encode(f"{self._user}|{expires}".encode()).decode().rstrip("=")
        return f"{payload}.{self._sign(payload)}"

    def _verify(self, token: str) -> bool:
        payload, _, signature = token.partition(".")
        if not payload or not hmac.compare_digest(signature, self._sign(payload)):
            return False
        try:
            padded = payload + "=" * (-len(payload) % 4)
            user, expires = base64.urlsafe_b64decode(padded).decode().split("|")
            return user == self._user and int(expires) > time.time()
        except ValueError:
            return False

    # --- login ---------------------------------------------------------

    def throttled(self, ip: str) -> bool:
        recent = self._failures[ip]
        while recent and recent[0] < time.time() - _WINDOW:
            recent.popleft()
        return len(recent) >= _MAX_FAILURES

    def check(self, ip: str, user: str, password: str) -> bool:
        # Compare both fields every time so timing doesn't reveal which was wrong.
        ok = hmac.compare_digest(user.encode(), self._user.encode()) & hmac.compare_digest(
            password.encode(), self._password.encode()
        )
        if ok:
            self._failures.pop(ip, None)
        else:
            self._failures[ip].append(time.time())
        return ok


class AuthMiddleware:
    """Pure ASGI so it covers WebSockets (live video) as well as HTTP."""

    def __init__(self, app, auth: Auth):
        self.app = app
        self.auth = auth

    async def __call__(self, scope, receive, send):
        kind = scope["type"]
        guarded = kind == "websocket" or (kind == "http" and scope["path"].startswith("/api/"))
        if not guarded or scope["path"] in OPEN_PATHS or self.auth.via(scope) is not None:
            return await self.app(scope, receive, send)
        if kind == "websocket":
            return await send({"type": "websocket.close", "code": 4401})
        response = JSONResponse({"detail": "login required"}, status_code=401)
        await response(scope, receive, send)


class Credentials(BaseModel):
    user: str
    password: str


def router(auth: Auth) -> APIRouter:
    api = APIRouter(prefix="/api")

    @api.get("/me")
    def me(request: Request) -> dict:
        via = auth.via(request.scope)
        return {"required": auth.enabled, "authenticated": via is not None, "via": via}

    @api.post("/login")
    def login(creds: Credentials, request: Request, response: Response) -> dict:
        if not auth.enabled:
            return {"ok": True}
        ip = auth.client_ip(request.scope)
        if auth.throttled(ip):
            raise HTTPException(429, "Too many attempts. Try again in a few minutes.")
        if not auth.check(ip, creds.user, creds.password):
            raise HTTPException(401, "Wrong username or password.")
        secure = request.url.scheme == "https" or (
            request.headers.get("x-forwarded-proto") == "https"
        )
        response.set_cookie(
            COOKIE,
            auth.make_token(),
            max_age=SESSION_DAYS * 86400,
            httponly=True,
            secure=secure,
            samesite="lax",
        )
        return {"ok": True}

    @api.post("/logout")
    def logout(response: Response) -> dict:
        response.delete_cookie(COOKIE)
        return {"ok": True}

    return api
