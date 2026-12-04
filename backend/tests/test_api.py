from datetime import UTC, datetime

from fastapi.testclient import TestClient

from app import mock
from app.main import create_app
from app.store import Store
from tests.test_health import make_client


def seeded_client() -> TestClient:
    base = make_client().app.state.settings
    store = Store(":memory:")
    mock.seed(store, base.cats, datetime.now(UTC))
    return TestClient(create_app(base, store=store))


def test_mock_mode_seeds_on_startup_and_shows_a_plausible_now():
    settings = make_client(mock=True).app.state.settings
    with TestClient(create_app(settings, store=Store(":memory:"))) as client:
        by_cat = {p["cat"]: p for p in client.get("/api/presence").json()}
    assert by_cat["Pete"]["state"] == "here"  # asleep in view
    assert by_cat["Pedro"]["state"] == "away"  # wandered off a little while ago
    assert by_cat["Pete"]["since"] is not None and by_cat["Pedro"]["last_seen"] is not None
    assert "confidence" not in by_cat["Pete"]


def test_sightings_endpoint_respects_the_hours_window():
    client = seeded_client()
    day = client.get("/api/sightings", params={"hours": 24}).json()
    week = client.get("/api/sightings", params={"hours": 24 * 7}).json()
    assert 0 < len(day) < len(week)
    assert set(day[0]) == {"event_id", "cat", "where", "at", "active"}


def test_sightings_rejects_absurd_windows():
    assert seeded_client().get("/api/sightings", params={"hours": 0}).status_code == 422


def test_status_reports_wiring():
    status = seeded_client().get("/api/status").json()
    assert status["cats"] == ["Pete", "Pedro"]
    assert status["mqtt_connected"] is None  # mock mode: no broker
    assert status["sightings_stored"] > 0
