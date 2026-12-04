from dataclasses import replace

import httpx
import pytest
from fastapi.testclient import TestClient

from app.frigate import FrigateClient
from app.main import create_app
from app.photos import PhotoService, best_event
from app.store import Store
from tests.test_health import make_client

JPEG = b"\xff\xd8\xff-fake-photo-\xff\xd9"


def event(event_id, score, start=1000.0, snapshot=True, clean=True):
    return {
        "id": event_id,
        "has_snapshot": snapshot,
        "start_time": start,
        "data": {"top_score": score, "snapshot_clean": clean},
    }


class FakeFrigate:
    """Just enough of Frigate's API for photos, recording what it was asked."""

    def __init__(self, events_by_cat, down=False):
        self.events_by_cat = events_by_cat
        self.down = down
        self.requests: list[httpx.Request] = []

    def client(self) -> FrigateClient:
        def handler(request: httpx.Request) -> httpx.Response:
            self.requests.append(request)
            if request.url.path == "/api/login":
                return httpx.Response(200)
            if self.down:
                return httpx.Response(503)
            if request.url.path == "/api/events":
                return httpx.Response(
                    200, json=self.events_by_cat.get(request.url.params["sub_label"], [])
                )
            if request.url.path.endswith("/snapshot.jpg"):
                return httpx.Response(200, content=JPEG, headers={"content-type": "image/jpeg"})
            return httpx.Response(404)

        settings = make_client().app.state.settings
        return FrigateClient(settings, transport=httpx.MockTransport(handler))

    def asked(self, path_end):
        return [r for r in self.requests if r.url.path.endswith(path_end)]


def app_with(fake, password="", peer=("10.1.2.3", 5000)):
    settings = replace(make_client().app.state.settings, auth_password=password, secret="s")
    frigate = fake.client()
    return TestClient(create_app(settings, store=Store(":memory:"), frigate=frigate), client=peer)


# --- choosing the photo --------------------------------------------------------------


def test_the_best_recent_event_wins_and_a_tie_goes_to_the_newest():
    events = [event("blurry", 0.7), event("sharp", 0.97), event("also-sharp", 0.97, start=2000.0)]
    assert best_event(events)["id"] == "also-sharp"
    assert best_event([event("a", 0.5), event("b", 0.9)])["id"] == "b"


def test_events_without_a_snapshot_are_skipped_and_nothing_usable_means_no_photo():
    assert best_event([event("none", 0.99, snapshot=False), event("ok", 0.5)])["id"] == "ok"
    assert best_event([event("none", 0.99, snapshot=False)]) is None
    assert best_event([]) is None


def test_a_clean_snapshot_is_preferred_since_only_those_can_be_drawn_without_the_overlay():
    events = [event("boxed", 0.99, clean=False), event("clean", 0.8)]
    assert best_event(events)["id"] == "clean"
    assert best_event([event("boxed", 0.99, clean=False)])["id"] == "boxed"  # better than nothing


# --- the endpoint ------------------------------------------------------------------------


def test_a_cats_photo_is_the_cropped_clean_snapshot_of_its_best_recent_event():
    fake = FakeFrigate({"Pete": [event("e-blurry", 0.7), event("e-sharp", 0.97)]})
    res = app_with(fake).get("/api/cats/Pete/photo")
    assert res.status_code == 200 and res.content == JPEG
    assert res.headers["content-type"] == "image/jpeg"
    [snapshot] = fake.asked("/snapshot.jpg")
    assert snapshot.url.path == "/api/events/e-sharp/snapshot.jpg"
    params = dict(snapshot.url.params)
    assert (params["crop"], params["bbox"], params["timestamp"]) == (
        "1",
        "0",
        "0",
    )  # cropped, no box, no label


def test_only_the_cats_own_name_is_ever_sent_to_frigate():
    fake = FakeFrigate({"Pete": [event("e1", 0.9)]})
    client = app_with(fake)
    assert client.get("/api/cats/pete/photo").status_code == 200  # any capitalisation
    assert (
        fake.asked("/api/events")[0].url.params["sub_label"] == "Pete"
    )  # but Frigate sees the proper name
    before = len(fake.requests)
    for name in ("Garfield", "Pete%27%20OR%201%3D1", "..%2F..%2Fetc"):
        assert client.get(f"/api/cats/{name}/photo").status_code == 404
    assert len(fake.requests) == before  # an unknown name never reaches Frigate


def test_a_cat_with_no_saved_photos_gets_a_clear_not_found():
    assert app_with(FakeFrigate({"Pete": []})).get("/api/cats/Pete/photo").status_code == 404


def test_an_unreachable_frigate_is_a_bad_gateway_not_a_crash():
    res = app_with(FakeFrigate({"Pete": [event("e1", 0.9)]}, down=True)).get("/api/cats/Pete/photo")
    assert res.status_code == 502


def test_photos_are_locked_behind_the_login_like_everything_else():
    fake = FakeFrigate({"Pete": [event("e1", 0.9)]})
    client = app_with(fake, password="hunter2", peer=("203.0.113.9", 5000))
    assert client.get("/api/cats/Pete/photo").status_code == 401
    assert fake.requests == []


def test_a_browser_that_already_has_the_photo_is_told_so_without_resending_it():
    fake = FakeFrigate({"Pete": [event("e1", 0.9)]})
    client = app_with(fake)
    first = client.get("/api/cats/Pete/photo")
    again = client.get("/api/cats/Pete/photo", headers={"If-None-Match": first.headers["etag"]})
    assert again.status_code == 304 and again.content == b""


def test_demo_mode_draws_a_stand_in_so_the_screen_works_without_frigate():
    client = make_client(mock=True)
    res = client.get("/api/cats/Pete/photo")
    assert res.status_code == 200 and res.headers["content-type"] == "image/svg+xml"
    assert res.text != client.get("/api/cats/Pedro/photo").text  # one colour per cat
    assert client.get("/api/cats/Garfield/photo").status_code == 404


# --- caching ------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_a_chosen_photo_is_reused_until_it_expires_then_checked_again():
    fake = FakeFrigate({"Pete": [event("e1", 0.9)]})
    now = [0.0]
    service = PhotoService(fake.client(), clock=lambda: now[0])
    first = await service.photo("Pete")
    for _ in range(5):  # screens polling: no more trips to Frigate
        assert await service.photo("Pete") is first
    assert len(fake.asked("/api/events")) == 1 and len(fake.asked("/snapshot.jpg")) == 1

    now[0] = (
        500.0  # expired: ask again, but the best event is unchanged so the image isn't refetched
    )
    assert (await service.photo("Pete")).event_id == "e1"
    assert len(fake.asked("/api/events")) == 2 and len(fake.asked("/snapshot.jpg")) == 1

    fake.events_by_cat["Pete"] = [event("e2", 0.99)]  # a better one appears
    now[0] = 1000.0
    assert (await service.photo("Pete")).event_id == "e2"


@pytest.mark.asyncio
async def test_simultaneous_requests_make_a_single_trip_to_frigate():
    import asyncio

    fake = FakeFrigate({"Pete": [event("e1", 0.9)]})
    service = PhotoService(fake.client())
    results = await asyncio.gather(*(service.photo("Pete") for _ in range(10)))
    assert len({id(r) for r in results}) == 1
    assert len(fake.asked("/api/events")) == 1
