from datetime import UTC, datetime, timedelta

import pytest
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


def test_status_reports_the_gap_and_the_departures_that_may_really_be_naps():
    status = seeded_client().get("/api/status").json()
    assert status["gap_minutes"] == 10
    assert set(status["lost_while_inside"]) == {"days", "count", "recent"}
    assert status["lost_while_inside"]["count"] == 0  # the mock never loses a cat while inside


def test_status_reports_wiring():
    status = seeded_client().get("/api/status").json()
    assert status["cats"] == ["Pete", "Pedro"]
    assert status["mqtt_connected"] is None  # mock mode: no broker
    assert status["sightings_stored"] > 0


@pytest.mark.parametrize("hour", [0, 1, 3, 9, 12, 18, 23])
def test_the_mock_scene_is_consistent_whatever_time_of_day_it_is_seeded(hour, monkeypatch):
    """Regression: seeded just after midnight, yesterday's evening used to contradict 'now'."""
    import os
    import time

    from app.models import State
    from app.presence import presence_all

    old = os.environ.get("TZ")
    os.environ["TZ"] = "UTC"
    time.tzset()
    try:
        now = datetime(2026, 12, 4, hour, 21, tzinfo=UTC)
        store = Store(":memory:")
        mock.seed(store, ("Pete", "Pedro"), now)
        found = presence_all(("Pete", "Pedro"), store.since(now - timedelta(days=40)), now)
    finally:
        if old is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = old
        time.tzset()
    assert {p.cat: p.state for p in found} == {"Pete": State.HERE, "Pedro": State.AWAY}
