from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from .config import Settings


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    app = FastAPI(title="Kitty Kam")
    app.state.settings = settings

    @app.get("/api/health")
    def health() -> dict:
        return {"status": "ok", "mock": settings.mock, "version": settings.version}

    # Registered last so /api routes take precedence.
    if Path(settings.static_dir).is_dir():
        app.mount("/", StaticFiles(directory=settings.static_dir, html=True), name="static")

    return app


app = create_app()
