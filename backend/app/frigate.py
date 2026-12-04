import ssl

import httpx

from .config import Settings


class FrigateError(Exception):
    pass


class FrigateClient:
    """Minimal async client for Frigate's authenticated API (port 8971).

    Logs in lazily with the configured user and re-logs in if the session
    expires. The session cookie stays in the client; callers never see it.
    """

    def __init__(self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None):
        self._settings = settings
        self._http = httpx.AsyncClient(
            base_url=settings.frigate_url,
            verify=settings.frigate_verify_tls,
            timeout=10,
            transport=transport,
        )
        self._logged_in = False

    async def aclose(self) -> None:
        await self._http.aclose()

    async def _login(self) -> None:
        res = await self._http.post(
            "/api/login",
            json={"user": self._settings.frigate_user, "password": self._settings.frigate_password},
        )
        if res.status_code != 200:
            raise FrigateError(f"Frigate login failed: HTTP {res.status_code}")
        self._logged_in = True

    async def get(self, path: str, **params) -> httpx.Response:
        if not self._logged_in:
            await self._login()
        res = await self._http.get(path, params=params or None)
        if res.status_code == 401:  # session expired
            await self._login()
            res = await self._http.get(path, params=params or None)
        if res.status_code >= 400:
            raise FrigateError(f"GET {path} failed: HTTP {res.status_code}")
        return res

    async def version(self) -> str:
        return (await self.get("/api/version")).text.strip()

    async def camera_names(self) -> list[str]:
        return list((await self.get("/api/config")).json()["cameras"])

    async def events(self, after: float | None = None, limit: int = 100) -> list[dict]:
        params: dict = {"limit": limit}
        if after is not None:
            params["after"] = after
        return (await self.get("/api/events", **params)).json()

    async def events_for(self, sub_label: str, limit: int = 8) -> list[dict]:
        """The newest saved events Frigate named `sub_label`, with their snapshots."""
        return (
            await self.get("/api/events", sub_label=sub_label, has_snapshot=1, limit=limit)
        ).json()

    async def event_snapshot(self, event_id: str, height: int = 360) -> bytes:
        """A clean crop of the animal in an event: no bounding box, no label, no timestamp."""
        return (
            await self.get(
                f"/api/events/{event_id}/snapshot.jpg",
                crop=1,
                height=height,
                quality=80,
                bbox=0,
                timestamp=0,
            )
        ).content

    async def latest_jpg(self, camera: str, height: int | None = None) -> bytes:
        params = {"h": height} if height else {}
        return (await self.get(f"/api/{camera}/latest.jpg", **params)).content

    async def ws_target(
        self, path: str, relogin: bool = False
    ) -> tuple[str, dict, ssl.SSLContext | None]:
        """URL, headers and TLS context for a WebSocket to Frigate, using our session."""
        if relogin or not self._logged_in:
            await self._login()
        base = self._settings.frigate_url
        url = base.replace("https://", "wss://", 1).replace("http://", "ws://", 1) + path
        headers = {"Cookie": "; ".join(f"{k}={v}" for k, v in self._http.cookies.items())}
        context = None
        if url.startswith("wss://"):
            context = ssl.create_default_context()
            if not self._settings.frigate_verify_tls:
                context.check_hostname = False
                context.verify_mode = ssl.CERT_NONE
        return url, headers, context
