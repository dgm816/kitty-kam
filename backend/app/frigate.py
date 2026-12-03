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

    async def events(self, after: float | None = None, limit: int = 100) -> list[dict]:
        params: dict = {"limit": limit}
        if after is not None:
            params["after"] = after
        return (await self.get("/api/events", **params)).json()

    async def latest_jpg(self, camera: str) -> bytes:
        return (await self.get(f"/api/{camera}/latest.jpg")).content
