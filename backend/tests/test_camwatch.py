import json
import logging
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import httpx

from app.camwatch import CameraWatch, frigate_streams, video_packets
from app.frigate import FrigateClient
from tests.test_auth import LAN, client_at
from tests.test_health import make_client

T0 = datetime(2026, 12, 24, 3, 18, tzinfo=UTC)
MIN = timedelta(minutes=1)


def settings(**changes):
    base = make_client().app.state.settings  # cam_out / cam_in, not mock
    return replace(base, **changes)


def camera(name: str, enabled: bool = True) -> dict:
    """A Frigate camera config reading go2rtc restreams, as Frigate's own config does."""
    return {
        "enabled": enabled,
        "ffmpeg": {
            "inputs": [
                {"path": f"rtsp://127.0.0.1:8554/{name}", "roles": ["record", "audio"]},
                {"path": f"rtsp://127.0.0.1:8554/{name}_sub", "roles": ["detect"]},
            ]
        },
    }


def stream(video_packets: int | None, audio_packets: int = 100, consumers: int = 1) -> dict:
    """A go2rtc stream entry, shaped like /api/go2rtc/streams. None: video track, no packets."""
    video = {"codec": {"codec_name": "h264", "codec_type": "video"}}
    if video_packets is not None:
        video |= {"bytes": video_packets * 1000, "packets": video_packets}
    audio = {"codec": {"codec_type": "audio"}, "bytes": 1, "packets": audio_packets}
    return {
        "producers": [{"url": "rtsp://cam", "receivers": [audio, video]}],
        "consumers": [{}] * consumers,
    }


CONFIG = {"cameras": {"cam_out": camera("cam_out"), "cam_in": camera("cam_in")}}


def stats(out_fps=5.0, in_fps=5.0) -> dict:
    return {"cameras": {"cam_out": {"camera_fps": out_fps}, "cam_in": {"camera_fps": in_fps}}}


def healthy(n: int) -> dict:
    return {s: stream(n) for s in ("cam_out", "cam_out_sub", "cam_in", "cam_in_sub")}


def test_reads_video_packets_and_frigate_inputs():
    assert video_packets(stream(42, audio_packets=9)) == 42
    assert video_packets(stream(None)) == 0  # video track, nothing received
    assert video_packets({"producers": [], "consumers": []}) is None
    assert frigate_streams(camera("kitty-cam3")) == ["kitty-cam3", "kitty-cam3_sub"]
    odd = {"ffmpeg": {"inputs": [{"path": "rtsp://user:pw@10.0.0.5/live"}]}}
    assert frigate_streams(odd) == []  # straight to the camera: nothing in go2rtc to watch


def test_flowing_video_is_ok():
    watch = CameraWatch(settings())
    watch.judge(CONFIG, healthy(100), stats(), T0)
    assert watch.report()["cameras_ok"] is True  # first look: starting
    assert watch.report()["camera_health"]["inside"]["state"] == "starting"
    watch.judge(CONFIG, healthy(400), stats(), T0 + MIN)
    report = watch.report()
    assert report["cameras_ok"] is True
    assert report["camera_health"]["inside"] == {
        "name": "cam_in",
        "state": "ok",
        "streams": {"cam_in": "ok", "cam_in_sub": "ok"},
        "detect_fps": 5.0,
    }


def test_video_track_with_no_packets_is_caught_after_two_minutes(caplog):
    """The real failure: go2rtc connected, audio flowing, video receiver with no packets."""
    watch = CameraWatch(settings())
    streams = healthy(100) | {"cam_in": stream(None, audio_packets=500)}
    with caplog.at_level(logging.WARNING, logger="app.camwatch"):
        for minute in range(3):
            n = 100 + minute * 300
            streams = healthy(n) | {"cam_in": stream(None, audio_packets=500 + minute)}
            watch.judge(CONFIG, streams, stats(), T0 + minute * MIN)
            if minute < 2:
                assert watch.report()["cameras_ok"] is True, minute  # still within the grace
    report = watch.report()
    assert report["cameras_ok"] is False
    inside = report["camera_health"]["inside"]
    assert inside["state"] == "no_video"
    assert inside["streams"] == {"cam_in": "no_video", "cam_in_sub": "ok"}
    assert inside["detect_fps"] == 5.0  # Frigate's own stats look perfectly healthy
    assert report["camera_health"]["outside"]["state"] == "ok"
    assert "inside camera cam_in: no_video" in caplog.text


def test_a_counter_that_stops_climbing_is_caught_and_recovery_is_logged(caplog):
    watch = CameraWatch(settings())
    watch.judge(CONFIG, healthy(100), stats(), T0)
    frozen = healthy(200) | {"cam_out": stream(150)}
    watch.judge(CONFIG, frozen, stats(), T0 + MIN)
    frozen = healthy(300) | {"cam_out": stream(150)}
    watch.judge(CONFIG, frozen, stats(), T0 + 2 * MIN)
    assert watch.report()["camera_health"]["outside"]["state"] == "ok"  # stuck for 1 minute
    frozen = healthy(400) | {"cam_out": stream(150)}
    watch.judge(CONFIG, frozen, stats(), T0 + 3 * MIN)
    assert watch.report()["camera_health"]["outside"]["state"] == "no_video"
    # Frigate restarted: go2rtc reconnects and its counter starts again from a lower number.
    with caplog.at_level(logging.INFO, logger="app.camwatch"):
        watch.judge(CONFIG, healthy(20), stats(), T0 + 4 * MIN)
    assert watch.report()["cameras_ok"] is True
    assert "outside camera cam_out recovered" in caplog.text


def test_a_frigate_input_go2rtc_is_not_connected_to_fails_after_the_grace():
    watch = CameraWatch(settings())
    gone = {"producers": [], "consumers": [{}]}
    for minute in range(3):
        watch.judge(
            CONFIG, healthy(100 + minute) | {"cam_in_sub": gone}, stats(), T0 + minute * MIN
        )
    assert watch.report()["camera_health"]["inside"]["state"] == "no_video"


def test_a_live_only_stream_nobody_is_watching_is_idle_not_broken():
    watch = CameraWatch(settings(stream_inside="cam_in_live"))
    idle = {"producers": [], "consumers": []}
    for minute in range(4):
        streams = healthy(100 + minute) | {"cam_in_live": idle}
        watch.judge(CONFIG, streams, stats(), T0 + minute * MIN)
    inside = watch.report()["camera_health"]["inside"]
    assert inside["streams"]["cam_in_live"] == "idle"
    assert inside["state"] == "ok"
    assert watch.report()["cameras_ok"] is True


def test_detect_at_zero_fps_and_disabled_cameras():
    config = {"cameras": {"cam_out": camera("cam_out"), "cam_in": camera("cam_in", enabled=False)}}
    watch = CameraWatch(settings())
    watch.judge(config, healthy(1), stats(out_fps=0.0, in_fps=0.0), T0)
    watch.judge(config, healthy(2), stats(out_fps=0.0, in_fps=0.0), T0 + MIN)
    health = watch.report()["camera_health"]
    assert health["outside"]["state"] == "detect_down"
    assert health["inside"]["state"] == "disabled"
    assert watch.report()["cameras_ok"] is False


def test_frigate_not_answering_or_an_unknown_camera_is_not_ok():
    watch = CameraWatch(settings())
    watch.judge(None, None, None, T0)
    assert watch.report()["cameras_ok"] is False
    assert watch.report()["camera_health"]["outside"]["state"] == "unknown"
    watch = CameraWatch(settings(cam_inside="typo"))
    watch.judge(CONFIG, healthy(1), stats(), T0)
    assert watch.report()["camera_health"]["inside"]["state"] == "unknown"


async def test_samples_frigate_over_http():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        body = {
            "/api/login": {},
            "/api/config": CONFIG,
            "/api/go2rtc/streams": healthy(len(calls)),
            "/api/stats": stats(),
        }[request.url.path]
        return httpx.Response(200, content=json.dumps(body))

    s = settings()
    watch = CameraWatch(s)
    frigate = FrigateClient(s, transport=httpx.MockTransport(handler))
    await watch.sample(frigate, T0)
    await watch.sample(frigate, T0 + MIN)
    assert watch.report()["camera_health"]["outside"]["state"] == "ok"
    assert calls.count("/api/config") == 1  # the config is only re-read every 10 minutes


def test_status_and_monitor_endpoints_include_camera_health():
    client = make_client(mock=True)
    assert client.get("/api/status").json()["cameras_ok"] is None  # demo mode: nothing to check
    stats_json = client_at(LAN).get("/admin/stats.json").json()
    assert "cameras_ok" in stats_json and "new_logins_1h" in stats_json
