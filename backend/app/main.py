import asyncio
import logging
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import admin as admin_module
from . import mock
from .auth import Auth, AuthMiddleware
from .auth import router as auth_router
from .cameras import check_cameras, warn_about_problems
from .camwatch import CameraWatch
from .config import Settings
from .frigate import FrigateClient
from .journal import MANUAL_KINDS
from .live import router as live_router
from .models import JournalEntry
from .mqtt import MqttListener
from .photos import PhotoService
from .push import DEFAULT_PREFS, PushService, clean_prefs, is_push_service
from .store import Store
from .tracker import Tracker

log = logging.getLogger("kitty")


def _setup_logging() -> None:
    # uvicorn only configures its own loggers; make ours visible in container logs.
    logging.basicConfig(level=logging.INFO, format="%(levelname)s:     %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # logs full URLs


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt else None


class NewEntry(BaseModel):
    kind: str
    cat: str | None = None


class PushKeys(BaseModel):
    p256dh: str = Field(min_length=1, max_length=200, pattern=r"^[A-Za-z0-9_-]+=*$")
    auth: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_-]+=*$")


class PushSubscribe(BaseModel):
    endpoint: str = Field(max_length=1024)
    keys: PushKeys
    prefs: dict = {}


class PushPrefs(BaseModel):
    endpoint: str = Field(max_length=1024)
    prefs: dict


class PushEndpoint(BaseModel):
    endpoint: str = Field(max_length=1024)


MAX_PUSH_SUBSCRIPTIONS = 50  # a household, not a crowd


def _entry(e: JournalEntry) -> dict:
    return {"id": e.id, "at": e.at.isoformat(), "kind": e.kind, "cat": e.cat, "source": e.source}


def create_app(
    settings: Settings | None = None,
    store: Store | None = None,
    frigate: FrigateClient | None = None,
    push: PushService | None = None,
) -> FastAPI:
    _setup_logging()
    settings = settings or Settings.from_env()
    if store is None:
        Path(settings.data_dir).mkdir(parents=True, exist_ok=True)
        store = Store(str(Path(settings.data_dir) / "kitty.db"))
    tracker = Tracker(settings, store)
    # Push notifications go out from a small pool so a slow push service never stalls the app.
    push_pool = None if push else ThreadPoolExecutor(max_workers=2, thread_name_prefix="push")
    push = push or PushService(settings, store, tracker.presence, executor=push_pool)
    tracker.on_new_entries = push.notify_entries
    if frigate is None and not settings.mock:
        frigate = FrigateClient(settings)
    photos = PhotoService(frigate) if frigate else None
    mqtt_listener: MqttListener | None = None
    camera_watch = CameraWatch(settings)

    async def keep_journal_current() -> None:
        # Time passing changes the journal even with no new events: a cat last seen outside
        # becomes "away" once its grace period is up.
        while True:
            await asyncio.sleep(60)
            try:
                tracker.sync_journal()
                push.check_away()
                auth.housekeeping()
            except Exception:
                log.exception("journal sync or push check failed")

    async def watch_cameras() -> None:
        while True:
            try:
                await camera_watch.sample(frigate)
            except Exception:
                log.exception("camera check failed")
            await asyncio.sleep(60)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        nonlocal mqtt_listener
        if settings.mock:
            if store.count() == 0:
                mock.seed(store, settings.cats, datetime.now(UTC))
                tracker.sync_journal(window=timedelta(days=35))
            log.info("mock mode: seeded %d sightings", store.count())
        else:
            mqtt_listener = MqttListener(settings, tracker.ingest)
            mqtt_listener.start()
            try:
                log.info("backfilled %d sightings from Frigate", await tracker.backfill(frigate))
            except Exception:
                # Frigate being down at startup must not stop the app; MQTT fills in later.
                log.exception("backfill from Frigate failed")
            warn_about_problems(await check_cameras(settings, frigate))
        keeper = asyncio.create_task(keep_journal_current())
        watcher = asyncio.create_task(watch_cameras()) if frigate else None
        yield
        keeper.cancel()
        if watcher:
            watcher.cancel()
        if push_pool:
            push_pool.shutdown(wait=False)
        if mqtt_listener:
            mqtt_listener.stop()
        if frigate:
            await frigate.aclose()
        store.close()

    app = FastAPI(title="Kitty Kam", lifespan=lifespan)
    app.state.settings = settings
    app.state.tracker = tracker
    app.state.frigate = frigate
    auth = Auth(settings, store)
    app.state.auth = auth
    app.add_middleware(AuthMiddleware, auth=auth)
    app.include_router(auth_router(auth))
    app.include_router(admin_module.router(auth, settings, camera_watch.report))
    app.include_router(live_router)

    @app.get("/api/health")
    def health() -> dict:
        return {"status": "ok", "mock": settings.mock, "version": settings.version}

    @app.get("/api/status")
    async def status() -> dict:
        """Wiring diagnostics: is MQTT up, are events arriving."""
        return {
            "mock": settings.mock,
            "version": settings.version,
            "mqtt_connected": mqtt_listener.connected if mqtt_listener else None,
            "last_event_at": _iso(tracker.last_event_at),
            "sightings_stored": store.count(),
            "cats": list(settings.cats),
            "cameras": await check_cameras(settings, frigate),
            "gap_minutes": settings.gap_minutes,
            "lost_while_inside": tracker.lost_while_inside(datetime.now(UTC)),
            **camera_watch.report(),
        }

    @app.get("/api/settings")
    def ui_settings() -> dict:
        """Display settings the frontend needs (ambient mode)."""
        return {
            "idle_seconds": round(settings.idle_minutes * 60),
            "dim_level": settings.dim_level,
            "night": {
                "start": settings.night_start,
                "end": settings.night_end,
                "dim_level": settings.night_dim_level,
            },
        }

    @app.get("/api/presence")
    def presence() -> list[dict]:
        return [
            {
                "cat": p.cat,
                "state": p.state.value,
                "since": _iso(p.since),
                "last_seen": _iso(p.last_seen),
                "last_seen_where": p.last_seen_where.value if p.last_seen_where else None,
            }
            for p in tracker.presence()
        ]

    def _canonical_cat(name: str) -> str:
        # Only our own cats' names ever reach Frigate, never whatever the URL says.
        known = {c.lower(): c for c in settings.cats}
        if name.lower() not in known:
            raise HTTPException(404, "no such cat")
        return known[name.lower()]

    @app.get("/api/cats/{name}/photo")
    async def cat_photo(name: str, request: Request) -> Response:
        """The best recent snapshot of a cat, cropped to the cat."""
        cat = _canonical_cat(name)
        if photos is None:  # demo mode: no Frigate, so a drawn stand-in
            return Response(
                mock.avatar(cat, settings.cats),
                media_type="image/svg+xml",
                headers={"Cache-Control": "private, max-age=3600"},
            )
        try:
            photo = await photos.photo(cat)
        except Exception as exc:
            log.warning("photo for %s failed: %s", cat, exc)
            raise HTTPException(502, "could not reach Frigate") from exc
        if photo is None:
            raise HTTPException(404, "no photo of this cat yet")
        etag = f'"{photo.event_id}"'
        headers = {"ETag": etag, "Cache-Control": "private, max-age=120"}
        if request.headers.get("if-none-match") == etag:
            return Response(status_code=304, headers=headers)
        return Response(photo.jpeg, media_type="image/jpeg", headers=headers)

    @app.get("/api/sightings")
    def sightings(hours: int = Query(24, ge=1, le=24 * 30)) -> list[dict]:
        now = datetime.now(UTC)
        return [
            {
                "event_id": s.event_id,
                "cat": s.cat,
                "where": s.where.value,
                "at": s.at.isoformat(),
                "active": s.active,
            }
            for s in tracker.recent(now, timedelta(hours=hours))
        ]

    @app.get("/api/journal")
    def journal(start: datetime, end: datetime) -> dict:
        """Entries and a summary for [start, end). The browser sends its own local day."""
        if start.tzinfo is None or end.tzinfo is None:
            raise HTTPException(422, "start and end need a timezone (use ISO 8601 with Z)")
        if not start < end <= start + timedelta(days=32):
            raise HTTPException(422, "end must be after start, within 32 days")
        entries, summary = tracker.day_summary(start, end, datetime.now(UTC))
        return {"entries": [_entry(e) for e in entries], "summary": summary}

    @app.get("/api/trips")
    def trips(start: datetime, end: datetime) -> dict:
        """Departures, returns and home stays in [start, end), for the stats screen."""
        if start.tzinfo is None or end.tzinfo is None:
            raise HTTPException(422, "start and end need a timezone (use ISO 8601 with Z)")
        if not start < end <= start + timedelta(days=366):
            raise HTTPException(422, "end must be after start, within 366 days")
        return tracker.stats(start, end, datetime.now(UTC))

    @app.get("/api/push/config")
    def push_config() -> dict:
        """What a phone needs to subscribe, and the preferences it starts with."""
        return {
            "public_key": push.public_key,
            "cats": list(settings.cats),
            "defaults": DEFAULT_PREFS,
        }

    def _prefs(raw: dict) -> dict:
        try:
            return clean_prefs(raw, settings.cats)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/api/push/subscribe")
    def push_subscribe(body: PushSubscribe) -> dict:
        if not is_push_service(body.endpoint):
            raise HTTPException(422, "that is not a known push service address")
        prefs = _prefs(body.prefs)
        if not store.push_get(body.endpoint) and len(store.push_all()) >= MAX_PUSH_SUBSCRIPTIONS:
            raise HTTPException(409, "too many devices are subscribed")
        store.push_save(body.endpoint, body.keys.p256dh, body.keys.auth, prefs, datetime.now(UTC))
        return {"subscribed": True, "prefs": prefs}

    @app.get("/api/push/subscription")
    def push_subscription(endpoint: str = Query(max_length=1024)) -> dict:
        sub = store.push_get(endpoint)
        return {"subscribed": sub is not None, "prefs": sub.prefs if sub else None}

    @app.put("/api/push/prefs")
    def push_set_prefs(body: PushPrefs) -> dict:
        prefs = _prefs(body.prefs)
        if not store.push_set_prefs(body.endpoint, prefs):
            raise HTTPException(404, "this device is not subscribed")
        return {"subscribed": True, "prefs": prefs}

    @app.post("/api/push/unsubscribe")
    def push_unsubscribe(body: PushEndpoint) -> dict:
        store.push_delete(body.endpoint)
        return {"subscribed": False}

    @app.post("/api/push/test")
    def push_test(body: PushEndpoint) -> dict:
        if not store.push_get(body.endpoint):
            raise HTTPException(404, "this device is not subscribed")
        return {"sent": push.send_test(body.endpoint)}

    @app.post("/api/journal", status_code=201)
    def add_journal_entry(body: NewEntry) -> dict:
        """A tapped entry like "Fed them", stamped now."""
        if body.kind not in MANUAL_KINDS:
            raise HTTPException(422, f"kind must be one of {', '.join(MANUAL_KINDS)}")
        known = {c.lower(): c for c in settings.cats}
        cat = None
        if body.cat is not None:
            cat = known.get(body.cat.lower())
            if cat is None:
                raise HTTPException(422, "unknown cat")
        return _entry(store.journal_add_manual(datetime.now(UTC), body.kind, cat))

    @app.delete("/api/journal/{entry_id}", status_code=204)
    def delete_journal_entry(entry_id: int) -> Response:
        """Undo a tapped entry. Automatic entries can't be deleted."""
        if not store.journal_delete_manual(entry_id):
            raise HTTPException(404)
        return Response(status_code=204)

    # Registered last so /api routes take precedence.
    if Path(settings.static_dir).is_dir():
        app.mount("/", StaticFiles(directory=settings.static_dir, html=True), name="static")

    return app
