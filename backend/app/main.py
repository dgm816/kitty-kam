from fastapi import FastAPI

from .config import Settings


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    app = FastAPI(title="Kitty Kam")
    app.state.settings = settings

    @app.get("/api/health")
    def health() -> dict:
        return {"status": "ok", "mock": settings.mock}

    return app


app = create_app()
