"""Starting the history over (python -m app.reset)."""

import sqlite3
from datetime import UTC, datetime, timedelta

import pytest

from app import reset
from app.store import Store
from app.tracker import Tracker
from tests.test_health import make_client


def event(event_id, start, cat="Pete", camera="cam_in"):
    return {
        "id": event_id,
        "label": "cat",
        "camera": camera,
        "sub_label": cat,
        "start_time": start.timestamp(),
        "frame_time": start.timestamp(),
        "end_time": (start + timedelta(minutes=1)).timestamp(),
    }


def make_tracker(store=None):
    return Tracker(make_client().app.state.settings, store or Store(":memory:"))


def test_reset_forgets_sightings_journal_and_sent_notices_but_keeps_sign_ins_and_phones():
    tracker = make_tracker()
    store = tracker.store
    now = datetime.now(UTC)
    tracker.ingest(event("old", now - timedelta(hours=3)))
    store.journal_add_manual(now - timedelta(hours=2), "fed", None)
    store.push_save("https://push.example/1", "key", "auth", {}, now)
    store.push_claim("https://push.example/1", "arrival:Pete", now)
    store.meta_set("password", "fingerprint")

    counts = store.reset_history(now)

    assert counts["sightings"] == 1 and counts["journal"] >= 1 and counts["push_log"] == 1
    assert store.count() == 0
    assert store.journal_between(now - timedelta(days=1), now + timedelta(days=1)) == []
    assert store.push_get("https://push.example/1") is not None  # phones stay subscribed
    assert store.meta_get("password") == "fingerprint"  # nobody is signed out
    assert store.history_start() == datetime.fromtimestamp(now.timestamp(), tz=UTC)


def test_events_that_began_before_the_reset_stay_forgotten_and_new_ones_count():
    tracker = make_tracker()
    now = datetime.now(UTC)
    tracker.store.reset_history(now - timedelta(minutes=30))

    assert tracker.ingest(event("before", now - timedelta(hours=1))) is None  # e.g. a backfill
    assert tracker.ingest(event("after", now - timedelta(minutes=5))) is not None
    assert [s.event_id for s in tracker.store.since(now - timedelta(days=1))] == ["after"]


def test_without_a_reset_nothing_is_filtered():
    tracker = make_tracker()
    assert tracker.store.history_start() is None
    assert tracker.ingest(event("old", datetime.now(UTC) - timedelta(days=2))) is not None


class FakeFrigate:
    def __init__(self, events):
        self._events = events
        self.asked_after = None

    async def events(self, after=None, limit=100):
        self.asked_after = after
        return self._events


async def test_backfill_asks_frigate_only_for_what_came_after_a_recent_reset():
    tracker = make_tracker()
    now = datetime.now(UTC)
    start = now - timedelta(hours=2)
    tracker.store.reset_history(start)
    frigate = FakeFrigate(
        [event("old", now - timedelta(hours=5)), event("new", now - timedelta(hours=1))]
    )

    assert await tracker.backfill(frigate) == 1
    assert frigate.asked_after == pytest.approx(start.timestamp())
    assert [s.event_id for s in tracker.store.since(now - timedelta(days=1))] == ["new"]


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("KITTY_DATA_DIR", str(tmp_path))
    return tmp_path


def test_the_command_backs_up_first_then_resets(data_dir, capsys):
    db = data_dir / "kitty.db"
    tracker = make_tracker(Store(str(db)))
    tracker.ingest(event("old", datetime.now(UTC) - timedelta(hours=1)))

    assert reset.main(["--yes"]) == 0

    [copy] = data_dir.glob("kitty-before-reset-*.db")
    with sqlite3.connect(copy) as backup:
        assert backup.execute("SELECT count(*) FROM sightings").fetchone() == (1,)
    assert Store(str(db)).count() == 0
    assert "removed 1 sightings" in capsys.readouterr().out


def test_the_command_asks_first_and_does_nothing_on_no(data_dir, monkeypatch):
    db = data_dir / "kitty.db"
    make_tracker(Store(str(db))).ingest(event("old", datetime.now(UTC) - timedelta(hours=1)))
    monkeypatch.setattr("builtins.input", lambda _: "n")

    assert reset.main([]) == 1
    assert Store(str(db)).count() == 1
    assert list(data_dir.glob("kitty-before-reset-*.db")) == []


def test_the_command_refuses_without_a_database(data_dir):
    assert reset.main(["--yes"]) == 1
