import logging
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi import FastAPI, Query
from fastapi.staticfiles import StaticFiles

from . import mock
from .auth import Auth, AuthMiddleware
from .auth import router as auth_router
from .cameras import check_cameras, warn_about_problems
from .config import Settings
from .frigate import FrigateClient
from .live import router as live_router
from .mqtt import MqttListener
from .store import Store
from .tracker import Tracker

log = logging.getLogger("kitty")


def _setup_logging() -> None:
    # uvicorn only configures its own loggers; make ours visible in container logs.
    logging.basicConfig(level=logging.INFO, format="%(levelname)s:     %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # logs full URLs


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt else None


def create_app(
    settings: Settings | None = None,
    store: Store | None = None,
    frigate: FrigateClient | None = None,
) -> FastAPI:
    _setup_logging()
    settings = settings or Settings.from_env()
    if store is None:
        Path(settings.data_dir).mkdir(parents=True, exist_ok=True)
        store = Store(str(Path(settings.data_dir) / "kitty.db"))
    tracker = Tracker(settings, store)
    if frigate is None and not settings.mock:
        frigate = FrigateClient(settings)
    mqtt_listener: MqttListener | None = None

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        nonlocal mqtt_listener
        if settings.mock:
            if store.count() == 0:
                mock.seed(store, settings.cats, datetime.now(UTC))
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
        yield
        if mqtt_listener:
            mqtt_listener.stop()
        if frigate:
            await frigate.aclose()
        store.close()

    app = FastAPI(title="Kitty Kam", lifespan=lifespan)
    app.state.settings = settings
    app.state.tracker = tracker
    app.state.frigate = frigate
    auth = Auth(settings)
    app.add_middleware(AuthMiddleware, auth=auth)
    app.include_router(auth_router(auth))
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
                "confidence": p.confidence,
                "last_seen": _iso(p.last_seen),
                "last_seen_where": p.last_seen_where.value if p.last_seen_where else None,
            }
            for p in tracker.presence()
        ]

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

    # Registered last so /api routes take precedence.
    if Path(settings.static_dir).is_dir():
        app.mount("/", StaticFiles(directory=settings.static_dir, html=True), name="static")

    return app
